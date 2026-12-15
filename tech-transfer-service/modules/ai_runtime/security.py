"""Model endpoint policy and authenticated storage for provider credentials."""

from __future__ import annotations

import ipaddress
import json
import socket
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import anyio
from cryptography.fernet import Fernet, InvalidToken

from config import settings

if TYPE_CHECKING:
    from modules.ai_runtime.schema import Provider


_BLOCKED_ADDRESSES = {ipaddress.ip_address(ip) for ip in ("100.100.100.200", "168.63.129.16", "fd00:ec2::254")}
_FAKE_IP_NETWORK = ipaddress.ip_network("198.18.0.0/15")


class RuntimeFailure(Exception):
    def __init__(self, category: str, *, retry_after: int | None = None):
        super().__init__(category)
        self.category = category
        self.retry_after = retry_after


def endpoint_policy(provider: Provider) -> tuple[str, str, int, tuple]:
    try:
        url = urlsplit(provider.url)
        if (
            not url.hostname
            or url.username is not None
            or url.password is not None
            or any(char in provider.url for char in "?#\\%@")
            or any(ord(char) <= 32 or ord(char) >= 127 for char in provider.url)
            or url.scheme not in {"http", "https"}
            or not provider.url.startswith(f"{url.scheme}://")
            or any(part in {".", ".."} for part in url.path.split("/"))
        ):
            raise ValueError
        port = url.port or (443 if url.scheme == "https" else 80)
        if not 0 < port < 65536:
            raise ValueError
        host = url.hostname.lower()
        host_part = f"[{host}]" if ":" in host else host
        origin = f"{url.scheme}://{host_part}:{port}"
        if provider.boundary == "approved_external":
            origins = json.loads(settings.AI_RUNTIME_EXTERNAL_ORIGINS)
            if url.scheme != "https" or not isinstance(origins, list) or origin not in origins:
                raise ValueError
            networks = ()
        else:
            entries = json.loads(settings.AI_RUNTIME_INTERNAL_ORIGINS).get(origin, [])
            if not isinstance(entries, list):
                raise ValueError
            networks = tuple(ipaddress.ip_network(value) for value in entries)
            if not networks:
                raise ValueError
        return url.scheme, host, port, networks
    except (ValueError, TypeError, AttributeError):
        raise RuntimeFailure("address_not_approved") from None


async def pinned_url(provider: Provider, resource: str) -> tuple[str, dict, dict]:
    scheme, host, port, networks = endpoint_policy(provider)
    try:
        answers = await anyio.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise RuntimeFailure("network_error") from None
    addresses = list(dict.fromkeys(ipaddress.ip_address(item[4][0]) for item in answers))
    for address in addresses:
        if address.version == 6 and (address.ipv4_mapped or address.sixtofour or address.teredo):
            raise RuntimeFailure("address_not_approved")
        if (
            address in _BLOCKED_ADDRESSES
            or address.is_unspecified
            or address.is_multicast
            or address.is_link_local
            or address.is_reserved
        ):
            raise RuntimeFailure("address_not_approved")
        if networks:
            if not any(
                address in network and (not address.is_global or network.prefixlen == network.max_prefixlen)
                for network in networks
            ):
                raise RuntimeFailure("address_not_approved")
            if address.is_loopback and not settings.is_local:
                raise RuntimeFailure("address_not_approved")
        elif (not address.is_global and not (settings.is_local and address in _FAKE_IP_NETWORK)) or address.is_loopback:
            raise RuntimeFailure("address_not_approved")
    if not addresses:
        raise RuntimeFailure("network_error")
    address = addresses[0]
    ip_host = f"[{address}]" if address.version == 6 else str(address)
    header_host = f"[{host}]" if ":" in host else host
    path = urlsplit(provider.url).path.rstrip("/")
    return (
        f"{scheme}://{ip_host}:{port}{path}/{resource}",
        {"Host": f"{header_host}:{port}"},
        {"sni_hostname": host},
    )


def _cipher(key_id: str) -> Fernet:
    try:
        return Fernet(json.loads(settings.AI_RUNTIME_ENCRYPTION_KEYS)[key_id].encode("ascii"))
    except (ValueError, KeyError, TypeError, AttributeError):
        raise RuntimeFailure("credential_encryption_unavailable") from None


def encrypt_secret(credential_id: str, provider_id: str, secret: str) -> tuple[str, bytes]:
    key_id = settings.AI_RUNTIME_ENCRYPTION_ACTIVE_KEY
    if not 1 <= len(key_id) <= 64:
        raise RuntimeFailure("credential_encryption_unavailable")
    if not 1 <= len(secret) <= 2048 or any(not 33 <= ord(char) <= 126 for char in secret):
        raise RuntimeFailure("invalid_credential")
    return key_id, _cipher(key_id).encrypt(json.dumps([credential_id, provider_id, secret]).encode())


def decrypt_secret(row: dict) -> str:
    try:
        credential_id, provider_id, secret = json.loads(
            _cipher(row["encryption_key_id"]).decrypt(bytes(row["encrypted_secret"]))
        )
        if (credential_id, provider_id) != (str(row["id"]), row["provider_id"]):
            raise ValueError
        return secret
    except (InvalidToken, TypeError, ValueError):
        raise RuntimeFailure("credential_encryption_unavailable") from None

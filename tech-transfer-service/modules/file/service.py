"""
file service — 文件代理

Architecture source: 04-backend-domain-design.md §file
Source: extracted from app.py inline code (Phase A)

Note: Phase B will replace with proper upload/presign flow per OpenAPI.
框架无关：成功返回 (本地路径, mime)，失败抛 FileProxyError，
由路由层转成 HTTP 响应。
"""

import hashlib
import ipaddress
import logging
import mimetypes
import re
import socket
import threading
import time
import urllib.error
import urllib.request
import uuid
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from PIL import Image, ImageChops, ImageOps

from config import settings
from core.errors import bad_request, forbidden, not_found
from db import get_cursor
from modules.audit.service import record as audit_record

Image.MAX_IMAGE_PIXELS = 25_000_000

_THUMBNAIL_LOCKS_GUARD = threading.Lock()
_THUMBNAIL_LOCKS: dict[tuple[int, bool], threading.Lock] = {}


def _thumbnail_lock(file_id: int, card_preview: bool) -> threading.Lock:
    key = (int(file_id), bool(card_preview))
    with _THUMBNAIL_LOCKS_GUARD:
        lock = _THUMBNAIL_LOCKS.get(key)
        if lock is None:
            if len(_THUMBNAIL_LOCKS) >= 1024:
                _THUMBNAIL_LOCKS.clear()
            lock = threading.Lock()
            _THUMBNAIL_LOCKS[key] = lock
        return lock


LOGO_CACHE = settings.file_cache_path
LOGO_CACHE.mkdir(parents=True, exist_ok=True)


class FileProxyError(Exception):
    def __init__(self, http_status: int, msg: str):
        super().__init__(msg)
        self.http_status = http_status
        self.msg = msg


# 上传文件与旧的第三方 Logo 代理完全隔离。所有允许类型都要同时满足扩展名、
# 声明 MIME 与文件头（图片）校验，避免把可执行内容伪装成附件。
_ALLOWED = {
    ".png": {"image/png"},
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".webp": {"image/webp"},
    ".gif": {"image/gif"},
    ".pdf": {"application/pdf"},
    ".doc": {"application/msword"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    ".ppt": {"application/vnd.ms-powerpoint"},
    ".pptx": {"application/vnd.openxmlformats-officedocument.presentationml.presentation"},
    ".xls": {"application/vnd.ms-excel"},
    ".xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
}
_IMAGE_SIGNATURES = {
    ".png": b"\x89PNG\r\n\x1a\n",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".gif": b"GIF8",
    ".webp": b"RIFF",
}
# Office 文档魔数：旧二进制 OLE2 复合文档统一头；OOXML 系列为 ZIP 容器
_OFFICE_SIGNATURES = {
    ".doc": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    ".ppt": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    ".xls": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    ".docx": b"PK\x03\x04",
    ".pptx": b"PK\x03\x04",
    ".xlsx": b"PK\x03\x04",
}
_IMAGE_MIMES = {suffix: next(iter(mimes)) for suffix, mimes in _ALLOWED.items() if suffix in _IMAGE_SIGNATURES}


def _safe_name(name: str) -> str:
    name = Path(name or "upload").name.strip()
    return name[:255] or "upload"


def _validate_upload(name: str, content_type: str, data: bytes) -> tuple[str, str]:
    suffix = Path(_safe_name(name)).suffix.lower()
    declared = (content_type or "").split(";", 1)[0].strip().lower()
    if suffix not in _ALLOWED:
        raise bad_request("不支持的文件类型")
    if not data:
        raise bad_request("不能上传空文件")
    signature = _IMAGE_SIGNATURES.get(suffix)
    if signature:
        # 微信上传图片时常把 PNG 标为 application/octet-stream，部分设备还会把
        # 已压缩的 PNG 误标为 image/jpeg。真实魔数才是图片 MIME 的可信来源。
        if not data.startswith(signature) or (suffix == ".webp" and data[8:12] != b"WEBP"):
            raise bad_request("文件内容与声明类型不一致")
        # 仅检查魔数会让“PNG 头 + 任意垃圾”绕过上传，在缩略图/详情阶段才报错。
        # verify 不会完整解码像素，但能确认格式结构可被 Pillow 正常识别。
        try:
            with Image.open(BytesIO(data)) as image:
                image.verify()
        except (OSError, ValueError, SyntaxError, Image.UnidentifiedImageError):
            raise bad_request("文件内容与声明类型不一致")
        return suffix, _IMAGE_MIMES[suffix]
    if declared not in _ALLOWED[suffix]:
        raise bad_request("不支持的文件类型")
    if suffix == ".pdf" and not data.startswith(b"%PDF-"):
        raise bad_request("文件内容与声明类型不一致")
    # Office 文档校验魔数：防止把可执行/脚本伪装成 .docx 等附件
    office_sig = _OFFICE_SIGNATURES.get(suffix)
    if office_sig and not data.startswith(office_sig):
        raise bad_request("文件内容与声明类型不一致")
    return suffix, declared


def _image_dimensions(suffix: str, data: bytes) -> tuple[int | None, int | None]:
    """读取已验证图片的像素尺寸；解析失败不阻断非关键元数据写入。"""
    if suffix not in _IMAGE_SIGNATURES:
        return None, None
    try:
        with Image.open(BytesIO(data)) as image:
            width, height = image.size
        return int(width), int(height)
    except (OSError, ValueError):
        return None, None


def _trim_card_border(image: Image.Image) -> Image.Image:
    """裁去透明外边及连续近白边，保留图例、刻度和少量安全边距。"""
    rgba = image.convert("RGBA")
    bounds = rgba.getchannel("A").getbbox()
    if bounds:
        rgba = rgba.crop(bounds)
    rgba.thumbnail((640, 640), Image.Resampling.LANCZOS)
    white = Image.new("RGBA", rgba.size, "white")
    rgb = Image.alpha_composite(white, rgba).convert("RGB")
    red, green, blue = rgb.split()
    darkest = ImageChops.darker(ImageChops.darker(red, green), blue)
    content = darkest.point(lambda value: 255 if value < 248 else 0).getbbox()
    if not content:
        return rgb

    width, height = rgb.size
    left, top, right, bottom = content
    margin = 2
    return rgb.crop(
        (
            min(max(0, left - margin), width // 8),
            min(max(0, top - margin), height // 8),
            max(min(width, right + margin), width - width // 8),
            max(min(height, bottom + margin), height - height // 8),
        )
    )


def _write_thumbnail(source: Path, target: Path, *, card_preview: bool = False) -> None:
    """生成列表专用 JPEG 缩略图；调用方负责缓存键和权限校验。"""
    with Image.open(source) as image:
        if card_preview:
            image = _trim_card_border(ImageOps.exif_transpose(image))
        else:
            image.thumbnail((320, 320), Image.Resampling.LANCZOS)
        if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
            background = Image.new("RGB", image.size, "white")
            alpha = image.getchannel("A") if image.mode in ("RGBA", "LA") else image.convert("RGBA").getchannel("A")
            background.paste(image.convert("RGBA"), mask=alpha)
            image = background
        elif image.mode != "RGB":
            image = image.convert("RGB")
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            image.save(temporary, format="JPEG", quality=82, optimize=True)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)


def thumbnail_path_for_file(file_id: int, *, card_preview: bool = False) -> Path:
    suffix = "-card-v1" if card_preview else ""
    return settings.media_root_path / ".thumbnails" / f"{int(file_id)}{suffix}.jpg"


def get_uploaded_thumbnail(path: Path, mime: str, file_id: int, *, card_preview: bool = False) -> tuple[Path, str]:
    """返回缓存缩略图。非图片明确拒绝，避免以缩略图接口读取附件。"""
    if not (mime or "").startswith("image/"):
        raise bad_request("仅图片支持缩略图")
    thumbnail = thumbnail_path_for_file(file_id, card_preview=card_preview)
    with _thumbnail_lock(file_id, card_preview):
        try:
            stale = not thumbnail.exists() or thumbnail.stat().st_mtime_ns < path.stat().st_mtime_ns
            if stale:
                _write_thumbnail(path, thumbnail, card_preview=card_preview)
        except (OSError, ValueError, Image.UnidentifiedImageError, Image.DecompressionBombError):
            raise bad_request("图片缩略图生成失败")
    return thumbnail, "image/jpeg"


def create_uploaded_file(user_id: int, filename: str, content_type: str, data: bytes) -> dict:
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise bad_request(f"文件不能超过 {settings.MAX_UPLOAD_BYTES // 1024 // 1024}MB")
    suffix, mime = _validate_upload(filename, content_type, data)
    width, height = _image_dimensions(suffix, data)
    digest = hashlib.sha256(data).hexdigest()
    storage_key = f"{user_id}/{uuid.uuid4().hex}{suffix}"
    path = settings.media_root_path / storage_key
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # x 模式确保不会覆盖任何已有对象；DB 写失败时立即删除孤儿文件。
        with path.open("xb") as output:
            output.write(data)
        with get_cursor(commit=True) as cur:
            cur.execute(
                """INSERT INTO file_object
                   (storage_key, original_name, mime_type, size_bytes, sha256, width, height, created_by)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id, created_at""",
                (storage_key, _safe_name(filename), mime, len(data), digest, width, height, user_id),
            )
            row = cur.fetchone()
            audit_record(
                "file.upload",
                "file_object",
                resource_id=row["id"],
                actor_user_id=user_id,
                cur=cur,
            )
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {
        "id": int(row["id"]),
        "name": _safe_name(filename),
        "mimeType": mime,
        "sizeBytes": len(data),
        "sha256": digest,
        "width": width,
        "height": height,
        "url": f"{settings.MEDIA_BASE_URL.rstrip('/')}/{int(row['id'])}",
        "createdAt": row["created_at"].isoformat() if row.get("created_at") else None,
    }


def get_uploaded_file(
    file_id: int,
    user_id: int | None,
    can_review_import_media: bool = False,
) -> tuple[Path, str, str]:
    with get_cursor() as cur:
        cur.execute(
            "SELECT id, storage_key, original_name, mime_type, created_by FROM file_object WHERE id=%s AND status='active'",
            (file_id,),
        )
        row = cur.fetchone()
    if not row:
        raise not_found("文件不存在")
    # 公开内容的引用文件可读；草稿图仅上传者、成果/需求归属方或机构管理员可读。
    if user_id is None or int(row["created_by"]) != int(user_id):
        with get_cursor() as cur:
            cur.execute(
                """
                SELECT 1 FROM achievement_media am
                JOIN achievement a ON a.id = am.achievement_id AND a.deleted_at IS NULL
                WHERE am.file_id = %s AND (
                    a.status = 'published'
                    OR (%s IS NOT NULL AND a.owner_user_id = %s)
                    OR %s
                    OR (%s IS NOT NULL AND a.org_id IN (
                        SELECT org_id FROM organization_membership
                        WHERE user_id = %s AND role = 'admin' AND status = 'active'
                    ))
                )
                UNION ALL
                SELECT 1 FROM demand_attachment da
                JOIN demand d ON d.id = da.demand_id AND d.deleted_at IS NULL
                WHERE da.file_id = %s AND (
                    d.status = 'published'
                    OR (%s IS NOT NULL AND d.owner_user_id = %s)
                    OR %s
                    OR (%s IS NOT NULL AND d.org_id IN (
                        SELECT org_id FROM organization_membership
                        WHERE user_id = %s AND role = 'admin' AND status = 'active'
                    ))
                )
                UNION ALL
                SELECT 1 FROM inventor inv
                JOIN achievement_inventor ai ON ai.inventor_id = inv.id
                JOIN achievement a ON a.id = ai.achievement_id AND a.deleted_at IS NULL
                WHERE inv.avatar_file_id = %s AND (
                    a.status = 'published'
                    OR (%s IS NOT NULL AND a.owner_user_id = %s)
                    OR %s
                    OR (%s IS NOT NULL AND a.org_id IN (
                        SELECT org_id FROM organization_membership
                        WHERE user_id = %s AND role = 'admin' AND status = 'active'
                    ))
                )
                LIMIT 1
                """,
                (
                    file_id,
                    user_id,
                    user_id,
                    can_review_import_media,
                    user_id,
                    user_id,
                    file_id,
                    user_id,
                    user_id,
                    can_review_import_media,
                    user_id,
                    user_id,
                    file_id,
                    user_id,
                    user_id,
                    can_review_import_media,
                    user_id,
                    user_id,
                ),
            )
            readable = bool(cur.fetchone())
            if not readable and can_review_import_media:
                # 平台管理员仅可在导入尚未形成公开内容前审核候选媒体；JSONB
                # 包含查询精确绑定 fileId，不能借此读取任意私人上传文件。
                cur.execute(
                    """SELECT 1 FROM achievement_import_item
                       WHERE status='staged'
                         AND raw_data @> jsonb_build_object(
                           'images', jsonb_build_array(jsonb_build_object('fileId', %s))
                         )
                       LIMIT 1""",
                    (file_id,),
                )
                readable = bool(cur.fetchone())
            if not readable:
                raise forbidden("无权访问此文件")
    path = (settings.media_root_path / row["storage_key"]).resolve()
    root = settings.media_root_path.resolve()
    if root not in path.parents or not path.is_file():
        raise not_found("文件不存在")
    return path, row["mime_type"], row["original_name"]


def delete_uploaded_file(file_id: int, user_id: int) -> None:
    with get_cursor(commit=True) as cur:
        cur.execute(
            "SELECT storage_key, created_by FROM file_object WHERE id=%s AND status='active' FOR UPDATE", (file_id,)
        )
        row = cur.fetchone()
        if not row:
            raise not_found("文件不存在")
        if int(row["created_by"]) != user_id:
            raise forbidden("无权删除此文件")
        cur.execute(
            """SELECT EXISTS(SELECT 1 FROM achievement_media WHERE file_id=%s)
                      OR EXISTS(SELECT 1 FROM demand_attachment WHERE file_id=%s)
                      OR EXISTS(SELECT 1 FROM inventor WHERE avatar_file_id=%s)
                      OR EXISTS(SELECT 1 FROM user_profile WHERE avatar_file_id=%s) AS linked""",
            (file_id, file_id, file_id, file_id),
        )
        if cur.fetchone()["linked"]:
            raise bad_request("文件已被内容引用，不能删除")
        cur.execute(
            "UPDATE file_object SET status='deleted', deleted_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP WHERE id=%s",
            (file_id,),
        )
        audit_record(
            "file.delete",
            "file_object",
            resource_id=file_id,
            actor_user_id=user_id,
            cur=cur,
        )
    (settings.media_root_path / row["storage_key"]).unlink(missing_ok=True)
    thumbnail_path_for_file(file_id).unlink(missing_ok=True)
    thumbnail_path_for_file(file_id, card_preview=True).unlink(missing_ok=True)


_PROXY_ALLOWED_MIME_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}
_PROXY_LOCKS_GUARD = threading.Lock()
_PROXY_LOCKS: dict[str, threading.Lock] = {}


def _proxy_lock(fid: str) -> threading.Lock:
    with _PROXY_LOCKS_GUARD:
        lock = _PROXY_LOCKS.get(fid)
        if lock is None:
            if len(_PROXY_LOCKS) >= 1024:
                _PROXY_LOCKS.clear()
            lock = threading.Lock()
            _PROXY_LOCKS[fid] = lock
        return lock


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _allowed_proxy_hosts(source_url: str) -> set[str]:
    configured = getattr(settings, "FILE_PROXY_ALLOWED_HOSTS", "") or ""
    hosts = {h.strip().lower() for h in configured.split(",") if h.strip()}
    if not hosts:
        parsed = urlsplit(source_url)
        if parsed.hostname:
            hosts.add(parsed.hostname.lower())
    return hosts


def _open_proxy_request(
    req: urllib.request.Request,
    *,
    allowed_hosts: set[str],
    allow_private: bool,
    allow_http: bool,
    timeout: int = 30,
):
    opener = urllib.request.build_opener(
        _SafeRedirectHandler(
            allowed_hosts=allowed_hosts,
            allow_private=allow_private,
            allow_http=allow_http,
        )
    )
    return opener.open(req, timeout=timeout)


def _validate_proxy_url(
    url: str,
    *,
    allowed_hosts: set[str],
    allow_private: bool,
    allow_http: bool,
) -> None:
    parsed = urlsplit(url)
    allowed_schemes = {"https", "http"} if allow_http else {"https"}
    if parsed.scheme.lower() not in allowed_schemes:
        raise FileProxyError(400, "不支持的代理协议")
    if parsed.username or parsed.password:
        raise FileProxyError(400, "代理地址不允许包含凭据")
    host = (parsed.hostname or "").lower()
    if not host or host not in allowed_hosts:
        raise FileProxyError(502, "代理目标不在允许的域名白名单中")
    if not allow_private:
        try:
            infos = socket.getaddrinfo(
                host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM
            )
        except OSError:
            raise FileProxyError(502, "代理目标域名解析失败") from None
        if not infos:
            raise FileProxyError(502, "代理目标域名无可用解析地址")
        for info in infos:
            addr = info[4][0].split("%", 1)[0]
            if _is_forbidden_ip(addr):
                raise FileProxyError(502, "禁止代理内网或回环地址")
        if parsed.port is not None and parsed.port not in (80, 443):
            raise FileProxyError(400, "代理目标端口不在允许范围内")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, *, allowed_hosts: set[str], allow_private: bool, allow_http: bool, max_redirects: int = 3):
        super().__init__()
        self.allowed_hosts = allowed_hosts
        self.allow_private = allow_private
        self.allow_http = allow_http
        self.max_redirects = max_redirects
        self._redirects = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._redirects += 1
        if self._redirects > self.max_redirects:
            raise FileProxyError(502, "源站重定向次数过多")
        target = urljoin(req.full_url, newurl)
        _validate_proxy_url(
            target,
            allowed_hosts=self.allowed_hosts,
            allow_private=self.allow_private,
            allow_http=self.allow_http,
        )
        return super().redirect_request(req, fp, code, msg, headers, target)


def _validate_proxy_payload(ctype: str, content: bytes) -> tuple[str, str]:
    normalized = (ctype or "").split(";")[0].strip().lower()
    if normalized not in _PROXY_ALLOWED_MIME_EXT:
        raise FileProxyError(502, "源站返回了不支持的文件类型")
    ext = _PROXY_ALLOWED_MIME_EXT[normalized]
    if ext == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise FileProxyError(502, "源站文件内容与声明类型不一致")
        return ext, normalized
    sig = _IMAGE_SIGNATURES.get(ext)
    if not sig or not content.startswith(sig) or (ext == ".webp" and content[8:12] != b"WEBP"):
        raise FileProxyError(502, "源站文件内容与声明类型不一致")
    try:
        with Image.open(BytesIO(content)) as image:
            image.verify()
    except (OSError, ValueError, SyntaxError, Image.UnidentifiedImageError):
        raise FileProxyError(502, "源站文件内容与声明类型不一致") from None
    return ext, normalized


def evict_proxy_cache(cache_dir: Path, max_bytes: int, ttl_seconds: int, *, now: float | None = None) -> dict[str, int]:
    """清理过期与临时缓存文件，并按 LRU/mtime 淘汰超出上限的旧缓存。"""
    if not cache_dir.exists():
        return {"removedExpired": 0, "removedEvicted": 0, "remainingBytes": 0}
    ts = time.time() if now is None else float(now)
    removed_expired = 0
    removed_evicted = 0
    entries: list[tuple[float, int, Path]] = []
    for entry in cache_dir.iterdir():
        if not entry.is_file():
            continue
        if entry.name.startswith(".") and entry.name.endswith(".tmp"):
            entry.unlink(missing_ok=True)
            continue
        try:
            st = entry.stat()
        except OSError:
            continue
        if ttl_seconds > 0 and ts - st.st_mtime > ttl_seconds:
            entry.unlink(missing_ok=True)
            removed_expired += 1
            continue
        entries.append((st.st_atime or st.st_mtime, st.st_size, entry))

    total_bytes = sum(size for _, size, _ in entries)
    if max_bytes > 0 and total_bytes > max_bytes:
        entries.sort(key=lambda item: item[0])  # oldest first (LRU)
        for _, size, entry in entries:
            if total_bytes <= max_bytes:
                break
            entry.unlink(missing_ok=True)
            total_bytes -= size
            removed_evicted += 1
    return {
        "removedExpired": removed_expired,
        "removedEvicted": removed_evicted,
        "remainingBytes": max(0, total_bytes),
    }


def audit_media_consistency(media_root: Path | None = None, *, apply_delete: bool = False) -> dict[str, object]:
    """巡检 file_object 表记录与物理文件一致性；默认仅预览，不直接删除孤儿文件。"""
    root = (media_root or settings.media_root_path).resolve()
    with get_cursor() as cur:
        cur.execute("SELECT storage_key FROM file_object WHERE status = 'active'")
        rows = cur.fetchall() or []
    db_keys = {str(r["storage_key"]).replace("\\", "/") for r in rows if r.get("storage_key")}

    disk_files: dict[str, Path] = {}
    if root.exists():
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if rel.startswith(".thumbnails/"):
                continue
            disk_files[rel] = path

    missing_on_disk = sorted(k for k in db_keys if k not in disk_files)
    orphan_files = sorted(k for k in disk_files if k not in db_keys)
    deleted_orphans: list[str] = []
    if apply_delete:
        for rel in orphan_files:
            disk_files[rel].unlink(missing_ok=True)
            deleted_orphans.append(rel)
    return {
        "previewOnly": not apply_delete,
        "activeDbCount": len(db_keys),
        "diskFileCount": len(disk_files),
        "missingOnDisk": missing_on_disk,
        "orphanFiles": orphan_files,
        "deletedOrphans": deleted_orphans,
    }


def proxy_file(file_id: str) -> tuple[Path, str]:
    """返回 (本地文件路径, mimetype)，失败抛 FileProxyError。"""
    fid = re.sub(r"[^0-9A-Za-z_-]", "", file_id or "")
    if not fid:
        raise FileProxyError(400, "无效文件 id")

    ttl_seconds = int(getattr(settings, "FILE_CACHE_TTL_SECONDS", 7 * 24 * 3600))
    max_cache_bytes = int(getattr(settings, "FILE_CACHE_MAX_BYTES", 200 * 1024 * 1024))
    now = time.time()

    def _find_cached() -> tuple[Path, str] | None:
        for ext in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf"):
            cached = LOGO_CACHE / f"{fid}{ext}"
            if cached.exists() and cached.stat().st_size > 0:
                if ttl_seconds > 0 and now - cached.stat().st_mtime > ttl_seconds:
                    cached.unlink(missing_ok=True)
                    continue
                mime = mimetypes.guess_type(str(cached))[0] or "application/octet-stream"
                return cached, mime
        return None

    hit = _find_cached()
    if hit:
        return hit

    with _proxy_lock(fid):
        hit = _find_cached()
        if hit:
            return hit

        source_url = settings.SZTE_FILE_URL
        _split = urlsplit(source_url)
        allowed_hosts = _allowed_proxy_hosts(source_url)
        allow_private = bool(getattr(settings, "FILE_PROXY_ALLOW_PRIVATE_NET", False))
        allow_http = _split.scheme.lower() == "http" or allow_private
        url = source_url.format(file_id=fid)
        _validate_proxy_url(
            url,
            allowed_hosts=allowed_hosts,
            allow_private=allow_private,
            allow_http=allow_http,
        )
        referer = f"{_split.scheme}://{_split.netloc}/"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": referer,
                "Accept": "image/*,application/pdf,*/*;q=0.8",
            },
        )
        max_proxy_bytes = getattr(settings, "MAX_PROXY_BYTES", None) or (settings.MAX_UPLOAD_BYTES * 4)
        try:
            with _open_proxy_request(
                req,
                allowed_hosts=allowed_hosts,
                allow_private=allow_private,
                allow_http=allow_http,
                timeout=30,
            ) as resp:
                ctype = (resp.headers.get("Content-Type") or "application/octet-stream").split(";")[0].strip()
                chunks: list[bytes] = []
                total = 0
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_proxy_bytes:
                        raise FileProxyError(413, "源站文件超过代理大小上限")
                    chunks.append(chunk)
                content = b"".join(chunks)
        except FileProxyError:
            raise
        except urllib.error.HTTPError as e:
            raise FileProxyError(502, f"源站文件获取失败: HTTP {e.code}")
        except Exception as e:
            logging.getLogger("nanshan.error").warning("file proxy fetch failed file_id=%s err=%r", fid, e)
            raise FileProxyError(502, "源站文件获取失败")

        if not content:
            raise FileProxyError(404, "空文件")

        ext, safe_mime = _validate_proxy_payload(ctype, content)
        path = LOGO_CACHE / f"{fid}{ext}"
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp.write_bytes(content)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
        evict_proxy_cache(LOGO_CACHE, max_cache_bytes, ttl_seconds, now=now)
        return path, safe_mime

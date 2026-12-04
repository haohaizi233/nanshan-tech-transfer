"""P5-A / A04：文件代理 SSRF/MIME/并发去重/缓存淘汰与生命周期巡检测试。"""

import concurrent.futures
import http.server
import os
import sys
import threading
import time
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings
from modules.file import service as file_service
from modules.file.service import (
    FileProxyError,
    audit_media_consistency,
    evict_proxy_cache,
    proxy_file,
)


def _valid_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (4, 4), (10, 20, 30)).save(buf, format="PNG")
    return buf.getvalue()


class _TestUpstreamHandler(http.server.BaseHTTPRequestHandler):
    hits: dict[str, int] = {}
    lock = threading.Lock()

    def log_message(self, format, *args):
        return

    def do_GET(self):
        with self.lock:
            self.hits[self.path] = self.hits.get(self.path, 0) + 1
        if self.path == "/files/valid":
            time.sleep(0.05)
            body = _valid_png_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/files/spoofed":
            body = b"<html><script>alert(1)</script></html>"
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/files/html":
            body = b"<html><body>hi</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/files/huge":
            body = _valid_png_bytes() + b"0" * 4096
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/files/redirect-evil":
            self.send_response(302)
            self.send_header("Location", "https://evil.example/payload.png")
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()


@pytest.fixture
def upstream_server():
    _TestUpstreamHandler.hits = {}
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _TestUpstreamHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


class TestA04FileProxyAndLifecycle:
    def test_concurrent_proxy_deduplicates_and_caches_valid_png(self, upstream_server, tmp_path, monkeypatch):
        port = upstream_server.server_address[1]
        monkeypatch.setattr(file_service, "LOGO_CACHE", tmp_path)
        monkeypatch.setattr(settings, "SZTE_FILE_URL", f"http://127.0.0.1:{port}/files/{{file_id}}")
        monkeypatch.setattr(settings, "FILE_PROXY_ALLOW_PRIVATE_NET", True)
        monkeypatch.setattr(settings, "FILE_PROXY_ALLOWED_HOSTS", "127.0.0.1")

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(lambda _: proxy_file("valid"), range(5)))

        assert all(mime == "image/png" and path.exists() for path, mime in results)
        assert _TestUpstreamHandler.hits.get("/files/valid") == 1

    def test_rejects_spoofed_mime_html_oversized_and_untrusted_redirect(self, upstream_server, tmp_path, monkeypatch):
        port = upstream_server.server_address[1]
        monkeypatch.setattr(file_service, "LOGO_CACHE", tmp_path)
        monkeypatch.setattr(settings, "SZTE_FILE_URL", f"http://127.0.0.1:{port}/files/{{file_id}}")
        monkeypatch.setattr(settings, "FILE_PROXY_ALLOW_PRIVATE_NET", True)
        monkeypatch.setattr(settings, "FILE_PROXY_ALLOWED_HOSTS", "127.0.0.1")
        monkeypatch.setattr(settings, "MAX_PROXY_BYTES", 512)

        with pytest.raises(FileProxyError):
            proxy_file("spoofed")
        with pytest.raises(FileProxyError):
            proxy_file("html")
        with pytest.raises(FileProxyError) as exc_huge:
            proxy_file("huge")
        assert exc_huge.value.http_status == 413
        with pytest.raises(FileProxyError):
            proxy_file("redirect-evil")

    def test_blocks_private_and_loopback_ip_by_default(self, upstream_server, tmp_path, monkeypatch):
        port = upstream_server.server_address[1]
        monkeypatch.setattr(file_service, "LOGO_CACHE", tmp_path)
        monkeypatch.setattr(settings, "SZTE_FILE_URL", f"http://127.0.0.1:{port}/files/{{file_id}}")
        monkeypatch.setattr(settings, "FILE_PROXY_ALLOW_PRIVATE_NET", False)
        monkeypatch.setattr(settings, "FILE_PROXY_ALLOWED_HOSTS", "127.0.0.1")

        with pytest.raises(FileProxyError) as exc:
            proxy_file("valid")
        assert "内网或回环" in exc.value.msg

    def test_cache_ttl_lru_eviction_and_tmp_cleanup(self, tmp_path):
        stale = tmp_path / "stale.png"
        stale.write_bytes(b"a" * 100)
        os.utime(stale, (1000, 1000))

        old_lru = tmp_path / "old.png"
        old_lru.write_bytes(b"b" * 100)
        os.utime(old_lru, (time.time() - 20, time.time() - 20))

        fresh = tmp_path / "fresh.png"
        fresh.write_bytes(b"c" * 100)

        tmp_orphan = tmp_path / ".fresh.png.deadbeef.tmp"
        tmp_orphan.write_bytes(b"tmp")

        stats = evict_proxy_cache(tmp_path, max_bytes=120, ttl_seconds=60)
        assert stats["removedExpired"] == 1
        assert stats["removedEvicted"] == 1
        assert not stale.exists()
        assert not old_lru.exists()
        assert not tmp_orphan.exists()
        assert fresh.exists()

    def test_audit_media_consistency_preview_only_does_not_delete(self, tmp_path):
        (tmp_path / "1").mkdir()
        (tmp_path / "1" / "keep.png").write_bytes(b"ok")
        (tmp_path / "1" / "orphan.png").write_bytes(b"orphan")
        (tmp_path / ".thumbnails").mkdir()
        (tmp_path / ".thumbnails" / "1.jpg").write_bytes(b"thumb")

        class _Cur:
            def execute(self, sql, params=()):
                pass

            def fetchall(self):
                return [{"storage_key": "1/keep.png"}, {"storage_key": "1/missing.png"}]

        cm = type("_CM", (), {"__enter__": lambda s: _Cur(), "__exit__": lambda s, *a: False})()
        with patch("modules.file.service.get_cursor", return_value=cm):
            report = audit_media_consistency(tmp_path, apply_delete=False)

        assert report["previewOnly"] is True
        assert report["missingOnDisk"] == ["1/missing.png"]
        assert report["orphanFiles"] == ["1/orphan.png"]
        assert report["deletedOrphans"] == []
        assert (tmp_path / "1" / "orphan.png").exists()

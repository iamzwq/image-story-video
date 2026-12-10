"""HTTP：只认本机访问，把 /api/ 交给登记的接口函数，其余当作网页和素材文件发出去（支持断点续传和缓存）。"""
from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import re
import socket
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from core.cli import UserError
from core.project import ASSET_DIR, OUT_DIR, ROOT

from .errors import HttpError

DIST_DIR = ROOT / "web" / "dist"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8", ".md": "text/markdown; charset=utf-8",
    ".srt": "application/x-subrip; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".webp": "image/webp", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
    ".mp4": "video/mp4", ".otf": "font/otf", ".ttf": "font/ttf", ".woff2": "font/woff2", ".ico": "image/x-icon",
}


@dataclass
class Request:
    query: dict[str, str]
    body: dict


@dataclass
class Binary:
    data: bytes
    content_type: str


ROUTES: list[tuple[str, re.Pattern, Callable]] = []


def route(method: str, pattern: str) -> Callable:
    def register(fn: Callable) -> Callable:
        ROUTES.append((method, re.compile(pattern), fn))
        return fn
    return register


def safe_file(base: Path, rel: str) -> Path | None:
    """base 文件夹里的文件；不允许跳出 base，也不提供以 . 开头的文件。"""
    parts = [p for p in re.split(r"[\\/]", rel) if p]
    if not parts or any(p.startswith(".") for p in parts):
        return None
    path = base.joinpath(*parts).resolve()
    root = base.resolve()
    return path if root in path.parents and path.is_file() else None


NO_BUILD_PAGE = """<!doctype html><meta charset="utf-8"><title>图文口播视频</title>
<body style="font-family:system-ui,sans-serif;padding:40px;line-height:1.8">
<h2>网页还没有构建</h2><p>请在项目文件夹里运行 <code>npm run web</code>（会先构建网页再启动）。</p></body>"""


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Windows 上 SO_REUSEADDR 会让两个程序同时占用同一个端口，端口被占用时应该直接报错
    allow_reuse_address = os.name != "nt"
    local_only = True


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ImageStoryVideo"
    server: Server

    def log_message(self, format: str, *args) -> None:  # 不逐条打印请求
        pass

    def do_GET(self) -> None:
        self.handle_request("GET")

    def do_HEAD(self) -> None:
        self.handle_request("HEAD")

    def do_POST(self) -> None:
        self.handle_request("POST")

    def do_PUT(self) -> None:
        self.handle_request("PUT")

    def send_response(self, code: int, message: str | None = None) -> None:
        self.response_started = True
        super().send_response(code, message)

    def handle_request(self, method: str) -> None:
        self.response_started = False  # 同一个连接会处理多个请求
        url = urlsplit(self.path)
        path = unquote(url.path)
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            body = self.read_json() if method in ("POST", "PUT") else {}
            if not self.host_allowed():
                raise HttpError(403, "只允许通过本机地址（127.0.0.1 或 localhost）或 IP 地址访问")
            if path.startswith("/api/"):
                self.handle_api(method, path, Request(query, body))
            elif method in ("GET", "HEAD"):
                self.handle_static(path, query, method == "HEAD")
            else:
                raise HttpError(405, "不支持这个请求")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception as err:
            if isinstance(err, UserError):
                err = HttpError(400, str(err))
            if not isinstance(err, HttpError):
                traceback.print_exc()
            if method in ("POST", "PUT") or not isinstance(err, HttpError):
                self.close_connection = True
            if self.response_started:  # 响应已经发出一半，不能再接着写错误信息，断开连接让浏览器重试
                self.close_connection = True
                return
            with contextlib.suppress(OSError):
                if isinstance(err, HttpError):
                    self.send_json({"error": err.message, "code": err.code}, err.status)
                else:
                    self.send_json({"error": "网页后台出错了，详情见运行 npm run web 的终端窗口"}, 500)

    def read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise HttpError(400, "Content-Length 格式不对") from None
        if length < 0:
            raise HttpError(400, "Content-Length 不能为负数")
        if length > 10_000_000:
            raise HttpError(413, "内容太大")
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            raise HttpError(415, "只接受 JSON")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise HttpError(400, "JSON 格式不对") from None
        if not isinstance(data, dict):
            raise HttpError(400, "JSON 格式不对")
        return data

    def host_allowed(self) -> bool:
        """检查 Host，防止别的网站用 DNS 重绑定的办法访问这里：重绑定要用对方的域名，所以只认本机地址，
        监听局域网时再加上 IP 地址和本机的计算机名。"""
        host = (self.headers.get("Host") or "").lower()
        name = host[1:].split("]", 1)[0] if host.startswith("[") else host.rsplit(":", 1)[0]
        if name in LOCAL_HOSTS:
            return True
        if self.server.local_only:
            return False
        try:
            ipaddress.ip_address(name)
            return True
        except ValueError:
            return name in {socket.gethostname().lower(), socket.getfqdn().lower()}

    def same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        return not origin or urlsplit(origin).netloc.lower() == (self.headers.get("Host") or "").lower()

    def handle_api(self, method: str, path: str, req: Request) -> None:
        if method != "GET" and not self.same_origin():
            raise HttpError(403, "拒绝了来自其他网站的请求")
        for route_method, pattern, handler in ROUTES:
            m = pattern.fullmatch(path)
            if m and route_method == method:
                result = handler(req, *m.groups())
                if isinstance(result, Binary):
                    self.send_bytes(result.data, result.content_type, "max-age=3600")
                else:
                    self.send_json(result)
                return
        raise HttpError(404, "没有这个接口")

    def send_bytes(self, data: bytes, content_type: str, cache: str = "no-store", status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_json(self, data, status: int = 200) -> None:
        self.send_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8",
                        status=status)

    def handle_static(self, path: str, query: dict[str, str], head: bool) -> None:
        if path in ("/", "/index.html"):
            index = DIST_DIR / "index.html"
            if not index.is_file():
                return self.send_bytes(NO_BUILD_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return self.send_file(index, head, "no-cache")
        if path.startswith("/out/"):
            file = safe_file(OUT_DIR, path[5:])
        else:
            file = safe_file(DIST_DIR, path) or safe_file(ASSET_DIR, path)
        if file is None:
            raise HttpError(404, "找不到这个文件")
        # 带版本号的网址和构建出的文件（文件名里有哈希）内容不会变，其余每次都向服务器确认
        immutable = "v" in query or path.startswith("/assets/")
        self.send_file(file, head, "public, max-age=31536000, immutable" if immutable else "no-cache",
                       query.get("download"))

    def send_file(self, file: Path, head: bool, cache: str, download: str | None = None) -> None:
        st = file.stat()
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        sent = [t.strip().removeprefix("W/") for t in (self.headers.get("If-None-Match") or "").split(",")]
        if etag in sent or "*" in sent:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        size = st.st_size
        start, end, status = 0, size - 1, 200
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", (self.headers.get("Range") or "").strip())
        if m and size and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:  # bytes=-500：最后 500 个字节
                start = max(0, size - int(m.group(2)))
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", CONTENT_TYPES.get(file.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(end - start + 1 if size else 0))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", etag)
        self.send_header("Last-Modified", formatdate(st.st_mtime, usegmt=True))
        self.send_header("Cache-Control", cache)
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download:
            name = re.sub(r'[\\/:*?"<>|\r\n]+', "_", download).strip() or file.name
            self.send_header("Content-Disposition",
                             f"attachment; filename=\"{quote(file.name)}\"; filename*=UTF-8''{quote(name)}")
        self.end_headers()
        if head or not size:
            return
        # 每次只打开文件读一小段：浏览器慢慢接收时也不会一直占着文件，脚本才能替换它（Windows 上打开着的文件不能被替换）
        pos = start
        with contextlib.suppress(FileNotFoundError, PermissionError):  # 发送途中文件被删掉或正在被替换
            while pos <= end:
                with open(file, "rb") as f:
                    f.seek(pos)
                    chunk = f.read(min(1 << 20, end - pos + 1))
                if not chunk:
                    break
                self.wfile.write(chunk)
                pos += len(chunk)
        if pos <= end:  # 文件中途变短了：没法按 Content-Length 发完，断开连接，浏览器会重新请求
            self.close_connection = True

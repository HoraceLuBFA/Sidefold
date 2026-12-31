"""Loopback-only editor. The key is available only to the current user."""

import ctypes
import fcntl
import json
import os
import plistlib
import secrets
import select
import signal
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, editor
from .storage import Problem, atomic, read

WEB = Path(__file__).parent / "web"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/ui.css": ("ui.css", "text/css"),
    "/main.js": ("main.js", "text/javascript"),
    "/groups.js": ("groups.js", "text/javascript"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
}


class Web(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, status, value, mime="application/json"):
        payload = (
            value
            if isinstance(value, bytes)
            else json.dumps(value, ensure_ascii=False).encode()
        )
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in ASSETS:
            return self.send(404, {})
        asset, mime = ASSETS[self.path]
        self.send(200, (WEB / asset).read_bytes(), mime)

    def do_POST(self):
        if (
            self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != "http://" + self.server.host
            or not secrets.compare_digest(
                self.headers.get("X-Finder-Key", "").encode(), self.server.key.encode()
            )
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send(403, {"error": "请从 Sidefold 重新打开面板。"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 131072:
                raise Problem("请求长度异常。")
            body = json.loads(self.rfile.read(n))
            if not isinstance(body, dict):
                raise Problem("请求格式错误。")
            result = editor.dispatch(self.path, body)
        except Problem as exc:
            return self.send(409, {"error": str(exc)})
        except (ValueError, TypeError, KeyError, RecursionError):
            return self.send(400, {"error": "输入格式有误，请刷新核对。"})
        except Exception:
            return self.send(500, {"error": "操作中断，请刷新并检查访达与目录权限。"})
        self.send(200, result)


class Server(ThreadingHTTPServer):
    daemon_threads = False

    def get_request(self):
        client, addr = super().get_request()
        client.settimeout(15)
        return client, addr

    def handle_error(self, *a):
        pass


def activated(port):
    """Support in-place updates of existing launchd socket installations."""
    if not (editor.ROOT / "access").is_file():
        raise Problem("请先准备本地访问凭证。")
    lib = ctypes.CDLL(None)
    fd = ctypes.POINTER(ctypes.c_int)()
    count = ctypes.c_size_t()
    if (
        lib.launch_activate_socket(b"Web", ctypes.byref(fd), ctypes.byref(count))
        or count.value != 1
    ):
        raise Problem("缺少本地服务套接字。")
    srv = Server(("127.0.0.1", port), Web, bind_and_activate=False)
    srv.socket.close()
    srv.socket = socket.socket(fileno=fd[0])
    if srv.socket.getsockname() != ("127.0.0.1", port):
        raise Problem("本地监听地址有误。")
    srv.socket.listen(16)
    return srv


def protect_while_open():
    if editor.DEMO or editor.AGENT:
        return
    try:
        if not editor.agent_loaded() or not plistlib.loads(editor.managed.read_bytes()):
            return
        subprocess.run(
            [str(editor.BIN / "FinderFavorites"), "--repair"],
            timeout=8,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "SIDEFOLD_HOME": str(editor.ROOT)},
        )
    except (
        OSError,
        Problem,
        ValueError,
        plistlib.InvalidFileException,
        subprocess.TimeoutExpired,
    ):
        pass


def connection(root):
    compat = read(root / "compat.json")
    if compat:
        # A private migration record, never part of a build.
        return int(compat["port"]), Path(compat["keyFile"]).read_text().strip()
    state = read(root / "service.json", {})
    if not state:
        raise Problem("请先启动 Sidefold。")
    return int(state["port"]), state["key"]


def loopback(root):
    # Keep the same browser origin for view settings when the old port is free.
    path = root / "port.json"
    try:
        port = read(path)
        if type(port) is int and 1024 <= port <= 65535:
            return Server(("127.0.0.1", port), Web)
    except (OSError, Problem):
        pass
    srv = Server(("127.0.0.1", 0), Web)
    try:
        atomic(path, srv.server_port)
    except OSError:
        srv.server_close()
        raise
    return srv


def serve(*, activated_port=None, launch=False, announce=None, parent=None):
    editor.initialize()
    lock = (editor.ROOT / "editor.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise Problem("Sidefold 已在运行。")
    service = editor.ROOT / "service.json"
    stopping = threading.Event()

    def stop(*args):
        stopping.set()

    if threading.current_thread() == threading.main_thread():
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
    try:
        with (
            activated(activated_port) if activated_port else loopback(editor.ROOT)
        ) as srv:
            port = srv.socket.getsockname()[1]
            srv.host = f"127.0.0.1:{port}"
            srv.key = (
                (editor.ROOT / "access").read_text().strip()
                if activated_port
                else secrets.token_urlsafe(32)
            )
            if len(srv.key) < 32:
                raise Problem("本地访问凭证无效。")
            if not activated_port:
                atomic(
                    service,
                    dict(version=__version__, key=srv.key, port=port, pid=os.getpid()),
                )
                if launch:
                    from .client import open_panel

                    open_panel(editor.ROOT)
                if announce:
                    announce()
            idle = time.monotonic()
            next_check = idle
            while not stopping.is_set():
                if parent is not None and os.getppid() != parent:
                    break
                if select.select([srv.socket], [], [], 1)[0]:
                    srv.handle_request()
                    idle = time.monotonic()
                now = time.monotonic()
                if activated_port:
                    if now - idle > 45 and not editor.picker_lock.locked():
                        break
                elif now >= next_check:
                    protect_while_open()
                    next_check = now + 15
    finally:
        if not activated_port:
            service.unlink(missing_ok=True)
            entry = editor.ROOT / "Open Sidefold.html"
            if launch and entry.is_file() and not entry.is_symlink():
                entry.unlink(missing_ok=True)
        lock.close()

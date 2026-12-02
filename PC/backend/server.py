"""Loopback-only, authenticated HTTP bridge. Standard library, offline assets.

Random launch token, Host/Origin checks, one controller owner, bounded bodies,
fixed asset allowlist; no arbitrary file access or raw serial command endpoint.
"""
from concurrent.futures import TimeoutError as FutureTimeout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
from pathlib import Path
import re
import secrets
import sys
from urllib.parse import parse_qs, urlsplit
import webbrowser

from controller import Controller, UserError

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8")}
ACTIONS = {"connect", "disconnect", "upload", "play", "stop", "gain", "volume", "query", "demo"}


class PlayerServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, controller, token):
        super().__init__(address, Handler)
        self.controller = controller
        self.token = token
        self.authority = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.authority


class Handler(BaseHTTPRequestHandler):
    server_version = "MusicboxLocal/8"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, payload, content_type="application/json; charset=utf-8"):
        if isinstance(payload, (dict, list)):
            payload = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        elif isinstance(payload, str):
            payload = payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _check(self, api=False):
        if self.headers.get("Host") != self.server.authority:
            self._send(403, {"error": "只允许通过本机 127.0.0.1 访问"})
            return None
        origin = self.headers.get("Origin")
        if origin and origin != self.server.origin:
            self._send(403, {"error": "拒绝跨站请求"})
            return None
        if not api:
            return True
        key = self.headers.get("X-Musicbox-Key", "")
        client = self.headers.get("X-Client-Id", "")
        if not key.isascii() or not secrets.compare_digest(key, self.server.token):
            self._send(403, {"error": "启动凭证已失效，请用启动窗口给出的地址重新打开"})
            return None
        if not re.fullmatch(r"[A-Za-z0-9-]{16,80}", client):
            self._send(403, {"error": "无效的页面会话"})
            return None
        return client

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ASSETS:
            if self._check():
                name, mime = ASSETS[path]
                self._send(200, (ROOT / "web" / name).read_bytes(), mime)
            return
        client = self._check(api=True)
        if not client:
            return
        try:
            if path == "/api/state":
                state = self.server.controller.touch(client)
                owner = self.server.controller.owner or self.server.controller.import_client
                state["other_owner"] = bool(owner and owner != client)
                self._send(200, state)
            elif path in ("/api/ports", "/api/timeline", "/api/logs"):
                self._send(200, self.server.controller.call(path[5:], client))
            elif path == "/api/midi":
                self._send(200, self.server.controller.call("midi", client), "audio/midi")
            else:
                self._send(404, {"error": "未找到页面"})
        except (UserError, OSError) as exc:
            self._send(409, {"error": str(exc)})
        except FutureTimeout:
            self._send(503, {"error": "后台响应超时，结果不确定，请检查状态，不要重复播放。"})

    def do_POST(self):
        client = self._check(api=True)
        if not client:
            return
        parsed = urlsplit(self.path)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            limits = {"/api/midi": 16 * 1024 * 1024, "/api/audio": 256 * 1024 * 1024}
            limit = limits.get(parsed.path, 4096)
            if length <= 0 or length > limit or self.headers.get("Transfer-Encoding"):
                self._send(413, {"error": "文件为空或过大。MIDI 上限 16 MiB，音频上限 256 MiB。"})
                return
            self.connection.settimeout(60 if parsed.path == "/api/audio" else 5)
            body = self.rfile.read(length)
            if len(body) != length:
                raise UserError("请求内容未传输完整")
            if parsed.path in ("/api/midi", "/api/audio"):
                params = parse_qs(parsed.query)
                options = json.loads(self.headers.get("X-Score-Options", "{}"))
                if not isinstance(options, dict):
                    raise UserError("转换参数必须为对象")
                action = "load_audio" if parsed.path == "/api/audio" else "load"
                result = self.server.controller.call(
                    action, client, data=body, name=params.get("name", ["曲目.mid"])[0],
                    options=options,
                    **({"start": options.get("audio_start", 0), "seconds": options.get("audio_seconds", 0),
                        "arrangement": options.get("audio_arrangement", "full")}
                       if action == "load_audio" else {}),
                )
            elif parsed.path == "/api/action":
                data = json.loads(body)
                if not isinstance(data, dict) or data.get("action") not in ACTIONS:
                    raise UserError("不支持的操作")
                args = data.get("args", {})
                if not isinstance(args, dict):
                    raise UserError("操作参数必须为对象")
                result = self.server.controller.call(data["action"], client, **args)
            else:
                self._send(404, {"error": "不支持的接口"})
                return
            self._send(200, result)
        except (UserError, ValueError, TypeError, KeyError) as exc:
            self._send(400, {"error": str(exc)})
        except (OSError, FutureTimeout) as exc:
            self._send(503, {"error": "操作未确认：" + str(exc)})
        except Exception:
            self._send(500, {"error": "后台操作失败，请查看本地启动窗口。"})
            import traceback
            traceback.print_exc()


def main():
    parser = argparse.ArgumentParser(description="V8 时值网页播放器")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    controller = Controller()
    token = secrets.token_urlsafe(32)
    try:
        server = PlayerServer(("127.0.0.1", args.port), controller, token)
    except OSError:
        server = PlayerServer(("127.0.0.1", 0), controller, token)
    controller.start()
    url = f"{server.origin}/#key={token}"
    print("\n  MUSICBOX / V8 时值网页播放器\n")
    print("  " + url)
    print("\n  仅本机访问，不依赖互联网。不自动连接串口或开始播放。")
    print("  在 Vitis 运行 V8，确认 READY V8，再连接播放器。")
    print("  保留此窗口；退出前先在网页停止并断开，再按 Ctrl+C。\n", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        controller.close()
        server.server_close()
        print("本地服务已退出。若串口故障或窗口被强制关闭，不能保证板端已停音。")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()

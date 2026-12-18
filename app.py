"""Local-only UI for the saved-act predictor. Requires Python 3.11+."""
from __future__ import annotations

import argparse
import gzip
import json
import math
import socket
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from sts2 import SaveFile, predict_route_cards
from sts2 import live_save

ROOT = Path(__file__).resolve().parent
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/water.js": ("water.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/sky.svg": ("sky.svg", "image/svg+xml"),
    "/icons.svg": ("icons.svg", "image/svg+xml"),
}


def parse_save(source: str) -> SaveFile:
    if not isinstance(source, str) or not source.strip():
        raise ValueError("存档是空的，等待游戏保存。")
    try:
        raw = json.loads(source.lstrip("\ufeff"))
    except json.JSONDecodeError as exc:
        raise ValueError("无法读取 JSON，请选择原始的 current_run.save 或 current_run_mp.save。") from exc
    if not isinstance(raw, dict) or not raw.get("acts") or not raw.get("players"):
        raise ValueError("缺少幕或玩家信息，请选择进行中的对局存档。")
    if not isinstance(raw["players"], list) or len(raw["players"]) > 16:
        raise ValueError("无法识别玩家列表。")
    for i, owner in enumerate([raw, *raw["players"]]):
        rngs = owner.get("rng", {}).get("rngs", {})
        required = ("rewards", "shops", "transformations") if i else ("unknown_map_point",)
        for name in required:
            state = rngs.get(name) or {}
            words = [state.get(k) for k in ("s0", "s1", "s2", "s3")]
            if any(type(v) is not int or not 0 <= v < 2**64 for v in words) or not any(words):
                raise ValueError(f"随机状态 {name} 缺失或已损坏，请使用未经编辑的存档。")
        if not all(isinstance(v, (int, float)) and math.isfinite(v)
                   for v in owner.get("odds", {}).values()):
            raise ValueError("存档概率字段有误。")
        if i and (len(owner.get("deck", [])) > 1500 or len(owner.get("relics", [])) > 600):
            raise ValueError("牌组或遗物数量超出可处理范围。")
    return SaveFile(raw)


def analyze(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("请求参数有误。")
    if set(payload) - {"mode", "position", "player", "route", "actions", "version", "directory"}:
        raise ValueError("不支持的请求参数。")
    mode = payload.get("mode")
    directory = live_save.resolve_directory(payload.get("directory"))
    source, meta = live_save.read_active(mode, payload.get("version"), directory=directory)
    save = parse_save(source)
    player = payload.get("player", 0)
    if type(player) is int and player >= save.num_players and "route" not in payload:
        player = 0
    result = predict_route_cards(save, payload.get("route"), player_index=player,
                                 position=payload.get("position", "auto"), actions=payload.get("actions"))
    result["file"] = meta
    return result


def save_status(payload: dict) -> dict:
    if not isinstance(payload, dict) or set(payload) - {"directory"}:
        raise ValueError("仅支持设置存档目录。")
    folder = live_save.resolve_directory(payload.get("directory"))
    return dict(live_save.sources(folder), directory=str(folder or ""),
                defaultDirectory=str(live_save.SAVE_DIR or ""),
                available=bool(folder and folder.is_dir()))


class Handler(BaseHTTPRequestHandler):
    server_version = "Spire/1"

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def _send(self, data, mime="application/json", status=200):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if len(data) > 4096 and "gzip" in self.headers.get("Accept-Encoding", ""):
            data = gzip.compress(data, compresslevel=2)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _local(self):
        host = self.headers.get("Host")
        return (host in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
                and self.headers.get("Origin", f"http://{host}") == f"http://{host}")

    def do_GET(self):
        if not self._local():
            return self._send({"error": "仅限本机访问。"}, status=403)
        if self.path == "/api/saves":
            return self._send(save_status({}))
        entry = ASSETS.get(self.path)
        if not entry:
            return self._send({"error": "资源不存在。"}, status=404)
        filename, mime = entry
        self._send((ROOT / "web" / filename).read_bytes(), mime)

    def do_POST(self):
        if not self._local() or self.headers.get_content_type() != "application/json":
            return self._send({"error": "仅允许本机发送 JSON。"}, status=403)
        if self.path not in ("/api/predict", "/api/saves"):
            return self._send({"error": "接口不存在。"}, status=404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65536:
                return self._send({"error": "请求为空或过大。"}, status=413)
            payload = json.loads(self.rfile.read(size))
            if self.path == "/api/saves":
                return self._send(save_status(payload))
            with self.server.compute_lock:
                result = analyze(payload)
            self._send(result)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except live_save.SaveChanged as exc:
            self._send({"error": str(exc)}, status=409)
        except (KeyError, TypeError, IndexError, AttributeError, RecursionError, OverflowError,
                UnicodeError, json.JSONDecodeError):
            self._send({"error": "存档字段不完整或格式不兼容。请检查游戏版本和存档类型。"}, status=400)
        except ValueError as exc:
            self._send({"error": str(exc)[:240]}, status=400)

    def log_request(self, code="-", size="-"):
        if self.path != "/api/saves":
            super().log_request(code, size)


class LocalServer(ThreadingHTTPServer):
    def server_bind(self):
        # SO_REUSEADDR on Windows can bind on top of a running older version.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(port=0):
    server = LocalServer(("127.0.0.1", port), Handler)
    server.compute_lock = threading.Lock()
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    try:
        server = make_server(args.port)
    except OSError:
        server = make_server()
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"尖塔观星台  {url}\n请保留本窗口，按 Ctrl+C 退出。", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

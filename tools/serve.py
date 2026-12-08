"""serve.py —— 本地预览用的小静态服务器

为什么不用 `python -m http.server`：
    .mjs / .wasm / .task 这几个扩展名，Python 标准库给不出正确的 MIME，
    浏览器会拒绝执行 ES module（控制台报 "Expected a JavaScript module script"）。
    这个脚本补上映射，端口默认 8123，打开 http://localhost:8123 就能看页面。

用法：
    python tools/serve.py
    python tools/serve.py --port 9000
"""

from __future__ import annotations

import argparse
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXTRA_TYPES = {
    ".mjs": "application/javascript",
    ".js": "application/javascript",
    ".wasm": "application/wasm",
    ".task": "application/octet-stream",
    ".tflite": "application/octet-stream",
    ".json": "application/json",
    ".data": "application/octet-stream",
}


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        **EXTRA_TYPES,
    }

    def end_headers(self) -> None:
        # 本地调试时不要缓存，改完 js/css 刷新就生效
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:
        print(f"[serve] {self.address_string()} {fmt % args}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="起一个本地预览服务器")
    parser.add_argument("--port", type=int, default=8123)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    handler = functools.partial(Handler, directory=str(ROOT))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"本地预览：http://{args.host}:{args.port}/", flush=True)
    print("Ctrl+C 退出", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止", flush=True)


if __name__ == "__main__":
    main()

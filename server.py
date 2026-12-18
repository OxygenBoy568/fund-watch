#!/usr/bin/env python3
import argparse
import ipaddress
import json
import socket
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from market import api
from market.core import Problem, cache, require
from market.storage import ROOT

WEB = ROOT / "frontend/dist"
PAGES = {"/", "/overview", "/watch", "/index.html", "/forecast", "/clusters"}
STATIC = {
    **{
        s + ".css": "text/css"
        for s in ("style", "overview", "forecast", "clusters", "fund-detail")
    },
    **{
        s + ".js": "text/javascript"
        for s in (
            "app",
            "overview",
            "forecast",
            "forecast-jobs",
            "clusters",
            "fund-detail",
            "watchlist",
            "watch-score",
        )
    },
    "favicon.svg": "image/svg+xml",
}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, obj):
        name = None
        if isinstance(obj, tuple):
            body, mime, name = obj
        else:
            body = json.dumps(
                obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            ).encode()
            mime = "application/json"
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "/overview")
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
        )
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        port = self.server.server_address[1]
        host = self.headers.get("Host", "")
        local = ["localhost", "127.0.0.1", "[::1]"]
        allowed = [f"{h}:{port}" for h in local] + (local if port == 80 else [])
        require(
            ipaddress.ip_address(self.client_address[0]).is_loopback
            and host in allowed
            and self.headers.get("Origin") == "http://" + host,
            "只允许本机同源提交",
            403,
        )
        require(
            self.headers.get_content_type() == "application/json",
            "需要 application/json",
            415,
        )
        n = self.headers.get("Content-Length", "")
        require(
            len(self.headers.get_all("Content-Length", [])) == 1
            and not self.headers.get("Transfer-Encoding")
            and n.isdigit()
            and 1 <= int(n) <= 1024,
            "正文需为 1～1024 字节",
        )
        try:
            return json.loads(self.rfile.read(int(n)).decode("utf8"))
        except ValueError:
            raise Problem("JSON 无效")

    def route(self):
        url = urlsplit(self.path)
        path = url.path
        parts = path[5:].split("/")
        if self.command == "POST":
            require(path.startswith("/api/"), "接口不存在", 404)
            return api.post(parts, self.body())
        if path in ("/evaluation", "/evaluation/"):
            return 302, {}
        if path in PAGES or path[1:] in STATIC:
            f = "index.html" if path in PAGES else path[1:]
            require((WEB / f).is_file(), "请构建 React 前端", 503)
            return 200, ((WEB / f).read_bytes(), STATIC.get(f, "text/html"), None)
        require(path.startswith("/api/"), "页面不存在", 404)
        try:
            args = parse_qs(
                url.query, keep_blank_values=True, max_num_fields=20, errors="strict"
            )
        except ValueError:
            raise Problem("查询字段过多或编码无效")
        p = {}
        for k, values in args.items():
            multi = k == "type" and parts == ["clusters", "groups"]
            require(multi or len(values) == 1, "参数不能重复")
            if any(values):
                p[k] = values if multi else values[0]
        return 200, api.get(parts, p)

    def do_GET(self):
        try:
            try:
                self.reply(*self.route())
            except Problem as e:
                self.reply(
                    503 if self.command == "POST" and e.status == 502 else e.status,
                    dict(error=str(e)),
                )
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:
                traceback.print_exc()
                self.reply(500, dict(error="服务处理异常，请检查本机日志"))
        except (BrokenPipeError, ConnectionResetError):
            pass

    do_POST = do_GET


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--host", default="127.0.0.1", choices=["127.0.0.1", "localhost", "::1"]
    )
    parser.add_argument("--cache-seconds", type=int, default=300)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    if not (0 < args.port < 65536 and args.cache_seconds > 0):
        parser.error("端口或缓存时间无效")
    cache.ttl = args.cache_seconds
    if args.host == "::1":
        ThreadingHTTPServer.address_family = socket.AF_INET6
    try:
        server = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError:
        parser.error("端口被占用，可尝试 --port 8766")
    link = f"http://{'[::1]' if args.host == '::1' else args.host}:{args.port}/overview"
    print("基金观察", link, flush=True)
    if args.open:
        webbrowser.open(link)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        api.queue.close()
        api.requests.shutdown(cancel_futures=True)


if __name__ == "__main__":
    main()

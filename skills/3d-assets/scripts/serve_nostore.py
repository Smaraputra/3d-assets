"""Static file server for browser checks that sends Cache-Control: no-store.
python3's http.server sends no cache header, so Playwright and Chrome keep edited ES modules in their disk cache.
usage: python3 serve_nostore.py ROOT [PORT]     (binds 127.0.0.1, default port 8765)
"""
import functools
import http.server
import sys


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class Server(http.server.ThreadingHTTPServer):
    # socketserver's default listen backlog is 5: a scene page that fetches 14 GLBs at once got
    # ERR_CONNECTION_RESET on macOS for the overflow (measured 2026-12-12).
    request_queue_size = 128


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
    handler = functools.partial(Handler, directory=sys.argv[1])
    Server(("127.0.0.1", port), handler).serve_forever()


if __name__ == "__main__":
    main()

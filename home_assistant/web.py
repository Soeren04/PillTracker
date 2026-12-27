"""The page behind "Open web UI". Home Assistant passes it on after login (ingress), the app opens no port of its own.

GET  a file from the folder web
GET  network      size of the network
GET  benchmark    state of the benchmark, shown: number of the image that can be looked at
GET  benchmark/shown   that image and what the network said about it
POST benchmark    start it
POST look         judge a picture of the 3D cabinet, see explain.py
"""
import http.server
import json
import logging
import os
import pathlib

log = logging.getLogger("pilltracker")
FOLDER = pathlib.Path(__file__).resolve().parent / "web"
FILES = {p.relative_to(FOLDER).as_posix(): p for p in FOLDER.rglob("*") if p.is_file()}  # nothing else can be asked for
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".glb": "model/gltf-binary"}
GATE = os.environ.get("INGRESS_GATE", "172.30.32.2")  # the Supervisor. Everybody else is turned away
PORT = 8099
MAX_BYTES = 1_000_000


def server(service, version, port=PORT):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version, timeout = "HTTP/1.1", 30

        def answer(self, status, body=b"", kind="text/plain", **headers):
            self.send_response(status)
            for name, value in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff", **headers}.items():
                self.send_header(name, str(value))
            self.end_headers()
            self.wfile.write(body)

        def json(self, content, status=200):
            self.answer(status, json.dumps(content).encode(), "application/json")

        def benchmark(self):
            self.json({**service.benchmark_state, "shown": (service.benchmark_shown or {}).get("number", 0)})

        def allowed(self):
            if self.client_address[0] == GATE:
                return True
            self.close_connection = True
            self.answer(403)

        def do_GET(self):
            name = self.path.split("?")[0].strip("/") or "index.html"
            if not self.allowed():
                return
            if name == "benchmark":
                self.benchmark()
            elif name == "benchmark/shown":
                shown = service.benchmark_shown
                self.json(shown) if shown else self.answer(404)
            elif name == "network":
                self.json(service.explainer.facts)
            elif name not in FILES:
                self.answer(404)
            elif self.headers.get("If-None-Match") == f'"{version}"':
                self.answer(304, ETag=f'"{version}"')
            else:
                self.answer(200, FILES[name].read_bytes(), TYPES.get(FILES[name].suffix, "text/plain; charset=utf-8"), ETag=f'"{version}"')

        def do_POST(self):
            if not self.allowed():
                return
            length, name = self.headers.get("Content-Length") or "0", self.path.split("?")[0].strip("/")
            if not (length.isascii() and length.isdigit() and len(length) < 10 and int(length) <= MAX_BYTES):
                self.close_connection = True
                return self.answer(413)
            body = self.rfile.read(int(length))
            if name == "benchmark":
                service.start_benchmark()
                self.benchmark()
            elif name == "look":
                try:
                    self.json(service.explainer.look(json.loads(body)))
                except Exception as error:
                    log.warning("The page sent something unusable: %s", type(error).__name__)
                    self.answer(400)
            else:
                self.answer(404)

        def log_message(self, *args):
            pass

    return http.server.ThreadingHTTPServer(("0.0.0.0", port), Handler)

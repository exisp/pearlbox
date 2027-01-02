"""A stand-in for the model on localhost: it records every request and answers with scripted tool calls.

It is also set as the proxy for everything else, where it refuses the connection.
"""

import json
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer


class Server(ThreadingHTTPServer):
    def server_bind(self):
        TCPServer.server_bind(self)  # HTTPServer also looks up the name of this address, which takes 35 s on some Macs
        self.server_name, self.server_port = self.server_address

    def handle_error(self, *request):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # an agent that hangs up early is no news
            super().handle_error(*request)


@contextmanager
def stand_in(answer):
    """Serve `answer(body) -> events` until the block ends. Yields the base URL and the list of recorded bodies."""
    bodies = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                body = json.loads(raw)
            except ValueError:
                return self.refuse()
            events = answer(body) if isinstance(body, dict) and body.get("stream") else None
            if events is None:
                return self.refuse()
            bodies.append(body)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            for event in events:
                self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())

        def refuse(self):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_HEAD = do_CONNECT = refuse

        def log_message(self, *_):
            pass

    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", bodies
    finally:
        server.shutdown()
        server.server_close()

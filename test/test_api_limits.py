"""Byte caps on every response body, before parsing."""

import http.server
import os
import sys
import threading
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cli"))
from omarchy_pets import api

SENT = {}


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def chunked(self, status, total):
        self.send_response(status)
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        piece = b"x" * 65536
        sent = 0
        try:
            while sent < total:
                self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
                sent += len(piece)
            self.wfile.write(b"0\r\n\r\n")
        except (BrokenPipeError, ConnectionResetError):
            pass
        SENT[self.path] = sent

    def do_GET(self):
        if self.path == "/declared":
            self.send_response(200)
            self.send_header("Content-Length", str(10 * 1024 ** 3))
            self.end_headers()
            self.wfile.write(b"{}")
        elif self.path == "/stream":
            self.chunked(200, 64 * 1024 * 1024)
        elif self.path == "/error":
            self.chunked(500, 64 * 1024 * 1024)
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.send_header("Content-Length", str(10 * 1024 ** 3))
            self.end_headers()
        elif self.path == "/ok":
            body = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/zip":
            body = b"z" * (api.MAX_DOWNLOAD - 1)
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


class LimitTests(unittest.TestCase):
    def setUp(self):
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        os.environ["OMARCHY_PETS_API_BASE"] = f"http://127.0.0.1:{self.httpd.server_port}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def test_an_announced_oversize_body_is_refused_unread(self):
        with self.assertRaisesRegex(api.ServerError, "announced"):
            api.api_json("GET", "/declared")

    def test_an_endless_json_body_stops_at_the_cap(self):
        with self.assertRaisesRegex(api.ServerError, "more than"):
            api.api_json("GET", "/stream")

    def test_an_endless_error_body_stops_at_the_error_cap(self):
        with self.assertRaisesRegex(api.ServerError, f"more than {api.MAX_ERROR} bytes"):
            api.api_json("GET", "/error")

    def test_a_redirect_body_is_capped_too(self):
        with self.assertRaisesRegex(api.ServerError, "announced"):
            api.api_json("GET", "/redirect")

    def test_a_download_under_the_cap_arrives_whole(self):
        self.assertEqual(len(api.download("/zip")), api.MAX_DOWNLOAD - 1)

    def test_a_json_answer_under_the_cap_parses(self):
        self.assertEqual(api.api_json("GET", "/ok"), {"ok": True})


if __name__ == "__main__":
    unittest.main()

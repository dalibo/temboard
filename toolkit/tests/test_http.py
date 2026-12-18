import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest


class CookieHandler(BaseHTTPRequestHandler):
    # Refresh the session cookie at each response, as a server extending the
    # lifetime of its session does.
    received = []
    count = 0

    def do_GET(self):
        type(self).received.append(self.headers.get("Cookie"))
        type(self).count += 1
        self.send_response(200)
        expires = f"Wed, 01 Jan 2031 00:00:0{self.count}"
        self.send_header("Set-Cookie", f"sid=abc; Path=/; Expires={expires}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    CookieHandler.received = []
    CookieHandler.count = 0
    httpd = HTTPServer(("127.0.0.1", 0), CookieHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def test_client_sends_refreshed_cookie_once(server):
    from temboardtoolkit.http import TemboardClient

    client = TemboardClient("127.0.0.1", server.server_port, scheme="http")

    for _ in range(3):
        response = client.get("/")
        response.read()
        response.raise_for_status()

    assert [None, "sid=abc", "sid=abc"] == CookieHandler.received

"""Exercise the real request handler without opening a socket or submitting payments."""
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import qrcode

from server import Handler, Pending, Service


class MemoryConnection:
    def __init__(self, data):
        self.data = data
        self.output = BytesIO()

    def makefile(self, *unused):
        return BytesIO(self.data)

    def sendall(self, response):
        self.output.write(response)


class LocalHTTP(unittest.TestCase):
    def setUp(self):
        self.http = SimpleNamespace(server_port=18479, origin=None, service=Service(db_path=":memory:"))
        self.addCleanup(self.http.service.book.close)

    def request(self, path, payload=None, host="127.0.0.1:18479", origin="http://127.0.0.1:18479",
                marker=True, extra=""):
        verb = "GET" if payload is None else "POST"
        headers = f"{verb} {path} HTTP/1.0\r\nHost: {host}\r\n" + extra
        body = ""
        if payload is not None:
            body = json.dumps(payload)
            headers += f"Origin: {origin}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n"
            if marker:
                headers += "X-FirstSpend: demo\r\n"
        request = MemoryConnection((headers + "\r\n" + body).encode("ascii"))
        Handler(request, ("127.0.0.1", 8080), self.http)
        headers, data = request.output.getvalue().split(b"\r\n\r\n", 1)
        return int(headers.split()[1]), data

    def test_checkout_assets_match_offline_replay(self):
        import base64
        from export import page

        replay = page()
        for asset, signature in (("cedar-market.webp", b"RIFF"),
                                 ("vendor/GeistMono.woff2", b"wOF2"),
                                 ("vendor/HankenGrotesk.woff2", b"wOF2")):
            with self.subTest(asset=asset):
                status, body = self.request("/" + asset)
                self.assertEqual(status, 200)
                self.assertTrue(body.startswith(signature))
                self.assertEqual(replay.count(base64.b64encode(body).decode("ascii")), 1)

    def test_qr_is_local_and_only_encodes_public_invoice_link(self):
        secret = "e" * 64
        for host, origin, proxy in (("127.0.0.1:18479", "http://127.0.0.1:18479", None),
                                    ("demo.example", "https://demo.example", "https://demo.example")):
            self.http.origin = proxy
            code, result = self.request("/api/issue", {"merchant": secret, "amount": "35"},
                                        host=host, origin=origin)
            self.assertEqual(code, 200)
            self.assertNotIn(secret.encode(), result)
            order = json.loads(result)
            self.assertEqual(order["status"], "open")
            with patch("server.qrcode.make", wraps=qrcode.make) as encoder:
                code, svg = self.request("/api/qr/" + order["id"], host=host)
                self.assertEqual(code, 200)
                self.assertTrue(svg.startswith(b"<svg "))
                self.assertEqual(encoder.call_args.args, (origin + "/#pay/" + order["id"],))

    def test_uses_only_configured_host_and_origin(self):
        self.assertEqual(self.request("/api/health")[0], 200)
        self.assertEqual(self.request("/api/health", host="other.example")[0], 403)
        self.assertEqual(self.request("/api/issue", {}, marker=False)[0], 403)
        self.assertEqual(self.request("/api/issue", {}, origin="https://other.example")[0], 403)
        self.http.origin = "https://demo.example"
        self.assertEqual(self.request("/api/health", extra="X-Forwarded-Host: demo.example\r\n")[0], 403)
        self.assertEqual(self.request("/api/health", host="demo.example")[0], 200)
        self.assertEqual(self.request("/api/issue", {}, host="demo.example")[0], 403)

    def test_no_serving_private_files_or_guessing_unissued_qr(self):
        for path in ("/.firstspend.sqlite3", "/../orders.py", "/server.py",
                     "/api/qr/" + "a" * 32, "/api/qr/badid"):
            self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request("/api/issue", {"junk": "x" * 4096})[0], 413)

    def test_uncertain_result_is_explicit_never_synthetic_success(self):
        with patch.object(self.http.service, "dispatch", side_effect=Pending):
            code, result = self.request("/api/submit", {})
        self.assertEqual(code, 202)
        self.assertEqual(json.loads(result), {"pending": True})

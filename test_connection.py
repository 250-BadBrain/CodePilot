import json
import unittest
from http.client import HTTPConnection
from io import BytesIO
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError

from app import make_server
from provider import chat_url
from tasks import tasks


class Connection(unittest.TestCase):
    def test_endpoint(self):
        base = "https://example.invalid/v2"
        for suffix in ("", "/", "/chat/completions", "/chat/completions/"):
            self.assertEqual(chat_url(base + suffix), base + "/chat/completions")
        for value in ("http://example.invalid", base + "?key=bad", "https://user@a.example"):
            with self.assertRaises(ValueError):
                chat_url(value)

    @patch("provider.transport.open")
    def test_session(self, send):
        bank = tasks()
        server = make_server(bank, False, 0)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        host = f"127.0.0.1:{server.server_port}"

        def request(path, data=None, status=200):
            conn = HTTPConnection(host, timeout=5)
            conn.request(
                "GET" if data is None else "POST",
                path,
                json.dumps(data),
                {"Origin": "http://" + host, "Content-Type": "application/json"},
            )
            response = conn.getresponse()
            body = response.read()
            conn.close()
            self.assertEqual(response.status, status)
            self.assertNotIn(b"fake-secret", body)
            if status == 200:
                return json.loads(body.splitlines()[-1])

        def reply(text):
            return BytesIO(json.dumps({"choices": [{"message": {"content": text}}]}).encode())

        send.side_effect = [
            HTTPError("url", 401, "unauthorized", {}, None),
            reply("OK"),
            reply(bank["runs"].fixed),
        ]
        config = {
            "url": "https://example.invalid/v2",
            "model": "deepseek-v4.1-flash-1017",
            "token": "fake-secret",
        }
        self.assertIn("401", request("/connect", config)["error"])
        self.assertFalse(request("/config")["live"])
        request("/connect", config)
        self.assertTrue(request("/config")["live"])
        request("/run", {"key": "runs", "mode": "direct", "live": False}, 409)
        result = request("/run", {"key": "runs", "mode": "direct", "live": True})["result"]
        self.assertTrue(result["ok"])
        self.assertEqual(result["model"], config["model"])
        self.assertEqual(send.call_args.args[0].get_header("Authorization"), "Bearer fake-secret")
        request("/disconnect", {})
        self.assertFalse(request("/config")["live"])
        self.assertEqual(send.call_count, 3)

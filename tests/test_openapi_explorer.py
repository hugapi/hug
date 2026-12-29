"""Installed example, local schema, real inventory and keyboard-only terminal."""

import json
import runpy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

from test_runtime import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
APP = EXAMPLES / "openapi_explorer/app.py"


class Explorer(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        shutil.copyfile(APP, self.root / "app.py")

    def open(self, document):
        (self.root / "openapi.json").write_text(json.dumps(document))
        return runpy.run_path(str(self.root / "app.py"))

    def test_offline(self):
        url = "https://example.invalid/"
        with (
            patch("socket.getaddrinfo", side_effect=AssertionError),
            patch("socket.socket.connect", side_effect=AssertionError),
        ):
            app = self.open(
                {
                    "openapi": "3.1.0",
                    "servers": [{"url": url}],
                    "paths": {
                        "/books/{id}": {"get": {"responses": {"200": {"$ref": url}}}}
                    },
                }
            )
            app["explorer"]()
            get = "GET /books/{id}"
            self.assertIn(url, app["_inspect"](get))
            self.assertEqual(
                app["_target"]("/books/{id}", '{"id":"a/b","q":"x&y"}'),
                "/books/a%2Fb?q=x%26y",
            )
            for args in [
                (get, 0),
                (get, 80),
                (get, 80, '{"id":".."}'),
                (get, 80, '{"id":1}', "{}"),
                ("GET /missing", 80),
            ]:
                self.assertIn("No request sent", app["_send"](*args))

    def test_large_operation(self):
        app = self.open(
            {
                "openapi": "3.0.3",
                "paths": {"/": {"get": {"description": "example" * 5000}}},
            }
        )
        preview = app["_inspect"]("GET /")
        self.assertLess(len(preview), 16500)
        self.assertIn("See openapi.json", preview)

    def test_invalid_document(self):
        for document in [
            [],
            {"openapi": "2.0"},
            {"openapi": "3.1.0", "paths": {"/": {"get": False}}},
        ]:
            app = self.open(document)
            self.assertFalse(app["_operations"])
            self.assertIn("Cannot open", str(app["explorer"]()))

    def test_redirect_and_failure(self):
        with patch("http.client.HTTPConnection") as connection:
            send = self.open({"openapi": "3.1.0", "paths": {"/": {"get": {}}}})["_send"]
            client = connection.return_value
            response = client.getresponse.return_value.__enter__.return_value
            response.status = 302
            response.getheader.return_value = "https://example.invalid/"
            response.read.return_value = b"\x1b" + b"x" * 8192
            result = send("GET /", 8123)
            self.assertTrue(result.startswith("HTTP 302"))
            self.assertNotIn("\x1b", result)
            self.assertIn("truncated", result)
            connection.assert_called_once_with("127.0.0.1", 8123, timeout=3)
            client.request.assert_called_once()
            client.request.side_effect = TimeoutError
            self.assertIn("Check the local server", send("GET /", 8123))
            self.assertEqual(client.request.call_count, 2)
            self.assertEqual(client.close.call_count, 2)

    def inventory(self):
        project = shutil.copytree(EXAMPLES / "inventory", self.root / "inventory")
        host = self.enterContext(server(project, "app.py", dev=True))
        with urlopen(f"http://{host}/openapi.json", timeout=5) as response:
            return int(host.split(":")[1]), json.load(response)

    def test_inventory(self):
        port, document = self.inventory()
        send = self.open(document)["_send"]
        path = '{"sku":9}'
        get, put, delete = (
            method + " /items/{sku}" for method in ("GET", "PUT", "DELETE")
        )
        self.assertIn("HTTP 403", send(get, port, path))
        self.assertIn("No request sent", send(put, port, path, "{", True))
        self.assertIn("HTTP 201", send(put, port, path, '{"stock":8}', True))
        status, data = send(get, port, path, "", True).split("\n", 1)
        self.assertEqual(status, "HTTP 200")
        self.assertEqual(json.loads(data), {"sku": 9, "stock": 8})
        self.assertEqual(send(delete, port, path, "", True).strip(), "HTTP 204")
        self.assertIn("HTTP 404", send(get, port, path, "", True))

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux terminal")
    def test_keyboard(self):
        from test_tui_pty import Terminal

        port, document = self.inventory()
        terminal = Terminal()
        files = {
            "app.py": APP.read_text(),
            "openapi.json": json.dumps(document, sort_keys=True),
        }
        with terminal.launch("app.py", files=files):
            terminal.expect("Inspect offline")
            terminal.send("\t\r\r\t\t\r")
            terminal.expect("get_items_sku")
            # Choose PUT in the separate send form, then enter the port.
            terminal.send(f"\t\r\t\r\t\t\r{port}\r")
            terminal.expect("Reset Loopback Port")
            terminal.send('\r\x15{"sku":9}\r\r{"stock":8}\r\r\r')
            terminal.expect("Confirm action")
            terminal.send("\x1b")
            terminal.expect("Send to loopback")
            terminal.send("\r")
            terminal.expect("Confirm action")
            terminal.send("yes\r")
            terminal.expect("Completed")
            terminal.send("\x1bOF")
            # Any previous submission would make this a replacement (200).
            terminal.expect("HTTP 201")
            terminal.expect('"stock":8')
            terminal.send("q")

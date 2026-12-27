"""Transport-independent checks for the private browser rehearsal."""

import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

proxy = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "tools/check_flutter_proxy.py")
)


class PrivateProxyTests(unittest.TestCase):
    def test_require_loopback_only(self):
        for interfaces in ("", "eth0:", "lo:\n enp0s3:", "lo:\nlo:"):
            with (
                patch.object(
                    Path, "read_text", return_value="header\nheader\n" + interfaces
                ),
                self.assertRaises(RuntimeError),
            ):
                proxy["require_isolated"]()
        with patch.object(Path, "read_text", return_value="header\nheader\n lo: 0 0 0"):
            proxy["require_isolated"]()

    def test_exact_launch_url(self):
        parse = proxy["private_worker_url"]
        token = "a" * 64
        url = "http://127.0.0.1:4567/#" + token
        self.assertEqual(parse(url), (4567, token))
        for other in (
            "//localhost:4567",
            "//127.0.0.1:1023",
            "//127.0.0.1:65536",
            "//127.0.0.1:4567@localhost:4567",
            "//127.0.0.1:4567/session",
        ):
            with self.assertRaises(ValueError):
                parse("http:" + other + "/#" + token)
        for invalid in (url[:-1], url + "a", url + "\n", url.upper()):
            with self.assertRaises(ValueError):
                parse(invalid)

    def test_ephemeral_listener(self):
        config = proxy["config"](5123, 6123, "trial", "cert", "key")
        self.assertTrue(config["admin"]["disabled"])
        self.assertFalse(config["admin"]["config"]["persist"])
        server = config["apps"]["http"]["servers"]["trial"]
        self.assertEqual(server["listen"], ["127.0.0.1:5123"])
        allowed, denied = server["routes"]
        self.assertEqual(denied["handle"][0]["status_code"], 403)
        (upstream,) = allowed["handle"]
        self.assertEqual(upstream["upstreams"], [{"dial": "127.0.0.1:6123"}])
        self.assertIn("X-Hug-Trial", upstream["headers"]["request"]["delete"])
        self.assertEqual(
            config["logging"]["logs"]["default"]["writer"]["output"], "discard"
        )


if __name__ == "__main__":
    unittest.main()

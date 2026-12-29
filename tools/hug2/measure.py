"""Time the five operations in each disposable inventory trial, including discovery."""

import json
import statistics
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_use_contracts import Inventory


class Timed(Inventory):
    def exercise(self, client):
        samples = []

        def invoke(name, *args, **kwargs):
            start = time.perf_counter_ns()
            function = getattr(client, name)
            result = function(*args, **kwargs)
            samples.append((time.perf_counter_ns() - start) / 1e6)
            return result

        self.assertEqual(invoke("get_product", 42), 12)
        self.assertIs(invoke("reserve", 42, quantity=3), True)
        self.assertIs(invoke("reserve", 42), True)
        self.assertIs(invoke("reserve", 42, quantity=30), False)
        self.assertEqual(invoke("get_product", 42), 8)
        print(
            self._testMethodName,
            "ms",
            [round(n, 2) for n in samples],
            "median",
            round(statistics.median(samples), 2),
        )


if __name__ == "__main__":
    values = {"product": 42, "quantity": 3}
    start = time.perf_counter_ns()
    for _ in range(10000):
        data = json.dumps(values, allow_nan=False).encode()
        json.loads(data)
    print(
        "JSON payload bytes",
        len(data),
        "mean encode/decode us",
        (time.perf_counter_ns() - start) / 1e7,
    )
    suite = unittest.TestSuite(
        Timed("test_" + name)
        for name in ("local", "http", "socket", "mcp", "aws_offline")
    )
    result = unittest.TextTestRunner().run(suite)
    sys.exit(int(not result.wasSuccessful() or bool(result.skipped)))

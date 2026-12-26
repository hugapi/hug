"""Internal client executed by lambda_smoke.py inside an isolated Lambda image."""

import json
import os
import socket
import statistics
import subprocess
import sys
import time
import urllib.request

url = "http://127.0.0.1:8080/2015-03-31/functions/function/invocations"


def call(event):
    request = urllib.request.Request(url, json.dumps(event).encode())
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def measure(name):
    start = time.perf_counter()
    ref = {}
    if name == "bare":
        event = {"name": "Timothy"}
    else:
        description = call({"action": "describe", "name": name})
        ref = {"name": name, "action": "invoke", "id": description["id"]}
        event = dict(
            ref,
            values={"weight": 0} if name == "quote_shipping" else {"name": "Timothy"},
        )
    first = call(event)
    print(
        name, "first session ms", round(1000 * (time.perf_counter() - start), 2), first
    )
    assert not os.path.exists("/tmp/rejected"), "negative input reached handler"
    if name == "quote_shipping":
        assert first["status"] == "ok" and first["value"] == 0
        assert call(dict(ref, values={"weight": -1}))["status"] == "invalid"
        assert not os.path.exists("/tmp/rejected")
        assert call(dict(ref, values={"weight": 10}))["value"] == 12.5
        invalid = call(dict(ref, values={"weight": 99}))
        assert invalid["status"] == "output_failed" and "value" not in invalid, invalid
        return
    if name == "bare":
        assert first == "Hello Timothy"
    else:
        assert first["status"] == "ok" and first["value"] == "Hello Timothy"
    timings = []
    for _ in range(20):
        t = time.perf_counter()
        assert call(event) == first
        timings.append(time.perf_counter() - t)
    print(name, "warm median ms", round(1000 * statistics.median(timings), 2))


proc = subprocess.Popen(["/lambda-entrypoint.sh", sys.argv[1]], stdout=sys.stderr)
try:
    for _ in range(100):
        try:
            with socket.create_connection(("127.0.0.1", 8080), timeout=1):
                break
        except ConnectionRefusedError:
            time.sleep(0.05)
    measure(sys.argv[2])
finally:
    proc.terminate()
    proc.wait(timeout=8)

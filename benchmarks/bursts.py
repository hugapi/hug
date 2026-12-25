"""Compare useful results and drain times for identical short bursts on loopback."""

import hashlib
import json
import runpy
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter_ns as now

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

from http.client import HTTPConnection

PROFILE = runpy.run_path(str(Path(__file__).with_name("profile.py")))
SUPERVISOR = runpy.run_path(str(Path(__file__).with_name("reload.py")))["supervisor"]
APP = """import hug
import time

@hug.get("/quote")
def quote(ticket: int, delay: int):
    time.sleep(delay / 1000)
    return ticket
"""


def burst(clients, delay):
    start = now()
    for ticket, client in enumerate(clients):
        client.request("GET", f"/quote?ticket={ticket}&delay={delay}")
    sent = now()
    ok = 0
    for ticket, client in enumerate(clients):
        with client.getresponse() as response:
            body = json.loads(response.read())
            if response.status == 200 and body == ticket:
                ok += 1
            elif response.status != 503 or "did not start" not in body["error"]:
                raise RuntimeError((response.status, body))
    return {
        "ok": ok,
        "refused": len(clients) - ok,
        "send_ns": sent - start,
        "drain_ns": now() - start,
    }


def fingerprints():
    hashes = PROFILE["fingerprints"]()
    hashes["driver"] = PROFILE["digest"](__file__)
    hashes["fixture"] = hashlib.sha256(APP.encode()).hexdigest()
    hashes["helpers"] = {
        name: PROFILE["digest"](Path(__file__).with_name(name))
        for name in ("profile.py", "reload.py", "compare.py")
    }
    return hashes


def run():
    hashes = fingerprints()
    report = {}
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        root = Path(folder)
        (root / "app.py").write_text(APP)
        _, port = stack.enter_context(SUPERVISOR(root))
        clients = [HTTPConnection("127.0.0.1", port, timeout=5) for _ in range(24)]
        for client in clients:
            stack.callback(client.close)
        for delay in (2, 10):
            for _ in range(10):
                burst(clients, delay)
            report[delay] = [burst(clients, delay) for _ in range(100)]
    if hashes != fingerprints():
        raise RuntimeError("Build changed during run")
    environment = PROFILE["environment"]()
    environment["commands"] = {"dev": ["hug", "dev", "app.py"]}
    return {"environment": environment, "sha256": hashes, "bursts": report}


if __name__ == "__main__":
    print(json.dumps(run()))

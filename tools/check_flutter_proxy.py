"""Two private Chromium clients, one temporary loopback Caddy front end.

Run only in a disposable network namespace. No registry, trust store, real
identity provider, LAN listener or deployment is involved.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import runpy
import secrets
import select
import shutil
import socket
import ssl
import subprocess
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPSConnection
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
environment = runpy.run_path(str(HERE / "check_proxy.py"))["environment"]
HOST = "127.0.0.1"


def require_isolated():
    interfaces = Path("/proc/net/dev").read_text().splitlines()[2:]
    if [line.partition(":")[0].strip() for line in interfaces] != ["lo"]:
        raise RuntimeError("Start inside a loopback-only network namespace.")


def private_worker_url(url):
    match = re.fullmatch(
        r"http://127[.]0[.]0[.]1:([1-9][0-9]{3,4})/#([0-9a-f]{64})", url
    )
    if not match or not 1024 <= int(match[1]) <= 65535:
        raise ValueError("Expected the private Flutter worker URL.")
    return int(match[1]), match[2]


@contextmanager
def worker(root, venv, codes):
    shutil.copy(PROJECT / "examples/workshop_team/app.py", root)
    env = environment(root)
    env["HUG_PYTHON"] = str(venv / "bin/python")
    for name, value in codes.items():
        env[f"WORKSHOP_{name.upper()}"] = value
    with subprocess.Popen(
        [venv / "bin/hug", "web", "--sign-in", "--no-open", "app.py"],
        cwd=root,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as child:
        try:
            if not select.select([child.stdout], [], [], 15)[0]:
                raise TimeoutError("Flutter launch timed out.")
            yield private_worker_url(child.stdout.readline().strip())
        finally:
            child.terminate()


def ephemeral_tls(root):
    cert, key = root / "local.pem", root / "local.key"

    def openssl(*args, data=None):
        return subprocess.check_output(
            ["openssl", *args],
            input=data,
            cwd=root,
            env=environment(root),
            stderr=subprocess.DEVNULL,
        )

    openssl(
        "req",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:prime256v1",
        "-nodes",
        "-x509",
        "-days",
        "1",
        "-subj",
        "/CN=localhost",
        "-addext",
        "subjectAltName=IP:127.0.0.1",
        "-addext",
        "basicConstraints=critical,CA:FALSE",
        "-addext",
        "extendedKeyUsage=serverAuth",
        "-keyout",
        key,
        "-out",
        cert,
    )
    public = openssl("x509", "-in", cert, "-noout", "-pubkey")
    spki = openssl("pkey", "-pubin", "-outform", "DER", data=public)
    pin = base64.b64encode(hashlib.sha256(spki).digest()).decode()
    return cert, key, pin


def config(port, worker_port, trial, cert, key):
    # Pair the exact TLS authority and the worker selected by this process.
    # A matching Origin translates only its exact value. Duplicate headers
    # still reach the worker as duplicates and fail the worker's own check.
    site, backend = f"{HOST}:{port}", f"{HOST}:{worker_port}"
    origin = f"https://{site}"
    gate = {
        "expression": f"{{http.request.hostport}} == '{site}'",
        "header": {"X-Hug-Trial": [trial]},
    }
    request = {
        "delete": ["X-Hug-Trial", "Forwarded", "X-Forwarded-*"],
        "set": {"Host": [backend]},
        "replace": {
            "Origin": [
                {
                    "search_regexp": "^" + re.escape(origin) + "$",
                    "replace": "http://" + backend,
                }
            ]
        },
    }
    route = {
        "match": [
            {**gate, "method": ["GET"]},
            {
                **gate,
                "method": ["POST"],
                "path": ["/session"],
                "header": {**gate["header"], "Origin": [origin]},
            },
        ],
        "handle": [
            {
                "handler": "reverse_proxy",
                "upstreams": [{"dial": backend}],
                "headers": {"request": request},
            }
        ],
        "terminal": True,
    }
    server = {
        "listen": [site],
        "protocols": ["h1"],
        "automatic_https": {"disable": True},
        "tls_connection_policies": [{}],
        "routes": [
            route,
            {"handle": [{"handler": "static_response", "status_code": 403}]},
        ],
    }
    return {
        "admin": {"disabled": True, "config": {"persist": False}},
        "logging": {"logs": {"default": {"writer": {"output": "discard"}}}},
        "apps": {
            "tls": {
                "certificates": {
                    "load_files": [{"certificate": str(cert), "key": str(key)}]
                }
            },
            "http": {"servers": {"trial": server}},
        },
    }


@contextmanager
def proxy(root, port, worker_port, trial, cert, key):
    with subprocess.Popen(
        [shutil.which("caddy"), "run", "--config", "-"],
        cwd=root,
        env=environment(root),
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            process.stdin.write(
                json.dumps(config(port, worker_port, trial, cert, key)).encode()
            )
            process.stdin.close()
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("Caddy rejected the local configuration.")
                try:
                    with socket.create_connection((HOST, port), timeout=1):
                        break
                except ConnectionRefusedError:
                    time.sleep(0.04)
            else:
                raise TimeoutError("Caddy startup timed out.")
            yield
        finally:
            process.terminate()


def probe(port, cert, trial, session):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cafile=str(cert))
    site = f"{HOST}:{port}"
    origin = f"https://{site}"

    def request(
        *,
        host=site,
        gate=trial,
        origins=(origin,),
        token=session,
        method="POST",
        payload=None,
    ):
        connection = HTTPSConnection(HOST, port, context=context, timeout=4)
        try:
            connection.putrequest(
                method, "/session" if method == "POST" else "/", skip_host=True
            )
            connection.putheader("Host", host)
            if gate:
                connection.putheader("X-Hug-Trial", gate)
            connection.putheader("Forwarded", f"host={site};proto=https")
            connection.putheader("X-Forwarded-Host", site)
            body = None
            if method == "POST":
                for value in origins:
                    connection.putheader("Origin", value)
                connection.putheader("X-Hug-Session", token)
                connection.putheader("Content-Type", "application/json")
                body = json.dumps(payload or {"action": "open"}).encode()
                connection.putheader("Content-Length", len(body))
            connection.endheaders(body)
            response = connection.getresponse()
            data = response.read()
            if response.status == 200:
                assert response.getheader("Cache-Control") == "no-store"
                assert "frame-ancestors 'none'" in response.getheader(
                    "Content-Security-Policy"
                )
                if method == "POST":
                    return json.loads(data)
            return response.status
        finally:
            connection.close()

    assert request(method="GET", gate=None) == 403
    assert request(method="GET") == 200
    assert request(host=HOST) == 403
    assert request(gate=None) == 403
    assert request(origins=()) == 403
    assert request(origins=("null",)) == 403
    assert request(origins=(origin, origin)) == 403
    assert request(origins=(f"http://{site}",)) == 403
    assert request(token="invalid") == 403
    assert request() == {"sign_in": "/"}
    assert request(payload={"action": "sign_in", "authorization": "invalid"}) == {
        "denied": True
    }
    print(
        "Verified pinned TLS, authority, Origin, independent session and sign-in gates.",
        flush=True,
    )


def run(venv, chromium):
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    require_isolated()
    from playwright.sync_api import sync_playwright

    exercise = runpy.run_path(str(PROJECT / "flutter/test_workshop_team_live.py"))[
        "exercise"
    ]
    codes = {name: secrets.token_hex(16) for name in ("Kim", "Jo")}
    trial = secrets.token_hex(32)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        app = root / "worker"
        app.mkdir()
        cert, key, pin = ephemeral_tls(root)
        with worker(app, venv, codes) as (worker_port, session):
            with socket.socket() as candidate:
                candidate.bind((HOST, 0))
                port = candidate.getsockname()[1]
            with proxy(root, port, worker_port, trial, cert, key):
                probe(port, cert, trial, session)
                # route.fetch runs in Playwright's Node driver. Trust this
                # short-lived certificate in that subprocess only.
                with (
                    patch.dict(os.environ, {"NODE_EXTRA_CA_CERTS": str(cert)}),
                    sync_playwright() as driver,
                    driver.chromium.launch(
                        executable_path=chromium,
                        ignore_default_args=["--disable-back-forward-cache"],
                        args=[
                            "--ignore-certificate-errors-spki-list=" + pin,
                            "--no-proxy-server",
                        ],
                    ) as browser,
                ):
                    shell = runpy.run_path(str(PROJECT / "flutter/test_web_shell.py"))
                    shell["readiness"](
                        driver,
                        root / "profile",
                        chromium,
                        pin,
                        f"https://{HOST}:{port}/",
                        trial,
                    )
                    shell["exercise"](
                        browser,
                        f"https://{HOST}:{port}/",
                        worker_port,
                        trial,
                        session,
                        codes["Kim"],
                    )
                    exercise(
                        browser,
                        f"https://{HOST}:{port}/#{session}",
                        app,
                        codes,
                        trial=trial,
                    )
    print(
        "Verified two signed-in Chromium contexts, stale and interrupted corrections, reconnect and revocation."
    )


if __name__ == "__main__":
    import traceback

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--chromium", required=True, type=Path)
    args = parser.parse_args()
    try:
        run(args.venv.resolve(), args.chromium)
    except Exception as error:  # noqa: BLE001 - withhold browser diagnostics
        # Browser error messages and assertion snapshots can include credentials.
        frames = traceback.extract_tb(error.__traceback__)
        trace = " > ".join(
            f"{Path(frame.filename).name}:{frame.lineno}" for frame in frames
        )
        raise SystemExit(
            f"Private rehearsal failed ({type(error).__name__}) at {trace}"
        ) from None

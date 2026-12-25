"""Private test-only Caddy and Unix upstream. Never use system trust or public listeners."""

import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import ssl
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from http.client import HTTPSConnection
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path("/tmp").resolve()
CADDY = shutil.which("caddy")
PROJECT = Path(__file__).resolve().parents[1]


def environment(root):
    return {
        "HOME": str(root),
        "PATH": "/usr/bin:/bin",
        "XDG_CONFIG_HOME": str(root / "config"),
        "XDG_DATA_HOME": str(root / "data"),
        "XDG_CACHE_HOME": str(root / "cache"),
        "TMPDIR": str(root),
        "NO_PROXY": "*",
        "LANG": "C.UTF-8",
    }


@contextmanager
def proc(root, cmd, label, env):
    with (root / (label + ".log")).open("wb") as log:
        child = subprocess.Popen(
            cmd, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log
        )
        try:
            yield child
        except Exception:
            text = (root / (label + ".log")).read_text(errors="replace")
            print(
                label,
                "failed",
                text[-650:] if label != "proxy" else "check proxy process",
            )
            raise
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    raise


@contextmanager
def proxy(root, uds):
    with socket.socket() as lease:
        lease.bind(("127.0.0.1", 0))
        port = lease.getsockname()[1]
    origin = f"https://localhost:{port}"
    key = secrets.token_hex(32)
    cert = root / "localhost.pem"
    private = root / "key.pem"
    env = environment(root)
    subprocess.run(
        [
            "openssl",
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
            "subjectAltName=DNS:localhost",
            "-addext",
            "basicConstraints=critical,CA:FALSE",
            "-addext",
            "extendedKeyUsage=serverAuth",
            "-keyout",
            private,
            "-out",
            cert,
        ],
        check=True,
        env=env,
        stderr=subprocess.DEVNULL,
    )
    config = root / "Caddyfile"
    config.write_text(f"""{{
    admin off
    auto_https off
    skip_install_trust
    persist_config off
    # Upstream errors still include the original request, even after header_up.
    log default {{
        format filter {{
            wrap json
            fields {{
                request>headers delete
            }}
        }}
    }}
    servers {{
        protocols h1
    }}
}}
{origin} {{
    bind 127.0.0.1
    tls {cert} {private}
    @trial header X-Hug-Trial {key}
    handle @trial {{
        reverse_proxy unix/{uds} {{
            header_up -X-Hug-Trial
        }}
    }}
    handle {{
        respond 403
    }}
}}
""")
    adapted = json.loads(
        subprocess.check_output(
            [CADDY, "adapt", "--config", config],
            cwd=root,
            env=env,
            stderr=subprocess.DEVNULL,
        )
    )
    assert adapted["admin"]["disabled"]
    encoder = adapted["logging"]["logs"]["default"]["encoder"]
    assert encoder["fields"]["request>headers"]["filter"] == "delete"
    (server,) = adapted["apps"]["http"]["servers"].values()
    assert server["listen"] == ["127.0.0.1:" + str(port)]
    assert server["automatic_https"]["disable"] and server["protocols"] == ["h1"]
    assert list(adapted["apps"]["tls"]["certificates"]) == ["load_files"]
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_verify_locations(cafile=str(cert))

    def request(path="/", data=None, authorized=True, **headers):
        client = HTTPSConnection("localhost", port, timeout=4, context=ctx)
        try:
            client.sock = ctx.wrap_socket(
                socket.create_connection(("127.0.0.1", port), timeout=4),
                server_hostname="localhost",
            )
            assert client.sock.getpeercert()["subjectAltName"] == (
                ("DNS", "localhost"),
            )
            if authorized:
                headers["X-Hug-Trial"] = key
            if data is not None:
                data = urlencode(data)
                headers["Content-Type"] = "application/x-www-form-urlencoded"
                headers.setdefault("Origin", origin)
            client.request("POST" if data is not None else "GET", path, data, headers)
            with client.getresponse() as response:
                return response.status, response.headers, response.read().decode()
        finally:
            client.close()

    with proc(root, [CADDY, "run", "--config", config], "proxy", env) as caddy:
        for _ in range(100):
            assert caddy.poll() is None
            try:
                assert request(authorized=False)[0] == 403
                break
            except ConnectionRefusedError:
                time.sleep(0.04)
        else:
            raise TimeoutError("Caddy startup")
        print("TLS verified, loopback only, no trial credential -> 403", flush=True)
        yield origin, request
        assert caddy.poll() is None


@contextmanager
def worker(root, origin, uds):
    scripts = Path(sys.executable).parent
    env = environment(root)
    env["HUG_PYTHON"] = sys.executable
    with proc(
        root,
        [scripts / "hug", "start", "app.py", "--origin", origin, "--socket", uds],
        "app",
        env,
    ) as child:
        for _ in range(200):
            assert child.poll() is None, "Hug exited before readiness"
            if uds.is_socket() and "Ready for " in (root / "app.log").read_text():
                break
            time.sleep(0.04)
        else:
            raise TimeoutError("Hug readiness")
        assert stat.S_IMODE(root.stat().st_mode) == 0o700
        assert not uds.stat().st_mode & 0o077
        yield
        assert child.poll() is None
    assert child.returncode == 0, child.returncode
    assert not uds.exists()
    print("SIGTERM exit 0 and socket removed", flush=True)


def load(request, path):
    status, headers, body = request(path)
    assert status == 200, status
    return session(headers, body)


def session(headers, body):
    cookie = headers["Set-Cookie"]
    assert cookie.startswith("__Host-hug_session_")
    fields = set(cookie.split("; ")[1:])
    assert {"Path=/", "HttpOnly", "SameSite=Strict", "Secure"} <= fields
    assert "no-store" in headers["Cache-Control"]
    token = re.search(r'name="_hug_csrf" value="([^"]+)"', body)[1]
    return cookie.split(";")[0], token


def run_site_trial():
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        root = Path(folder)
        uds = root / "web.sock"
        (root / "library.py").write_text("""import hug
from pathlib import Path

@hug.get("/rows")
def rows(*, _actor):
    with Path("reads").open("a") as file:
        print(_actor, file=file)
    return [{"note": "Trial notebook for " + _actor}]
""")
        (root / "app.py").write_text("""from pathlib import Path

import hug
from library import rows

hug.site(navigation=[("Home", "/"), ("Archive", "/archive")],
         accent="#245c90", font="serif-headings", spacing="spacious")

def identify(request):
    if request.authorization != "Trial Ada" or not Path("admitted").exists():
        raise PermissionError
    return "Ada"

def add(note: str, *, _actor):
    with Path("writes").open("a") as file:
        print(_actor, note, file=file)

@hug.page("/")
def home():
    return hug.heading("Notes")

@hug.page("/archive", provide={"_actor": identify})
def archive(*, _actor):
    return hug.column(hug.form(add), hug.table(rows, columns=["note"]))
""")
        reads = root / "reads"
        writes = root / "writes"
        grant = root / "admitted"
        grant.touch()
        with proxy(root, uds) as (origin, request), worker(root, origin, uds):
            # The proxy grants entry to the trial. The app still checks identity.
            status, _, denied = request("/archive")
            assert status == 403 and "Trial notebook" not in denied
            status, _, home = request()
            assert status == 200 and "#245c90" in home and "Trial notebook" not in home
            links = re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', home)
            assert links == [("/", "Home"), ("/archive", "Archive")]
            destination = links[1][0]
            status, _, denied = request(destination, Referer=origin + "/")
            assert status == 403 and "Trial notebook" not in denied
            status, _, missing = request("/rows", Authorization="Trial Ada")
            assert status == 404 and "Trial notebook" not in missing
            assert not reads.exists()
            status, headers, archive = request(destination, Authorization="Trial Ada")
            assert status == 200 and "Trial notebook for Ada" in archive
            assert "#245c90" in archive and "no-store" in headers["Cache-Control"]
            cookie, token = session(headers, archive)
            status, _, denied = request(destination, Cookie=cookie)
            assert status == 403 and "Trial notebook" not in denied
            status, _, denied = request(
                destination, Cookie=cookie, **{"X-Hug-Table": "rows"}
            )
            assert status == 403 and "Trial notebook" not in denied
            assert reads.read_text().splitlines() == ["Ada"]
            member = {"Authorization": "Trial Ada", "Cookie": cookie}
            fragment = {"X-Hug-Table": "rows"}
            form = {"_hug_form": "add", "_hug_csrf": token, "note": "Hello"}
            status, _, body = request(destination, **member, **fragment)
            assert status == 200 and "Trial notebook for Ada" in body

            # Keep the identity, session, token and worker unchanged.
            grant.unlink()
            for data, extra in ((None, {}), (None, fragment), (form, {})):
                status, _, denied = request(destination, data, **member, **extra)
                assert status == 403 and "Trial notebook" not in denied
            assert reads.read_text().splitlines() == ["Ada", "Ada"]
            assert not writes.exists()
            grant.touch()
            assert request(destination, form, **member)[0] == 303
            assert writes.read_text().splitlines() == ["Ada Hello"]
            print(
                "Site HTTPS themed links, imported route 404, revoked page, refresh "
                "and write 403, readmitted write 303",
                flush=True,
            )


def snapshot(source, destination):
    assert not destination.exists()
    with (
        closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db,
        closing(sqlite3.connect(destination)) as copy,
    ):
        db.backup(copy)
        assert copy.execute("PRAGMA integrity_check").fetchall() == [("ok",)]


def check_board(request, *, later=False, fresh=False):
    status, _, html = request("/")
    assert status == 200 and "ada@example.org" not in html
    assert html.count("&lt;b&gt;private trial&lt;/b&gt;") == 1
    assert html.count("After snapshot") == int(later)
    assert html.count("After restore") == int(fresh)


def run_trial(name):
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        root = Path(folder)
        uds = root / "web.sock"
        shutil.copyfile(PROJECT / "examples" / name / (name + ".py"), root / "app.py")
        with proxy(root, uds) as (origin, request):
            with worker(root, origin, uds):
                if name == "timer":
                    path = "/seconds?minutes=2&extra=5"
                    status, headers, body = request(path)
                    assert (status, body) == (200, "125"), (status, body[:150])
                    assert request(path, Origin="https://localhost:1")[0] == 403
                    assert request(path, Origin=origin)[0] == 200
                    assert request(path, Host="localhost:1")[0] == 403
                    cookie, token = load(request, "/timer")
                    form = {"minutes": 2, "extra": 5, "_hug_csrf": token}
                    status, headers, body = request("/timer", form, Cookie=cookie)
                    assert status == 200 and '<pre id="hug-result">125</pre>' in body
                    assert (
                        request(
                            "/timer",
                            form,
                            Cookie=cookie,
                            Origin=origin.replace("https", "http"),
                        )[0]
                        == 403
                    )
                    print(
                        "Timer HTTPS GET JSON 125, POST form 125, secure cookie, wrong host and wrong origin 403",
                        flush=True,
                    )
                else:
                    cookie, token = load(request, "/")
                    data = {
                        "_hug_form": "create_post",
                        "_hug_csrf": token,
                        "email": "ada@example.org",
                        "text": "<b>private trial</b>",
                    }
                    db = root / "board.sqlite3"
                    assert (
                        request("/", data, Cookie=cookie, Origin="https://localhost:1")[
                            0
                        ]
                        == 403
                    )
                    assert (
                        request("/", dict(data, _hug_csrf="bad"), Cookie=cookie)[0]
                        == 403
                    )
                    assert (
                        request("/", dict(data, email="bad"), Cookie=cookie)[0] == 400
                    )
                    assert not db.exists()
                    status, headers, _ = request("/", data, Cookie=cookie)
                    assert (
                        status == 303 and headers.get("Location") == "/" and db.exists()
                    ), status
                    assert "ada@example.org" in request("/", Cookie=cookie)[2]
                    check_board(request)
                    backup = root / "snapshot.sqlite3"
                    snapshot(db, backup)
                    later = dict(data, text="After snapshot")
                    assert request("/", later, Cookie=cookie)[0] == 303
                    print(
                        "Board HTTPS cookie, origin and CSRF 403, invalid submission 400 before storage, 303 save, escaped public row, email retained privately",
                        flush=True,
                    )
            if name == "board":
                with worker(root, origin, uds):
                    assert request("/", data, Cookie=cookie)[0] == 403
                    check_board(request, later=True)
                    print(
                        "Board restart on same socket, persistent row and private email",
                        flush=True,
                    )
                # Restore into an empty directory, leaving the newer data intact.
                restored = root / "restored"
                restored.mkdir(mode=0o700)
                shutil.copyfile(root / "app.py", restored / "app.py")
                snapshot(backup, restored / db.name)
                with worker(restored, origin, uds):
                    check_board(request)
                    cookie, token = load(request, "/")
                    fresh = dict(data, _hug_csrf=token, text="After restore")
                    assert request("/", fresh, Cookie=cookie)[0] == 303
                    check_board(request, fresh=True)
                    print("Board snapshot restored, new write visible", flush=True)


if __name__ == "__main__":
    if not __debug__ or os.name != "posix" or not CADDY:
        sys.exit("Use Python without -O on Unix with caddy on PATH")
    os.umask(0o077)
    for example in ["timer", "board"]:
        run_trial(example)
    run_site_trial()

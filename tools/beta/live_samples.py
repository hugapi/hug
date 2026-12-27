"""Optional Linux rehearsal for a disposable paired beta and QuickPython stand-in."""

import os
import pty
import re
import runpy
import select
import time
from pathlib import Path
from urllib.parse import urlsplit

FLUTTER = Path(__file__).resolve().parents[2] / "flutter"
PROMPT = rb"\(hug beta\) [\w-]+ \$ "


def _read(fd, pattern):
    deadline = time.monotonic() + 15
    data = b""
    while not re.search(pattern, data):
        if time.monotonic() >= deadline or len(data) > 65536:
            # The terminal contains credentials. Never print its transcript.
            raise RuntimeError("Timed out waiting for the scratch beta terminal.")
        if select.select([fd], [], [], 0.5)[0]:
            chunk = os.read(fd, 8192)
            if not chunk:
                raise RuntimeError("The scratch terminal closed early.")
            data += chunk
    return data


def _command(fd, command, expected):
    os.write(fd, command + b"\n")
    if expected not in _read(fd, PROMPT):
        raise RuntimeError("Unexpected beta shell response to " + command.decode())


def _sample(fd, home, kind, expected):
    projects = home / "projects"
    before = set(projects.iterdir())
    _command(fd, b"hug-try " + kind.encode(), expected)
    (sample,) = set(projects.iterdir()) - before
    if sample.is_symlink() or not sample.name.startswith(kind + "-"):
        raise RuntimeError("Expected a fresh sample directory.")
    return sample


def _team(fd, home, chromium):
    from playwright.sync_api import sync_playwright

    exercise = runpy.run_path(str(FLUTTER / "test_workshop_team_live.py"))["exercise"]
    team = _sample(fd, home, "team", b"Cabinet")
    peers = bool(
        re.search(r"\bnotify_peers\s*=", (team / "app.py").read_text(encoding="utf-8"))
    )
    _command(fd, b"hug check --strict app.py && echo checked", b"\r\nchecked\r\n")
    _command(fd, b"hug-team >blocked", b"private terminal")
    if (team / "blocked").read_bytes():
        raise RuntimeError("A redirected run wrote output.")
    os.write(fd, b"hug-team\n")
    link = rb"http://127\.0\.0\.1:\d+/#\S+"
    output = _read(fd, link + rb"\r?\n")
    url = re.search(link, output)[0].decode()
    codes = dict(
        re.findall(r"^(Kim|Jo) +([0-9a-f]{64})\r?$", output.decode(), re.MULTILINE)
    )
    if set(codes) != {"Kim", "Jo"} or codes["Kim"] == codes["Jo"]:
        raise RuntimeError("Expected two distinct temporary codes.")
    try:
        with (
            sync_playwright() as driver,
            driver.chromium.launch(executable_path=chromium) as browser,
        ):
            exercise(browser, url, team, codes, peers=peers)
    except Exception:  # noqa: BLE001 - suppress browser failure snapshots
        # Playwright failures can include form snapshots or the launch URL.
        raise RuntimeError(
            "The signed-in Chromium exercise failed. Details withheld."
        ) from None
    finally:
        os.write(fd, b"\x03")
        _read(fd, PROMPT)
    _command(
        fd,
        b"[[ ! -v WORKSHOP_KIM && ! -v WORKSHOP_JO ]] && echo clean",
        b"\r\nclean\r\n",
    )
    secrets = [*codes.values(), urlsplit(url).fragment]
    for path in team.iterdir():
        if path.is_file():
            contents = path.read_bytes()
            if any(value.encode() in contents for value in secrets):
                raise RuntimeError("A sample file retained a temporary credential.")


def check(home, env, slot, chromium):
    # A controlling terminal is required for Bash job control and Ctrl+C.
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(home.parent)
        start = home / "start-quickpython"
        os.execve(start, [str(start)], dict(env, TERM="dumb"))
    try:
        if b"editor-sentinel" not in _read(fd, PROMPT):
            raise RuntimeError("Expected the scratch editor shell.")
        _command(fd, b"hug-team", b"trusted hug-try")
        folder = _sample(fd, home, "schedule", b"2026-11-01T01:30")
        runpy.run_path(str(FLUTTER / "test_schedule_live.py"))["browser_check"](
            folder, slot / "bin/hug", chromium
        )
        _team(fd, home, chromium)
        _command(fd, b"qp --version", b"editor-sentinel")
        os.write(fd, b"exit\n")
    finally:
        os.close(fd)
        os.waitpid(pid, 0)
    print(
        "Checked both schedule instants and two signed-in hug-team profiles in Chromium."
    )

"""Require equivalent protected HTML board behavior before timing (POSIX)."""

import argparse
import asyncio
import json
import os
import runpy
import secrets
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import tempfile
from contextlib import closing
from importlib import metadata
from pathlib import Path
from time import perf_counter_ns, process_time_ns

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

HERE = Path(__file__).resolve().parent
BOARD = runpy.run_path(str(HERE / "board.py"))
ORACLE = runpy.run_path(str(HERE / "html_oracle.py"))
BINARY = Path(sysconfig.get_path("scripts")) / "hug"
FRAGMENT = {"X-Hug-Table": "recent_posts"}
ASSETS = ("form.css", "components.css", "error-focus.js", "components.js")
NOTE = "<b>Parcel & dispatch</b>"
EMAIL = "writer@example.org"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def stage(root, name):
    """Create a fresh synthetic project, with no real accounts or credentials."""
    root.mkdir()
    for asset in ASSETS:
        shutil.copyfile(HERE.parent / "crates/hug-render/src" / asset, root / asset)
    shutil.copyfile(HERE / "html_project.py", root / "html_project.py")
    shutil.copyfile(BOARD["BOARD"], root / "board.py")
    if name == "hug":
        # Reuse the actual example's page body, including RESET and refresh.
        _, match, body = (
            BOARD["BOARD"]
            .read_text(encoding="utf-8")
            .partition('@hug.page("/")\ndef home():')
        )
        require(match, "The example's page definition changed")
        (root / "app.py").write_text(
            "import hug\nfrom board import create_post, recent_posts\n"
            "from html_project import identify\n\n"
            '@hug.page("/", provide={"_actor": identify})\ndef home(*, _actor):' + body,
            encoding="utf-8",
        )
    else:
        shutil.copyfile(HERE / "html_control.py", root / "app.py")
        shutil.copyfile(HERE / "html_control.html", root / "html_control.html")
    subprocess.run(
        [sys.executable, "-IB", "-c", BOARD["SEED"]],
        cwd=root,
        check=True,
        input=json.dumps(BOARD["records"]()).encode(),
        timeout=60,
    )
    tokens = ["Bearer " + secrets.token_urlsafe(32) for _ in range(3)]
    return tokens


def members(root, tokens, *, revoke_first=False):
    membership = dict(zip(tokens, ("ada", "bea"), strict=True))
    if revoke_first:
        del membership[tokens[0]]
    (root / "members.json").write_text(
        json.dumps(membership),
        encoding="utf-8",
    )


def messages(root):
    db = sqlite3.connect(root / "board.sqlite3")
    try:
        return [
            json.loads(row[0])["text"]
            for row in db.execute(
                "SELECT payload FROM hug_records WHERE collection = 'posts' ORDER BY id"
            )
        ]
    finally:
        db.close()


async def walk(client, origin, auth):
    paths = []
    path = "/"
    cookie = None
    for _, expected in BOARD["pages"](BOARD["records"]()):
        require(
            path and path.startswith("/") and not path.startswith("//"),
            "Missing local page",
        )
        paths.append((path, expected))
        for partial in [False, True]:
            headers = {"Authorization": auth}
            if cookie:
                headers["Cookie"] = cookie
            if partial:
                headers.update(FRAGMENT)
            async with client.get(
                origin[:-1] + paths[-1][0], headers=headers, allow_redirects=False
            ) as response:
                body = await response.read()
                outcome = ORACLE["verify"](
                    response.status,
                    response.content_type,
                    body,
                    expected,
                    fragment=partial,
                    path=paths[-1][0],
                )
                require(
                    outcome == "ok",
                    f"Page {len(paths)} fragment={partial} failed {outcome}",
                )
                if not partial:
                    current = response.headers.get("Set-Cookie", "").partition(";")[0]
                    require(
                        current and (not cookie or current == cookie),
                        "Unstable read session",
                    )
                    cookie = current
                    path = ORACLE["older"](body)
    require(path is None, "Unexpected continuation")
    return paths


async def preflight(name, root, args):
    tokens = stage(root, name)
    first, second, outsider = tokens
    members(root, tokens[:2])
    initial = messages(root)
    async with BOARD["server"](name, root, args, BINARY, html=True) as (
        client,
        origin,
        _,
    ):
        paths = await walk(client, origin, first)

        async def request(auth, *, cookie="", data=None, extra=None):
            headers = dict(extra or {})
            if auth:
                headers["Authorization"] = auth
            if cookie:
                headers["Cookie"] = cookie
            if data is not None:
                headers.setdefault("Origin", origin[:-1])
            async with client.request(
                "POST" if data is not None else "GET",
                origin,
                headers=headers,
                data=data,
                allow_redirects=False,
            ) as response:
                saved = response.headers.get("Set-Cookie", "").split(";")[0]
                if response.status == 303:
                    require(
                        response.headers.get("Location") == "/", "Unexpected redirect"
                    )
                return response.status, saved, await response.read()

        async def session():
            status, cookie, body = await request(first)
            fields = ORACLE["form_fields"](body)
            require(
                status == 200
                and cookie
                and fields.get("_hug_csrf")
                and fields.get("_hug_form") == "create_post",
                "No session",
            )
            return cookie, fields | {"email": EMAIL, "text": NOTE}

        cookie, form = await session()
        other, other_form = await session()
        require(
            cookie != other and form["_hug_csrf"] != other_form["_hug_csrf"],
            "Sessions collided",
        )
        members(root, tokens[:2], revoke_first=True)
        for auth in (None, first, outsider):
            for extra in ({}, FRAGMENT):
                status, _, body = await request(auth, cookie=cookie, extra=extra)
                require(
                    status == 403 and b"Dispatch " not in body and b"<td" not in body,
                    "Private rows on denial",
                )
        require(
            (await request(first, cookie=cookie, data=form))[0] == 403,
            "Inactive member could write",
        )
        members(root, tokens[:2])
        for auth, jar, headers in [
            (first, other, {}),
            (first, cookie, {"Origin": "https://example.invalid"}),
            (second, cookie, {}),
        ]:
            status, _, _ = await request(auth, cookie=jar, data=form, extra=headers)
            require(status in (403, 409), "Accepted stale session or foreign origin")
        status, _, body = await request(
            first, cookie=cookie, data=form | {"email": "bad", "text": "  "}
        )
        require(
            status == 400 and body.count(b'aria-invalid="true"') == 2,
            "Missing field feedback",
        )
        require(messages(root) == initial, "Unexpected write")
        status, _, _ = await request(first, cookie=cookie, data=form)
        require(status == 303, "No success redirect")
        for actor, jar, retained in [
            (first, cookie, True),
            (first, cookie, False),
            (second, other, False),
        ]:
            status, _, body = await request(actor, cookie=jar)
            require(
                status == 200 and (EMAIL.encode() in body) == retained,
                "Unexpected retained email",
            )
            require(
                body.count(b"&lt;b&gt;Parcel &amp; dispatch&lt;/b&gt;") == 1
                and NOTE.encode() not in body,
                "Wrong literal result",
            )
            if retained:
                require(
                    b"autofocus" in body and b"Saved." in body,
                    "Missing success feedback",
                )
    require(messages(root) == initial + [NOTE], "Wrong commit count")
    async with BOARD["server"](name, root, args, BINARY, html=True) as (
        client,
        origin,
        _,
    ):
        async with client.get(
            origin, headers={"Authorization": second}, allow_redirects=False
        ) as response:
            body = await response.read()
            require(
                response.status == 200
                and b"Parcel &amp; dispatch" in body
                and EMAIL.encode() not in body,
                "Restart failed",
            )
        if args.browser:
            await runpy.run_path(str(HERE / "html_browser.py"))["check"](origin, second)
    return {
        "pages": len(paths),
        "fragments": len(paths),
        "restart": True,
        "keyboard": args.browser,
    }


async def read_phase(session, origin, process, args, paths, jars, seconds, rate):
    http = runpy.run_path(str(HERE / "http.py"))
    slots = {}
    samples = [None] * (seconds * rate)

    async def request(client, url, index, due):
        task = asyncio.current_task()
        if task not in slots:
            slots[task] = jars[len(slots)]
        headers, token = slots[task]
        path, expected = paths[index % len(paths)]
        async with client.get(
            url[:-1] + path, headers=headers, allow_redirects=False
        ) as response:
            body = await response.read()
            samples[index] = perf_counter_ns() - due, len(body)
            if (
                token
                and args.measure == "full"
                and (
                    response.headers.get("Set-Cookie", "").partition(";")[0]
                    != headers["Cookie"]
                    or body.count(token) != 1
                )
            ):
                return "wrong_session"
            return ORACLE["verify"](
                response.status,
                response.content_type,
                body,
                expected,
                fragment=args.measure == "fragment",
                path=path,
            )

    start = process_time_ns()
    report = await http["load"](
        session,
        origin,
        process,
        args.connections,
        len(samples),
        rate,
        timed_request=request,
    )
    report["client_cpu_ns"] = process_time_ns() - start
    report["body_samples"] = samples
    good = [
        body
        for body, sample in zip(samples, report["samples"], strict=True)
        if sample and sample[2] == "ok"
    ]
    report["body_total"] = http["percentiles"](body[0] for body in good)
    if getattr(args, "matched_replay", False) and rate == args.rate:
        report["dispatch_to_body"] = http["percentiles"](
            body[0] - sample[0]
            for body, sample in zip(samples, report["samples"], strict=True)
            if sample and sample[2] == "ok"
        )
    report["successful_body_bytes"] = sum(body[1] for body in good)
    report["all_verified"] = len(good) == len(samples)
    return report


def read_order(name, pair):
    # Reverse both orders over four pairs, independently of which stack starts.
    first = (pair % 4 in (1, 2)) == (name == "hug")
    return ["matched", "live"] if first else ["live", "matched"]


def matched_ok(live, matched):
    return (
        live["all_verified"]
        and matched["all_verified"]
        and [s[1] for s in live["body_samples"]]
        == [s[1] for s in matched["body_samples"]]
    )


def replay_client(connections):
    import aiohttp

    return aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(limit=connections),
        headers={"Accept-Encoding": "identity"},
        timeout=aiohttp.ClientTimeout(total=3),
    )


async def trial(name, root, args, pair=0):
    writes = runpy.run_path(str(HERE / "html_writes.py"))
    replay = runpy.run_path(str(HERE / "html_replay.py"))
    tokens = stage(root, name)[:2]
    members(root, tokens)
    digest = runpy.run_path(str(HERE / "profile.py"))["digest"]
    db = root / "board.sqlite3"
    report = {"initial_database": digest(db), "app": digest(root / "app.py")}
    async with BOARD["server"](name, root, args, BINARY, html=True) as (
        client,
        origin,
        process,
    ):
        if args.measure == "write":
            report["warmup"] = await writes["writes"](
                client, origin, process, args, tokens, root, "warmup"
            )
            if report["warmup"]["audit"]["clean"]:
                # This is the synthetic scratch database only. Complete every
                # request and verify all commits before restoring the seed.
                with closing(sqlite3.connect(db)) as conn, conn:
                    conn.execute(
                        "DELETE FROM hug_records WHERE id > ?", (BOARD["ROWS"],)
                    )
                require(not writes["snapshot"](root), "Seed restoration failed")
                report["fixed"] = await writes["writes"](
                    client, origin, process, args, tokens, root, "seconds"
                )
        else:
            paths = await walk(client, origin, tokens[0])
            fixtures = await replay["capture"](client, origin, tokens[0], paths)
            jars = []
            for slot in range(args.connections):
                headers, fields = await writes["login"](
                    client, origin, tokens[slot % 2]
                )
                if args.measure == "fragment":
                    headers.update(FRAGMENT)
                jars.append((headers, fields["_hug_csrf"].encode()))
            require(
                len({h["Cookie"] for h, _ in jars}) == len(jars),
                "Read sessions collided",
            )

            async def measure(session, url, parent, slots, destination):
                for phase, seconds in [
                    ("warmup", args.warmup),
                    ("fixed", args.seconds),
                ]:
                    destination[phase] = await read_phase(
                        session, url, parent, args, paths, slots, seconds, args.rate
                    )

            if getattr(args, "matched_replay", False):
                require(
                    len({token for _, token in jars}) == len(jars),
                    "Read tokens collided",
                )
                widths = [
                    (len(h["Cookie"]), len(token), len(h["Authorization"]))
                    for h, token in jars
                ]
                report["read_order"] = read_order(name, pair)
                report["matched"] = {}
                for arm in report["read_order"]:
                    if arm == "live":
                        await measure(client, origin, process, jars, report)
                        continue
                    async with (
                        replay["replay"](fixtures, args.server_cpus, widths=widths) as (
                            url,
                            parent,
                        ),
                        replay_client(args.connections) as mock,
                    ):
                        await measure(
                            mock,
                            url,
                            parent,
                            replay["sessions"](widths),
                            report["matched"],
                        )
            else:
                await measure(client, origin, process, jars, report)
        if args.measure != "write":
            await walk(client, origin, tokens[0])
        elif "fixed" in report:
            await writes["login"](client, origin, tokens[1])
    if args.measure == "write":
        writes["finalize"](report.get("fixed", report["warmup"]), root)
    else:
        require(digest(db) == report["initial_database"], "Read changed database")
        # Give the verifier twice the target rate on the same response bodies.
        dummy = [
            (
                {
                    "Authorization": "Bearer sample",
                    "Cookie": "sample=" + "0" * 64,
                    **(FRAGMENT if args.measure == "fragment" else {}),
                },
                None,
            )
            for _ in jars
        ]
        async with (
            replay["replay"](fixtures, args.server_cpus) as (origin, process),
            replay_client(args.connections) as client,
        ):
            report["replay"] = await read_phase(
                client, origin, process, args, paths, dummy, args.seconds, args.rate * 2
            )
    report["valid"] = (
        all(
            report.get(phase, {}).get("audit", {}).get("clean", False)
            for phase in ("warmup", "fixed")
        )
        if args.measure == "write"
        else all(
            report[phase]["all_verified"] for phase in ("warmup", "fixed", "replay")
        )
    )
    if "matched" in report:
        report["matched"]["valid"] = all(
            matched_ok(report[phase], report["matched"][phase])
            for phase in ("warmup", "fixed")
        )
        report["valid"] &= report["matched"]["valid"]
    return report


def provenance():
    profile = runpy.run_path(str(HERE / "profile.py"))
    files = [
        HERE / f
        for f in (
            "board.py",
            "board_html.py",
            "http.py",
            "profile.py",
            "compare.py",
            "html-requirements.txt",
            "html_control.html",
        )
    ]
    files.extend(sorted(HERE.glob("html_*.py")))
    files.extend(HERE.parent / "crates/hug-render/src" / f for f in ASSETS)
    files.append(BOARD["BOARD"])
    pins = (HERE / "html-requirements.txt").read_text(encoding="utf-8").splitlines()
    versions = {}
    for line in pins:
        if "==" in line and not line.startswith("#"):
            name, version = line.split("==")
            versions[name] = metadata.version(name)
            require(versions[name] == version, f"Wrong version of {name}")
    return {
        "environment": profile["environment"](),
        "versions": versions,
        "runtime": profile["fingerprints"](),
        "files": {
            p.relative_to(HERE.parent).as_posix(): profile["digest"](p) for p in files
        },
        "commands": BOARD["COMMANDS"],
        "sqlite": sqlite3.sqlite_version,
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", choices=["hug", "uvicorn"])
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--measure", choices=["full", "fragment", "write"])
    parser.add_argument(
        "--matched-replay",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Pair full-page reads with same-rate session-checked replay.",
    )
    parser.add_argument("--server-cpus", type=int, nargs="+")
    for key, default in {
        "connections": 8,
        "rate": 50,
        "warmup": 10,
        "seconds": 60,
        "repeat": 5,
    }.items():
        parser.add_argument("--" + key, type=int, default=default)
    args = parser.parse_args()
    if getattr(args, "matched_replay", False) and args.measure != "full":
        parser.error("--matched-replay requires --measure full.")
    if args.measure and (args.candidate or not args.browser):
        parser.error("For measurements, use both applications and --browser.")
    if (
        any(value < 1 for value in vars(args).values() if type(value) is int)
        or args.connections > 255
    ):
        parser.error("Use positive parameters and at most 255 connections.")
    if args.server_cpus and (
        not hasattr(os, "sched_getaffinity")
        or min(args.server_cpus) < 0
        or set(args.server_cpus) & os.sched_getaffinity(0)
    ):
        parser.error("Use Linux server CPUs outside client affinity.")
    for key in list(os.environ):
        if key.startswith(("UVICORN_", "HUG_")) or key in ("PYTHONHOME", "PYTHONPATH"):
            del os.environ[key]
    os.environ["HUG_PYTHON"] = sys.executable
    report = {"preflight": {}, "options": vars(args), "runs": []}
    if args.measure:
        report["provenance"] = provenance()
    with tempfile.TemporaryDirectory() as folder:
        for name in [args.candidate] if args.candidate else BOARD["APPS"]:
            result = await preflight(name, Path(folder) / name, args)
            report["preflight"][name] = result
        if args.measure:
            for i in range(args.repeat):
                pair = {}
                for name in reversed(BOARD["APPS"]) if i % 2 else BOARD["APPS"]:
                    pair[name] = await trial(
                        name, Path(folder) / f"{i}-{name}", args, i
                    )
                require(
                    pair["hug"]["initial_database"]
                    == pair["uvicorn"]["initial_database"],
                    "Different seeds",
                )
                report["runs"].append(pair)
            require(provenance() == report["provenance"], "Inputs changed during run")
    report["valid"] = all(
        candidate["valid"] for pair in report["runs"] for candidate in pair.values()
    )
    print(json.dumps(report))
    if not report["valid"]:
        raise SystemExit(
            "Incomplete samples. Inspect the report before repeating the trial."
        )


if __name__ == "__main__":
    asyncio.run(main())

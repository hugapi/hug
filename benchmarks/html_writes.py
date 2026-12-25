"""One local POST and its confirmation per ticket. Never replay a write."""

import asyncio
import json
import re
import runpy
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter_ns

HERE = Path(__file__).parent
BOARD = runpy.run_path(str(HERE / "board.py"))
ORACLE = runpy.run_path(str(HERE / "html_oracle.py"))
SEED = BOARD["records"]()


def draft(index, phase):
    marker = "w" if phase == "warmup" else "s"
    return (
        f"writer-{marker}{index}@example.invalid",
        f"Parcel <{marker}{index}> & depot · 📦",
    )


def check_feedback(body, fields, email, text):
    # Rows may move before the GET. Check the writer's unique confirmation,
    # then reconcile the *entire* collection outside the timed request.
    return ORACLE["verify_feedback"](body, fields, email, BOARD["SIZE"], SEED, text)


def snapshot(root):
    with closing(
        sqlite3.connect(
            (root / "board.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
        )
    ) as db:
        rows = [
            (key, json.loads(data))
            for key, data in db.execute(
                "SELECT id,payload FROM hug_records WHERE collection='posts' ORDER BY id"
            )
        ]
    seed = [
        (i, dict(row, _email=f"author-{i}@example.invalid"))
        for i, row in enumerate(BOARD["records"](), 1)
    ]
    if rows[: len(seed)] != seed:
        raise RuntimeError("Initial board rows missing or modified")
    committed = Counter()
    for _, row in rows[len(seed) :]:
        if (
            set(row) != {"created", "text", "_email"}
            or not all(isinstance(v, str) for v in row.values())
            or datetime.fromisoformat(row["created"]).utcoffset() != timedelta()
        ):
            raise RuntimeError("Invalid committed board record")
        committed[row["_email"], row["text"]] += 1
    return committed


def finalize(report, root):
    """Run again after worker shutdown to account for delayed commits."""
    actual = snapshot(root)
    confirmed = set()
    uncertain = set()
    unsent = 0
    for i, sample in enumerate(report["samples"]):
        if sample is None or sample[2] == "slot_retired":
            unsent += 1
        elif sample[2] == "ok":
            confirmed.add(draft(i, report["phase"]))
        else:
            uncertain.add(draft(i, report["phase"]))
    report["audit"] = {
        "clean": not unsent and not uncertain and actual == Counter(confirmed),
        "unsent": unsent,
        "confirmed": len(confirmed),
        "uncertain": len(uncertain),
        "committed": actual.total(),
        "confirmed_missing": len(confirmed - actual.keys()),
        "uncertain_committed": len(uncertain & actual.keys()),
        "duplicates": actual.total() - len(actual),
        "unexpected": len(actual.keys() - confirmed - uncertain),
    }


async def login(session, origin, token):
    headers = {"Authorization": token}
    async with session.get(origin, headers=headers, allow_redirects=False) as response:
        fields = ORACLE["form_fields"](await response.read())
        cookie = response.headers.get("Set-Cookie", "").partition(";")[0]
        if (
            response.status != 200
            or not cookie
            or fields.get("_hug_form") != "create_post"
            or not fields.get("_hug_csrf")
        ):
            raise RuntimeError("No authenticated composer")
    return dict(headers, Cookie=cookie), fields


async def writes(session, origin, parent, args, tokens, root, phase):
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/", origin):
        raise ValueError("Expected a loopback URL")
    if phase not in ("warmup", "seconds") or snapshot(root):
        raise ValueError("Expected a fresh write phase")
    http = runpy.run_path(str(HERE / "http.py"))
    # board.server's default IP cookie policy ignores Set-Cookie. Send each
    # jar explicitly, never sharing a session across scheduler workers.
    available = [
        await login(session, origin, tokens[i % 2]) for i in range(args.connections)
    ]
    if len({h["Cookie"] for h, _ in available}) != len(available) or len(
        {f["_hug_csrf"] for _, f in available}
    ) != len(available):
        raise RuntimeError("Write sessions collided")
    slots = {}
    count = getattr(args, phase) * args.rate
    bodies = [None] * count

    async def request(client, url, index, due):
        worker = asyncio.current_task()
        if worker not in slots:
            slots[worker] = available.pop()
        if slots[worker] is None:
            return "slot_retired"
        headers, fields = slots[worker]
        # Re-enable this writer only after a complete verified round trip.
        slots[worker] = None
        email, text = draft(index, phase)
        async with client.post(
            url,
            headers=dict(headers, Origin=url[:-1]),
            data=dict(fields, email=email, text=text),
            allow_redirects=False,
        ) as response:
            size = len(await response.read())
            if response.status != 303:
                return f"post_{response.status}"
            if response.headers.getall("Location", []) != ["/"]:
                return "wrong_redirect"
        async with client.get(url, headers=headers, allow_redirects=False) as response:
            body = await response.read()
            bodies[index] = perf_counter_ns() - due, size + len(body)
            if response.status != 200:
                return f"get_{response.status}"
            if response.content_type != "text/html":
                return "wrong_content_type"
            status = check_feedback(body, fields, email, text)
        if status == "ok":
            slots[worker] = headers, fields
        return status

    report = await http["load"](
        session,
        origin,
        parent,
        args.connections,
        count,
        args.rate,
        timed_request=request,
    )
    good = [
        body
        for body, sample in zip(bodies, report["samples"], strict=True)
        if sample and sample[2] == "ok"
    ]
    report["phase"] = phase
    report["body_samples"] = bodies
    report["body_total"] = http["percentiles"](body[0] for body in good)
    report["successful_body_bytes"] = sum(body[1] for body in good)
    finalize(report, root)
    return report

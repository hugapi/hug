"""Reconcile the complete schedule. Keep no-pass cells and show shared timing."""

import json
import sys
from collections import Counter
from html import escape
from pathlib import Path

from trial import ARMS, schedule

LABELS = {"python": "FastAPI + argparse", "plain": "Plain Hug", "guided": "Guided Hug"}
GROUPS = [
    ("Nursery pilot", lambda t, e: t == "pots"),
    ("Build", lambda t, e: e == 0),
    ("Maintenance", lambda t, e: e > 0),
    ("Edit 2", lambda t, e: e == 2),
    ("Handoff · edit 3", lambda t, e: e == 3),
    ("Edit 5", lambda t, e: e == 5),
    ("Repair · edit 10", lambda t, e: e == 10),
]


def load(path):
    rows = [json.loads(s) for s in path.read_text().splitlines()]
    expected = {
        f"{t}-{a}-{rep}-{m}-{i}"
        for pilot in [True, False]
        for t, a, rep, m in schedule(pilot)
        for i in range(1 if pilot else 11)
    }
    assert len(rows) == len(expected) and {r["key"] for r in rows} == expected
    for r in rows:
        task, arm, _, builder, edit = r["key"].split("-")
        r.update(task=task, arm=arm, edit=int(edit), builder=int(builder))
        assert r["model"] == int(builder) ^ (int(edit) >= 3)
        assert r["result"] in {
            "pass",
            "cli error",
            "cli timeout",
            "http timeout",
            "cli value",
            "http error",
            "http value",
        }
        assert (
            0 < r["output"] <= 256
            and 0 <= r["guide"] <= r["help"] <= 72
            and r["input"] >= r["help"]
        )
        assert r["cached"] == r["tools"] == r["retries"] == 0
    return rows


def cell(rows):
    n = len(rows)
    passed = sum(r["result"] == "pass" for r in rows)

    def total(k):
        return sum(r[k] for r in rows)

    tokens = total("input") + total("output")
    return [
        f"{passed}/{n}",
        f"{100 * passed / n:.1f}%",
        f"{total('input'):,}",
        f"{total('output'):,}",
        f"{total('guide'):,}",
        f"{tokens / passed:,.1f}" if passed else "—",
        str(total("files")),
        str(total("lines")),
        f"{total('seconds'):.1f}",
        f"{total('judge_seconds'):.1f}",
    ]


def report(rows):
    lines = [
        "# Cost of a working change",
        "",
        "Each row includes failures. Guide is part of input. Exposure is the sum of batch latencies experienced by these requests in seconds. It counts concurrent time repeatedly. Verification is summed sandbox time. Files counts changed snapshots of app.py. Lines counts additions plus removals. A dash means no finite cost. See [protocol](README.md) and [records](runs.jsonl).",
        "",
    ]
    prior = {r["key"]: r for r in rows}
    edits = [r for r in rows if r["edit"]]
    healthy = sum(
        prior[r["key"].rsplit("-", 1)[0] + "-" + str(r["edit"] - 1)]["result"] == "pass"
        for r in edits
    )
    unchanged = sum(not r["files"] for r in edits)
    lines.extend(
        [
            f"Only {healthy}/{len(edits)} edits started from a passing snapshot. {unchanged}/{len(edits)} returned unchanged source. This is primarily a failed recovery exercise. The floor effect prevents distinguishing maintenance costs.",
            "",
        ]
    )
    html = []
    for group, test in GROUPS + [
        ("Museum edits", lambda t, e: t == "museum" and e > 0),
        ("Storage edits", lambda t, e: t == "storage" and e > 0),
    ]:
        lines.extend(
            [
                "## " + group,
                "",
                "|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        html.append(f'<tr><th colspan="5">{group}</th></tr>')
        for arm in ARMS:
            part = [
                r
                for r in rows
                if r["arm"] == arm
                and (group == "Nursery pilot" or r["task"] != "pots")
                and test(r["task"], r["edit"])
            ]
            c = cell(part)
            lines.append("|" + "|".join([LABELS[arm], *c]) + "|")
            html.append(
                f'<tr><th scope="row">{LABELS[arm]}</th><td>{c[0]}</td><td>{c[2]}</td><td>{c[3]}</td><td>{c[5]}</td></tr>'
            )
        lines.append("")
    for model in [0, 1]:
        lines.extend(
            [
                f"## Editor {['0.5B', '1.5B'][model]} after creation",
                "",
                "|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for arm in ARMS:
            selection = [
                r
                for r in rows
                if r["arm"] == arm and r["model"] == model and r["edit"] > 0
            ]
            lines.append("|" + "|".join([LABELS[arm], *cell(selection)]) + "|")
        lines.append("")
    lines += ["## First failing gate across the broader trial", ""]
    for arm in ARMS:
        part = [r for r in rows if r["task"] != "pots" and r["arm"] == arm]
        counts = Counter(r["result"] for r in part)
        lines.append(
            f"- {LABELS[arm]} had "
            + ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))
            + f". {sum(r['output'] == 256 for r in part)} of {len(part)} used the entire output allowance."
        )
    lines.extend(
        [
            "",
            "## Sensitivity to a single trajectory",
            "",
            "Maintenance has four dependent sequences of ten edits in each arm. Dropping each sequence in turn gives these descriptive ranges. They are not confidence intervals.",
            "",
        ]
    )
    for arm in ARMS:
        seqs = [
            sum(
                r["result"] == "pass"
                for r in rows
                if r["task"] == task
                and r["arm"] == arm
                and r["builder"] == builder
                and r["edit"] > 0
            )
            for task in ("museum", "storage")
            for builder in (0, 1)
        ]
        lines.append(
            f"- {LABELS[arm]} passed {seqs} of ten in museum then storage, smaller builder first. Leave-one-out success spans {(sum(seqs) - max(seqs)) / 30:.1%} to {(sum(seqs) - min(seqs)) / 30:.1%}."
        )
    return "\n".join(lines) + "\n", "\n".join(html) + "\n"


def export(source, templates):
    blocks = []
    for key, title, file in [
        ("results", "Results · Markdown", "RESULTS.md"),
        ("method", "Method · Markdown", "README.md"),
        ("runs", "Sanitized runs · JSON Lines", "runs.jsonl"),
    ]:
        data = escape((source / file).read_text(), quote=False).replace("{", "&#123;")
        blocks.append(
            f'<h2 id="{key}">{title}</h2>\n<pre tabindex="0"><code>{data}</code></pre>'
        )
    (templates / "tables.html").write_text("\n".join(blocks) + "\n")


if __name__ == "__main__":
    path = Path(sys.argv[1])
    md, html = report(load(path))
    site = Path(__file__).resolve().parents[2] / "website"
    path.with_name("RESULTS.md").write_text(md)
    if path.resolve() == Path(__file__).with_name("runs.jsonl").resolve():
        (site / "templates/counts.html").write_text(html)
        export(path.parent, site / "templates")

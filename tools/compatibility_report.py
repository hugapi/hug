"""Build an offline product compatibility report from explicit trial receipts."""

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from html import escape
from pathlib import Path

SUITE = Path(__file__).resolve().parents[1] / "benchmarks" / "ecosystem"
KINDS = {
    "matrix": "Frozen calls",
    "holdout": "Independent holdout",
    "generated": "Wrapper execution",
    "composition": "Local projections",
    "stdlib": "Standard library",
    "distinct": "Static operation estimate",
    "rendered": "Rendered journeys",
    "visual": "Rendered objects",
    "session": "Local object sessions",
    "pty": "Terminal journeys",
    "seven": "Regression probes",
}
ADAPTERS = ("python", "cli", "tui", "native", "browser", "http", "mcp")
HOSTS = ("native_session", "web_session", "http", "mcp_call")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_cases(kind, data):
    """Keep the denominator independent of successes and the receipt's summary."""
    holdout = kind == "holdout"
    manifest = (SUITE / ("holdout.json" if holdout else "targets.json")).read_bytes()
    cases = json.loads(manifest)
    expected = json.loads((SUITE / "expected.json").read_bytes())
    if holdout:
        cases = cases["cases"]
        if data["lock_sha256"] != digest((SUITE / "requirements.txt").read_bytes()):
            raise ValueError("holdout dependency lock differs")
    if kind != "composition" and data["manifest_sha256"] != digest(manifest):
        raise ValueError("manifest differs from the checked-in benchmark")
    rows = data if kind == "composition" else data["rows"]
    targets = {(pkg, name) for pkg, group in cases.items() for name in group}
    if (
        len(rows) != len(targets)
        or {(r["package"], r["target"]) for r in rows} != targets
    ):
        raise ValueError("missing, repeated or unexpected benchmark targets")
    for row in rows:
        name = row["target"]
        values = cases[row["package"]][name]
        inputs, oracle = values if holdout else (values, expected[name])
        if kind != "matrix" and json.dumps(
            row["expected"], sort_keys=True
        ) != json.dumps(oracle, sort_keys=True):
            raise ValueError(f"changed expectation for {name}")
        if kind in ("holdout", "generated") and json.dumps(
            row["inputs"], sort_keys=True
        ) != json.dumps(inputs, sort_keys=True):
            raise ValueError(f"changed inputs for {name}")


@dataclass
class Receipt:
    revision: str
    path: Path
    sha: str
    data: dict | list

    @property
    def rows(self):
        return self.data if isinstance(self.data, list) else self.data["rows"]


def read(kind, revision, path):
    if kind == "artifact":
        with path.open("rb") as stream:
            return Receipt(
                revision, path, hashlib.file_digest(stream, "sha256").hexdigest(), {}
            )
    raw = path.read_bytes()
    data = json.loads(raw)
    if kind in ("matrix", "generated", "holdout", "composition"):
        validate_cases(kind, data)
    elif kind == "pty" and isinstance(data, dict):
        data = data["pty"]
    if kind == "distinct" and len({name for name, _ in data}) != len(data):
        raise ValueError("duplicate raw operation paths")
    if not data:
        raise ValueError("empty receipt")
    return Receipt(revision, path, digest(raw), data)


def h(value):
    return escape(str(value))


def short(label):
    return re.sub(r"\b([0-9a-f]{12})[0-9a-f]{28}\b", r"\1", label)


def score(value):
    if value is None:
        return "—"
    return "Yes" if value is True else "No"


def count(values):
    values = list(values)
    if not values or all(v is None for v in values):
        return "—"
    return f"{sum(v is True for v in values)}/{len(values)}"


def table(columns, rows):
    head = "".join(f'<th scope="col">{h(c)}</th>' for c in columns)
    body = []
    for cells in rows:
        line = []
        for col, cell in zip(columns, cells, strict=True):
            style = {
                "Yes": "yes",
                "passed": "yes",
                "No": "no",
                "failed": "no",
                "missing": "no",
                "read-only": "no",
                "blocked": "no",
            }.get(str(cell), "")
            line.append(f'<td data-label="{h(col)}" class="{style}">{h(cell)}</td>')
        body.append('<tr class="item">' + "".join(line) + "</tr>")
    return (
        f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"
    )


def reason(row):
    # Do not publish raw replies, generated source or arbitrary exceptions.
    if "useful" not in row and "semantic_match" not in row:
        return "Meaning unmeasured"
    if row.get("useful", row.get("semantic_match")) is True:
        return "Matched"
    direct = row.get("direct", row)
    static = row.get("static", row)
    if direct.get("truncated"):
        return "Opaque or truncated result"
    if direct.get("cli"):
        return "Returned a different representation or value"
    if not (static.get("library") or static.get("inspect")):
        return "Undiscovered"
    error = str(static.get("reason") or direct.get("error")).lower()
    for text, label in (
        ("sensitive", "Sensitive input restricted"),
        ("conditional", "Conditional import"),
        ("constructor", "Constructor unresolved"),
        ("origin", "Origin check"),
    ):
        if text in error:
            return label
    return "Call failed" if static.get("enabled") else "No enabled form"


def direct(row, holdout):
    static = row.get("static", row)
    return [
        bool(static["library"] or static["inspect"]),
        bool(static["signatures"]),
        row["typed_input"],
        row["enabled"],
        row["invoked" if holdout else "cli"],
        row.get("useful" if holdout else "semantic_match"),
        row["generated"],
        row.get("terminal") == "displayed" if "terminal" in row else None,
        row.get("direct", row)["trust_denial"],
        row.get("direct", row)["untrusted_success"],
    ]


def wrappers(row):
    default = row["default"]["match"] is True
    selected = row["selected"]
    return [
        default,
        selected["match"] is True if selected else None,
        default or bool(selected and selected["match"] is True),
        row["manual"]["match"] is True,
    ]


def chart(pair, metrics):
    result = []
    for label, get in metrics:
        bars = []
        totals = []
        for receipt, side in zip(pair, ("Baseline", "Trial")):
            if not receipt:
                continue
            values = [get(r) for r in receipt.rows]
            if all(v is None for v in values):
                continue
            n = sum(v is True for v in values)
            totals.append(n)
            bars.append(
                f'<div class="{side}">{side}<meter aria-label="{h(label)} {side}" min="0" max="{len(values)}" value="{n}"></meter><b>{n}/{len(values)}</b></div>'
            )
        change = f"{totals[1] - totals[0]:+d}" if len(totals) == 2 else ""
        if bars:
            result.append(
                f'<article class="item"><strong>{h(label)}</strong><small>{change}</small>{"".join(bars)}</article>'
            )
    return '<div class="bars">' + "".join(result) + "</div>"


def targets(pair, holdout):
    labels = [
        "Found",
        "Signature",
        "Typed",
        "Enabled",
        "Called",
        "Exact" if holdout else "Semantic",
        "Generated",
        "PTY display",
        "Trust denied",
        "Untrusted success",
    ]
    metrics = [
        (label, lambda r, i=i: direct(r, holdout)[i]) for i, label in enumerate(labels)
    ]
    if holdout:
        metrics.append(("Python control", lambda r: r["python_match"]))
    else:
        metrics.append(("Literal", lambda r: r["result_match"]))
    result = chart(pair, metrics)
    old, new = pair
    if not new:
        return result
    before = {r["target"]: r for r in old.rows} if old else {}
    rows = []
    for r in new.rows:
        prev = before.get(r["target"])
        values = direct(r, holdout)
        extra = r["python_match"] if holdout else r["result_match"]
        rows.append(
            [
                r["target"],
                r["package"],
                score(direct(prev, holdout)[5]) if prev else "—",
                score(values[5]),
                score(extra),
                *[score(v) for v in values[:5]],
                score(values[6]),
                score(values[7]),
                reason(r),
            ]
        )
    result += f"<h3>{len(rows)} targets across {len({r['package'] for r in new.rows})} packages</h3>"
    result += table(
        [
            "Callable",
            "Package",
            "Prior",
            labels[5],
            metrics[-1][0],
            *labels[:5],
            "Generated",
            "PTY",
            "Outcome",
        ],
        rows,
    )
    return result


def adaptations(pair):
    labels = ["Default", "Selected only", "Default or selected", "Handwritten"]
    result = chart(
        pair,
        [
            (label, lambda r, i=i: wrappers(r)[i])
            for i, label in enumerate(labels)
            if i != 1
        ],
    )
    if pair[1]:
        rows = pair[1].rows
        selected = [r for r in rows if r["selected"]]
        result += f"<p>Selected conversion recipes matched {count(wrappers(r)[1] for r in selected)} among targets with a recipe. The union counts each target once.</p>"
        methods = [r for r in rows if r.get("method")]
        if methods:
            expanded = count(
                wrappers(r)[2] or (r.get("method") or {}).get("match") is True
                for r in rows
            )
            result += f"<h3>Separate generated method experiment</h3><p>Allowing an explicit method after construction yields {expanded} across all targets. This extension stays outside the default and selected conversion scores.</p>"
            result += table(
                ["Receiver", "Method options", "Matched"],
                (
                    [
                        r["target"],
                        " ".join(r["method"]["flags"]),
                        score(r["method"]["match"]),
                    ]
                    for r in methods
                ),
            )
        before = {r["target"]: wrappers(r) for r in pair[0].rows} if pair[0] else {}
        result += "<h3>Original wrapper comparison</h3><p>Prior union counts baseline matches with either the default or an explicit selection.</p>"
        result += table(
            [
                "Callable",
                "Package",
                "Prior default",
                "Prior union",
                *labels,
                "Explicit options",
            ],
            (
                [
                    r["target"],
                    r["package"],
                    score(before[r["target"]][0]) if before else "—",
                    score(before[r["target"]][2]) if before else "—",
                    *map(score, wrappers(r)),
                    " ".join((r["selected"] or {}).get("flags", [])) or "—",
                ]
                for r in rows
            ),
        )
    return result


def transports(pair, holdout):
    result = ""
    for title, receipt in zip(("Baseline", "Trial"), pair):
        if not receipt:
            continue
        rows = receipt.rows
        result += f"<h3>{title} · {h(short(receipt.revision))}</h3>"
        stats = []
        for host, label in zip(HOSTS, ("Native session", "Web session", "HTTP", "MCP")):
            replies = [r.get("transports", {}).get(host, {}) for r in rows]
            matches = (
                [r.get(host) for r in rows]
                if holdout
                else [v.get("semantic_match") for v in replies]
            )
            stats.append(
                [label, count(v.get("success") for v in replies), count(matches)]
            )
        result += table(
            [
                "Direct interface",
                "Successful response",
                "Exact" if holdout else "Semantic",
            ],
            stats,
        )
    if pair[1]:

        def matches(r):
            for key in HOSTS:
                yield (
                    r.get(key)
                    if holdout
                    else r.get("transports", {}).get(key, {}).get("semantic_match")
                )

        result += table(
            ["Trial callable", "Native session", "Web session", "HTTP", "MCP"],
            ([r["target"], *map(score, matches(r))] for r in pair[1].rows),
        )
    return result


def interfaces(pair):
    result = ""
    for title, receipt in zip(("Baseline", "Trial"), pair):
        if not receipt:
            continue
        rows = receipt.rows
        result += table(
            [title, *ADAPTERS],
            [
                [
                    receipt.revision,
                    *[
                        count(r.get("wrapper", {}).get(k) for r in rows)
                        for k in ADAPTERS
                    ],
                ]
            ],
        )
    if pair[1]:
        result += table(
            ["Trial callable", *ADAPTERS],
            (
                [r["target"], *[score(r.get("wrapper", {}).get(k)) for k in ADAPTERS]]
                for r in pair[1].rows
            ),
        )
    return result


def regression(receipts):
    names = ("python", "cli", "tui", "flutter", "flutter_web", "http", "mcp")
    rows = []
    for item in receipts:
        plan = item.data["plan"]["report"]
        planned = (
            item.data["plan"]["code"] == 0
            and plan.get("executed") is False
            and plan.get("runtime_checked") is False
            and plan.get("revision")
            and len(plan.get("cases", [])) == 1
            and set(plan["cases"][0]["adapters"]) == set(names)
        )
        for phase in ("before", "broken", "restored"):
            stage = item.data[phase]
            report = stage["report"]
            checks = [c for c in report["checks"] if c["adapter"] in names]
            by_name = {c["adapter"]: c["status"] for c in checks}
            statuses = [by_name.get(key, "missing") for key in names]
            broken = phase == "broken"
            expected = "failed" if broken else "passed"
            ok = bool(
                planned
                and stage["code"] == int(broken)
                and report.get("revision")
                and (report["revision"] != plan["revision"]) == broken
                and len(checks) == len(names)
                and statuses == [expected] * len(names)
            )
            rows.append([item.path.stem, phase.capitalize(), *statuses, score(ok)])
    expected = {"local", "adapted", "stub", "objects"}
    absent = sorted(expected - {r.path.stem for r in receipts})
    note = (
        f"<p>Missing standard fixtures · {h(', '.join(absent))}</p>" if absent else ""
    )
    return note + table(["Fixture", "Phase", *ADAPTERS, "As expected"], rows)


def standard(pair):
    labels = {
        "callables": "Callable paths",
        "signatures": "Signatures",
        "typed": "With types",
        "forms": "Suggested forms",
        "enabled_forms": "Enabled forms",
        "enabled_modules": "Enabled modules",
    }

    def summary(item):
        if not item:
            return {}
        d = item.data
        totals = d["totals"]["with_stubs"]
        result = {"Available module entries": d["inventory"]["available"]}
        for key, label in labels.items():
            if d["forms_measured"] or key not in (
                "forms",
                "enabled_forms",
                "enabled_modules",
            ):
                result[label] = totals[key]
        result.update(
            {
                k.replace("_", " ").capitalize(): v
                for k, v in d["eligibility"].get("with_stubs.all", {}).items()
                if k != "enabled"
            }
        )
        result["Inventory errors"] = len(d["errors"])
        return result

    a, b = map(summary, pair)
    result = table(
        ["Measure", "Baseline", "Trial", "Change"],
        (
            [
                k,
                format(a[k], ",") if k in a else "—",
                format(b[k], ",") if k in b else "—",
                f"{b[k] - a[k]:+,}" if k in a and k in b else "—",
            ]
            for k in a | b
        ),
    )
    for label, item in zip(("Baseline", "Trial"), pair):
        if item:
            result += f"<p>{label} · Approved data-only examples passed {count(r['passed'] for r in item.data.get('execution', []))}.</p>"
    if pair[1]:
        data = pair[1].data
        rows = []
        for r in data["modules"]:
            totals = r.get("with_stubs", {})
            values = [
                totals.get(k, 0)
                if r["available"]
                and (data["forms_measured"] or k not in ("forms", "enabled_forms"))
                else "—"
                for k in list(labels)[:-1]
            ]
            rows.append([r["name"], r["kind"], *values])
        result += table(["Module", "Kind", *list(labels.values())[:-1]], rows)
    return result


def distinct(pair):
    rows = []
    for side, item in zip(("Baseline", "Trial"), pair):
        if item:
            rows.append(
                [side, len(item.rows), len({canonical for _, canonical in item.rows})]
            )
    return table(["Run", "Enabled paths", "Distinct static names"], rows)


def rendered(pair):
    stats = []
    detail = []
    for label, item in zip(("Baseline", "Trial"), pair):
        if not item:
            continue
        for key, host in (
            ("native_first", "Native · first attempt"),
            (
                "native",
                "Native · across runs" if "native_first" in item.data else "Native",
            ),
            ("web_first", "Chromium · first attempt"),
            ("web_repeat", "Chromium · second attempt"),
            (
                "web",
                "Chromium · across runs" if "web_first" in item.data else "Chromium",
            ),
            ("native_supplement", "Native supplement"),
            ("combined_native", "Native combined"),
            ("web_supplement", "Chromium supplement"),
            ("combined_web", "Chromium combined"),
        ):
            if key not in item.data:
                continue
            rows = item.data[key]["rows"]
            passed = [r for r in rows if r["status"] == "passed"]
            stats.append(
                [
                    label,
                    host,
                    f"{len(passed)}/{len(rows)}",
                    len({r["module"] for r in passed}),
                    len({r["module"] for r in rows if r["status"] != "unmeasured"}),
                    sum(r["status"] == "unmeasured" for r in rows),
                ]
            )
            if key not in ("combined_native", "combined_web"):
                detail.extend(
                    [label, host, r["module"], r["symbol"], r["status"]] for r in rows
                )
    notes = "".join(
        f"<p>{label} · {h(item.data['run_note'])}</p>"
        for label, item in zip(("Baseline", "Trial"), pair)
        if item and item.data.get("run_note")
    )
    return (
        notes
        + table(
            [
                "Run",
                "Host",
                "Passed / planned",
                "Passing modules",
                "Modules attempted",
                "Unmeasured journeys",
            ],
            stats,
        )
        + table(["Run", "Host", "Module", "Selection", "Result"], detail)
    )


def objects(kind, item):
    if kind == "visual":
        rows = item.rows
        return (
            f"<h3>{count(r['status'] == 'passed' for r in rows)} rendered journeys passed</h3>"
            + table(
                ["Host", "Journey", "Observation", "Result"],
                (
                    [r["host"], r["journey"], r["observation"], r["status"]]
                    for r in rows
                ),
            )
        )
    key = {"pty": "passed", "session": "matched", "composition": "match"}[kind]
    rows = item.rows
    result = f"<h3>{count(r.get(key, False) is True for r in rows)} matched</h3>"
    if kind == "composition":
        return result + table(
            ["Callable", "Package", "Initial kind", "Projection matched"],
            (
                [
                    r["target"],
                    r["package"],
                    r.get("initial", "Unavailable"),
                    score(r.get(key, False)),
                ]
                for r in rows
            ),
        )
    return result + table(
        ["Start", "Follow-up", "Expected display", "Matched"],
        (
            [
                r["target"],
                r.get("method", "—"),
                r.get("expected", "—"),
                score(r.get(key, False)),
            ]
            for r in rows
        ),
    )


def sources(runs):
    rows = []
    metadata = []
    for key, items in runs.items():
        for item in items:
            title = key.replace("_", " ")
            rows.append([title, item.revision, item.path.name, item.sha])
            if isinstance(item.data, dict):
                for field in (
                    "python",
                    "platform",
                    "manifest_sha256",
                    "lock_sha256",
                    "cli_sha256",
                    "adapt_sha256",
                    "frozen_sha256",
                    "corrected_expectation",
                    "hug_records",
                    "packages",
                ):
                    if field in item.data:
                        value = item.data[field]
                        if isinstance(value, dict):
                            value = " · ".join(
                                f"{k}={v}" for k, v in sorted(value.items())
                            )
                        metadata.append([title, field, value])
    return table(["Run", "Source identity", "Receipt", "SHA-256"], rows) + table(
        ["Run", "Field", "Recorded value"], metadata
    )


def limitation(kind, row):
    if kind == "composition":
        return "" if row.get("match") else "No matching local projection"
    if kind != "generated":
        return "" if row.get("useful", row.get("semantic_match")) else reason(row)
    default, _, combined, manual = wrappers(row)
    if not manual:
        return "Handwritten control failed"
    if combined:
        return "" if default else "Needs explicit conversion"
    if (row.get("method") or {}).get("match") is True:
        return "Needs a separate generated method"
    return "No matching default or selected wrapper"


def document(revision, runs):
    parts = []

    def section(label, body):
        parts.append((label, body))

    def get(key):
        return next(iter(runs.get(key, [])), None)

    def pair(key):
        return get("baseline_" + key), get(key)

    def mark(item):
        if not item:
            return "Missing"
        return "Current" if item.revision == revision else "Stale / other build"

    def caption(key):
        old, new = pair(key)
        baseline = (
            f"Baseline · {h(short(old.revision))}" if old else "Baseline · Missing"
        )
        trial = f"{mark(new)} · {h(short(new.revision))}" if new else "Trial · Missing"
        return f'<p class="identity">{baseline} &nbsp; / &nbsp; {trial}</p>'

    status = []
    for key, label in KINDS.items():
        old, new = pair(key)
        status.append(
            [
                label,
                short(old.revision) if old else "—",
                short(new.revision) if new else "—",
                mark(new),
            ]
        )
    highlights = []
    for key, title, metric in (
        ("matrix", "Direct meaning", lambda r: r.get("semantic_match")),
        ("holdout", "Holdout exact", lambda r: r["useful"]),
        ("generated", "Default or selected", lambda r: wrappers(r)[2]),
        ("composition", "Local projections", lambda r: r.get("match", False)),
    ):
        old, item = pair(key)
        value = count(metric(r) for r in item.rows) if item else "—"
        comparison = (
            f"Baseline {count(metric(r) for r in old.rows)}" if old else "No baseline"
        )
        highlights.append(
            f'<article class="item">{title}<b>{value}</b><span>{comparison} · {mark(item)}</span></article>'
        )
    section(
        "Overview",
        '<div class="summary">'
        + "".join(highlights)
        + "</div>"
        + "<p>Current means the supplied source label matches the requested revision. Stale measurements describe another build. A dash marks an unavailable result or inapplicable check. No means the criterion was missed.</p>"
        + table(["Evidence", "Baseline", "Trial", "Revision status"], status),
    )
    for key in ("matrix", "holdout"):
        holdout = key == "holdout"
        note = (
            "The independent set uses exact JSON comparisons with reviewed Python controls. Generation checks syntax only. Prior shows the baseline exact result. PTY display alone cannot establish result quality."
            if holdout
            else "Literal compares the displayed value with the reviewed expectation. Semantic also allows reviewed reversible representations such as byte strings, tuple arrays and reordered mapping keys. Opaque placeholders earn no credit. Prior shows the baseline semantic result."
        )
        section(
            KINDS[key],
            caption(key)
            + f"<p>{note} Chart changes are counts of targets. Typed means at least one input has type evidence.</p>"
            + targets(pair(key), holdout),
        )
    section(
        "Wrappers",
        caption("generated")
        + "<p>The runner tried each reviewed wrapper through the CLI. The default uses no options. Selected recipes use explicit conversions. Handwritten Python serves as a separate control.</p>"
        + adaptations(pair("generated")),
    )
    section(
        "Interfaces",
        caption("matrix")
        + "<h3>Handwritten wrappers · seven adapters</h3><p>Python, CLI, terminal session, Flutter session, web loopback, in-memory HTTP and MCP stdio. These checks cannot verify graphical rendering.</p>"
        + interfaces(pair("matrix"))
        + "<h3>Direct frozen calls</h3><p>Response success and result meaning are separate. An incomplete response may follow execution. Check effects before retrying.</p>"
        + transports(pair("matrix"), False)
        + "<h3>Direct holdout calls</h3>"
        + caption("holdout")
        + transports(pair("holdout"), True),
    )
    section(
        "Regressions",
        caption("seven")
        + "<p>Each probe introduces a deliberate defect. As expected requires the indicated phase to pass, fail, then pass across all seven named adapters and the restored fixture revision to match the original. Optional skipped checks are excluded.</p>"
        + regression(runs.get("seven", [])),
    )
    section(
        "Modules",
        "<p>Source plus bundled stubs. Raw paths include aliases and re-exports. Available files may fail to import. A suggested form can remain restricted. Only the approved examples below were exercised by this inventory.</p>"
        + "<h3>Static operation estimate</h3>"
        + caption("distinct")
        + "<p>Grouping enabled paths by declared origin, original name and method owner estimates duplication. Runtime identity remains unverified.</p>"
        + distinct(pair("distinct"))
        + "<h3>Catalog and execution</h3>"
        + caption("stdlib")
        + standard(pair("stdlib")),
    )
    section(
        "Rendered modules",
        caption("rendered")
        + "<p>Actual host journeys. The supplement expands native coverage only. Combined includes the original native suite and the supplement. Module totals count distinct module names with at least one passing journey. Repeated selections can exercise different inputs.</p>"
        + rendered(pair("rendered")),
    )
    for key, note in (
        (
            "composition",
            "Explicit follow-up operations on retained objects use reviewed projections. These scores do not increase direct or wrapper coverage. Sensitive inputs stay excluded.",
        ),
        (
            "visual",
            "These multi-step workflows exercise real controls. They use a separately identified renderer and core pair and do not increase the standard library totals.",
        ),
        (
            "session",
            "Local worker calls check the retained receiver and method result without rendering a user interface.",
        ),
        (
            "pty",
            "A real pseudo-terminal checks the displayed follow-up result. This does not exercise native or browser controls.",
        ),
    ):
        item = get(key)
        section(
            KINDS[key],
            caption(key) + f"<p>{note}</p>" + (objects(key, item) if item else ""),
        )
    limits = []
    for key in ("matrix", "holdout", "generated", "composition"):
        item = get(key)
        if not item:
            continue
        for row in item.rows:
            issue = limitation(key, row)
            if issue:
                limits.append([row["target"], KINDS[key], short(item.revision), issue])
    section(
        "Limitations",
        "<p>These gaps refer to the specific reviewed inputs. Missing measurements, incomplete results and intentional restrictions require different follow-up. Keep private inputs behind reviewed wrappers. Inspect the host tables for interface-specific failures and the rendered suite for read-only and missing selections.</p>"
        + table(["Callable", "Measure", "Trial", "Limitation"], limits),
    )
    section(
        "Sources",
        "<p>Receipt hashes identify the original files. Revision labels come from the operator. Compare the interpreter, platform, dependency versions and artifact identifiers where recorded. Missing metadata is unknown. Measurements cover reviewed fixtures only and grant no authority to run other operations.</p>"
        + sources(runs),
    )
    links = "".join(
        f'<a href="#s{i}">{label}</a>' for i, (label, _) in enumerate(parts)
    )
    body = "".join(
        f'<section id="s{i}"><h2 tabindex="-1">{label}</h2>{content}</section>'
        for i, (label, content) in enumerate(parts)
    )
    return (
        PAGE.replace("NAV_LINKS", links)
        .replace("REPORT_SECTIONS", body)
        .replace("REVISION_LABEL", h(revision), 1)
    )


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Product compatibility · Hug 3</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6f5;color:#172f36;font:16px/1.5 system-ui,sans-serif;overflow-wrap:anywhere}
header{background:#10363c;color:#f6fffb;padding:2.2rem 5vw}header strong,small{color:#8ce3c4;letter-spacing:.1em}
h1,h2,h3,p{margin:0 0 .8rem}h1{font-size:clamp(2rem,4vw,3.3rem);letter-spacing:-.045em}
header span,.identity{font:14px/1.6 monospace}main,aside{max-width:1450px;margin:auto;padding:0 4vw}
aside{display:flex;flex-wrap:wrap;align-items:center;gap:.65rem;padding-block:1.3rem}
input,button{border:1px solid #849d9e;border-radius:7px;font:inherit;padding:.6rem .85rem}
input{min-width:0;flex:1 1 15rem}button{background:#14494b;color:white;cursor:pointer}
:focus-visible{outline:3px solid #d27615;outline-offset:3px}
nav{display:flex;flex-wrap:wrap;gap:.35rem;margin-bottom:1.4rem}
a{color:#14555b;padding:.4rem .65rem;border-radius:5px;font-weight:600;text-underline-offset:3px}
a:hover,a[aria-current]{background:#d5eae5}
section{margin-bottom:2rem;padding:clamp(.9rem,2vw,2rem);background:white;border:1px solid #d9e2e1;border-radius:14px}
h2{font-size:1.65rem;letter-spacing:-.025em}h3{margin-top:1.5rem}
p{color:#40585e;max-width:90ch}.identity{color:#17535a}
.summary,.bars{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr));gap:.75rem;margin:1rem 0}
article{border-radius:10px;background:#eaf4f1;padding:1rem}
.summary b{display:block;font-size:2rem;font-variant-numeric:tabular-nums}
.summary span{color:#375a5a;font-size:.9rem}small{float:right;color:#265e5e;font-weight:bold}
article div{display:grid;grid-template-columns:4rem minmax(0,1fr) 3rem;align-items:center;gap:.3rem;font-size:.86rem;margin-top:.5rem}
meter{min-width:0;width:100%;height:18px}meter::-webkit-meter-optimum-value{background:#63778d}
article div.Trial meter::-webkit-meter-optimum-value{background:#00765f}
table{border-spacing:0;width:100%;font-size:.87rem;margin:1rem 0 1.5rem;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:.62rem .48rem;border-bottom:1px solid #e1e9e7}
th{overflow-wrap:normal;position:sticky;top:0;background:#e0ece9;color:#234950}td:first-child{font-weight:600}tr:hover{background:#eff6f4}
.no{color:#953f21;background:#fff2eb}.yes{color:#096452}
[hidden]{display:none!important}
@media(max-width:1100px){
thead{position:absolute;clip-path:inset(100%);width:1px;height:1px;overflow:hidden}
table,tbody,tr,td{display:block}tr{margin-bottom:.8rem;border:1px solid #d9e2e1;border-radius:8px;overflow:hidden}
td{display:grid;grid-template-columns:minmax(0,38%) minmax(0,1fr);gap:.6rem;padding:.4rem .6rem}
td:before{content:attr(data-label);color:#45606a;font-weight:500}td:first-child{background:#eaf4f1}
header{padding-block:1.3rem}nav{font-size:.89rem}a{padding:.3rem .45rem}label{width:100%}}
</style></head><body><header><strong>HUG 3 &nbsp; / &nbsp; TRIAL EVIDENCE</strong>
<h1>Product compatibility</h1><span>Requested revision · REVISION_LABEL</span></header>
<aside><label for="query">Search all sections</label><input id="query" type="search" placeholder="Try Pillow or read-only">
<button id="clear">Clear</button><output aria-live="polite"></output></aside>
<main><nav aria-label="Report sections">NAV_LINKS</nav>
<noscript>All sections are shown. Use your browser’s Find command.</noscript>REPORT_SECTIONS</main>
<script>
const q=document.querySelector('input'), links=[...document.querySelectorAll('nav a')];
const parts=[...document.querySelectorAll('section')].map(s=>({
  s, items:[...s.querySelectorAll('.item')].map(el=>[el,Array.from(el.children,c=>c.textContent).join(" ").toLowerCase()]),
  tables:[...s.querySelectorAll('table')]}));
function show(){
 const term=q.value.trim().toLowerCase(), active=links.find(a=>a.hash===location.hash)||links[0];
 let n=0;
 parts.forEach(({s,items,tables},i)=>{
   let hits=0;
   for(const [el,text] of items){el.hidden=!!term&&!text.includes(term);if(!el.hidden)hits++}
   for(const t of tables)t.hidden=!!term&&!t.querySelector('tbody tr:not([hidden])');
   s.hidden=term?!hits:links[i]!==active;
   if(!term&&links[i]===active) links[i].setAttribute('aria-current','page');
   else links[i].removeAttribute('aria-current');
   n+=hits;
 });
 document.querySelector('output').textContent=term?(n?n+' matching rows or cards':'No matches'):'';
}
document.querySelector('#clear').onclick=()=>{q.value='';show();q.focus()};
q.oninput=show;
links.forEach(a=>a.onclick=e=>{e.preventDefault();q.value='';history.pushState(null,'',a.hash);show();document.querySelector(a.hash+' h2').focus({preventScroll:true});window.scrollTo(0,0)});
window.onpopstate=()=>{q.value='';show()};
show();
</script></body></html>
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--revision", required=True, help="requested development revision"
    )
    parser.add_argument(
        "--artifact",
        nargs=2,
        metavar=("REV", "FILE"),
        action="append",
        help="hash a wheel or supporting artifact without embedding it",
    )
    for kind in KINDS:
        parser.add_argument(
            "--" + kind,
            nargs=2,
            metavar=("REV", "FILE"),
            action="append" if kind == "seven" else "store",
        )
        if kind in ("matrix", "holdout", "generated", "stdlib", "rendered", "distinct"):
            parser.add_argument("--baseline-" + kind, nargs=2, metavar=("REV", "FILE"))
    args = vars(parser.parse_args(argv))
    output = args.pop("output")
    revision = args.pop("revision")
    runs = {}
    try:
        for key, spec in args.items():
            if not spec:
                continue
            kind = key.removeprefix("baseline_")
            for rev, filename in spec if key in ("seven", "artifact") else [spec]:
                path = Path(filename)
                if output.resolve() == path.resolve() or (
                    output.exists() and path.samefile(output)
                ):
                    raise ValueError("output would overwrite an input")
                if key == "seven" and key in runs and runs[key][0].revision != rev:
                    raise ValueError(
                        "seven-adapter fixtures need the same source revision"
                    )
                runs.setdefault(key, []).append(read(kind, rev, path))
        if not runs.keys() - {"artifact"}:
            parser.error("supply at least one evidence file")
        key = "report structure"
        report = document(revision, runs)
        output.write_text(report, encoding="utf-8")
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        parser.error(f"check evidence ({key}): {error}")


if __name__ == "__main__":
    main()

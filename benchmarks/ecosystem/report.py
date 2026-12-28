"""Read saved audit receipts and write one offline HTML document."""

import argparse
import base64
import hashlib
import json
from collections import Counter
from html import escape
from pathlib import Path

STYLE = """
*{box-sizing:border-box}
body{margin:auto;max-width:75rem;padding:1rem;color:#182f40;background:#f5f7fa;
font:1rem/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
header,section{background:white;border:1px solid #cdd8df;border-radius:.65rem;
padding:clamp(.8rem,3vw,2rem);margin:1rem 0}
header{border-top:6px solid #096d65}
h1,h2,h3{line-height:1.2;margin:.4em 0}
h1{font-size:clamp(2rem,5vw,3rem);letter-spacing:-.04em}
p{max-width:78ch}
a,summary{color:#005f65;font-weight:600}
nav,.tools{display:flex;flex-wrap:wrap;align-items:center;gap:.7rem 1rem}
input,button,select{font:inherit;padding:.45rem;border:1px solid #627789;
border-radius:.35rem;max-width:100%;background:white;color:inherit;min-width:0}
button{background:#075f61;color:white}
summary,button{cursor:pointer}
:focus-visible{outline:3px solid #b94600;outline-offset:2px}
.scroll{overflow:auto;margin:1em 0}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:.45rem .75rem;min-width:7rem;border-bottom:1px solid #dce4e9}
th:first-child{text-align:left;min-width:11rem}
thead,tr:nth-child(even){background:#eef5f6}
details{border-top:1px solid #dce4e9;padding:.55rem .2rem}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.88rem;background:#f4f7fa;padding:.8rem}
small{display:block;color:#455e70}
[hidden]{display:none}
"""
SCRIPT = """
const query = document.querySelector('input'), scope = document.querySelector('select');
const entries = [...document.querySelectorAll('details[data-group]')].map(
  el => [el, el.textContent.toLowerCase()]);
function filter(){
  const words = query.value.toLowerCase().trim().split(/\\s+/);
  let count = 0;
  for(const [el, content] of entries){
    el.hidden = (scope.value && el.dataset.group !== scope.value) ||
      !words.every(word => content.includes(word));
    if(!el.hidden) count++;
  }
  document.querySelector('#jump').disabled = !count;
  document.querySelector('output').textContent = count + ' of ' + entries.length + ' records';
}
query.oninput = scope.onchange = filter;
document.querySelector('#jump').onclick = () => {
  document.querySelector('details[data-group]:not([hidden]) summary')?.focus();
};
document.querySelector('button').onclick = () => {
  query.value = scope.value = ''; filter(); query.focus();
};
document.querySelector('.tools').hidden = false;
filter();
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def policy_hash(text):
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def show(value):
    return escape(str(value))


def evidence(data):
    return "<pre>" + show(json.dumps(data, ensure_ascii=False, indent=2)) + "</pre>"


def table(title, columns):
    keys = dict.fromkeys(key for values in columns.values() for key in values)
    head = "".join(f'<th scope="col">{show(name)}</th>' for name in columns)
    rows = []
    for key in keys:
        cells = "".join(
            f"<td>{show(values.get(key, '—'))}</td>" for values in columns.values()
        )
        rows.append(f'<tr><th scope="row">{show(key)}</th>{cells}</tr>')
    return (
        f'<div class="scroll" tabindex="0" role="region" aria-label="{show(title)}">'
        f'<table><thead><tr><th scope="col">{show(title)}</th>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def record(group, title, summary, data):
    return (
        f'<details data-group="{group}"><summary>{show(title)}'
        f"<small>{show(summary)}</small></summary>{evidence(data)}</details>"
    )


def index(rows, field):
    result = {row[field]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f"Duplicate {field}")
    return result


def ratio(n, total):
    return f"{n:,} / {total:,}"


def matrix_counts(data):
    rows = data["rows"]
    counts = data["counts"]
    total = len(rows)
    metrics = {
        key.replace("_", " "): ratio(value, total)
        for key, value in counts.items()
        if isinstance(value, int) and key != "conversion_match"
    }
    if "conversion_match" in counts:
        metrics["conversion match"] = ratio(
            counts["conversion_match"], counts["needs_conversion"]
        )
    for key, value in counts.get("wrapper", {}).items():
        metrics["wrapper · " + key] = ratio(value, total)
    return metrics


def package_targets(manifest):
    targets = {
        name: (pkg, args)
        for pkg, calls in manifest.items()
        for name, args in calls.items()
    }
    if len(targets) != sum(map(len, manifest.values())):
        raise ValueError("Duplicate manifest target")
    return targets


def generated_outcomes(manifest, runs):
    targets = package_targets(manifest)
    scores = {}
    details = []
    for label, data in runs.items():
        rows = index(data["rows"], "target")
        if rows.keys() != targets.keys():
            raise ValueError(f"{label} generated targets differ from manifest")
        totals = Counter()
        for name, row in rows.items():
            if (row["package"], row["inputs"]) != targets[name]:
                raise ValueError(f"{label} generated inputs differ for {name}")
            outcomes = []
            matched = False
            for mode in ("default", "selected", "manual"):
                case = row[mode]
                if case is None:
                    continue
                totals[mode] += 1
                if (
                    mode != "manual"
                    and case["cli"] is not None
                    and case["reviewed"] is not True
                ):
                    raise ValueError(f"{label} missing source review for {name}")
                if case["match"] is True and case["cli"] is not True:
                    raise ValueError(f"{label} missing CLI result for {name}")
                success = case["match"] is True
                totals[mode + "_match"] += success
                matched |= mode != "manual" and success
                result = (
                    "match" if success else "different" if case["cli"] else "no result"
                )
                outcomes.append(f"{mode} {result}")
            totals["combined"] += matched
            details.append(
                record("generated", f"{label} · {name}", ", ".join(outcomes), row)
            )
        scores[label] = {
            "Default": ratio(totals["default_match"], len(rows)),
            "Selected flags": ratio(totals["selected_match"], totals["selected"]),
            "Either generated version": ratio(totals["combined"], len(rows)),
            "Hand-written control": ratio(totals["manual_match"], len(rows)),
        }
    return (
        "<p>CLI outputs matching frozen expectations. Selected flags were tried on a subset. "
        "Either version counts each target once. Only reviewed files ran. A match does not "
        "establish the internal Python types or the behavior of returned objects.</p>"
        + table("Matching output", scores)
        + "".join(details)
    )


def packages(manifest, runs, probes, before):
    targets = package_targets(manifest)
    details = {name: {} for name in targets}
    result = [
        (
            f"<p>{len(manifest)} distributions · {len(targets)} frozen calls. "
            "Each column stands alone. — means unmeasured. Direct CLI success requires a result, "
            "terminal means a PTY displayed one. Result match compares display text. "
            "Conversion match uses only calls with non-string arguments. Trust denial is expected. "
            "Generated means Python was emitted, never executed by that probe. "
            "Reachable follows visible import roots and public child links from library --installed to a "
            "listed declaration, including read-only entries. Library measures library --only (file catalog on older wheels). Shared catalog match compares the entire "
            "library --forms declaration and origin to inspect, including read-only entries.</p>"
        )
    ]
    if before is not None:
        if before.keys() != targets.keys() or any(
            before[n]["package"] != targets[n][0] for n in targets
        ):
            raise ValueError("Initial probe differs from manifest")
        result.append(
            "<p>Initial lookup probe · "
            + " · ".join(
                f"{key} exit zero {ratio(sum(r[key]['exit'] == 0 for r in before.values()), len(targets))}"
                for key in ("inspect", "run")
            )
            + ". Exit codes only.</p>"
        )
    transports = {}
    for label, data in (runs | probes).items():
        rows = index(data["rows"], "target")
        if rows.keys() != targets.keys():
            raise ValueError(f"{label} differs from manifest")
        for name, row in rows.items():
            pkg, args = targets[name]
            if row["package"] != pkg or row.get("values", args) != args:
                raise ValueError(f"{label} differs for {name}")
            details[name][label] = {
                k: v
                for k, v in row.items()
                if k not in ("output", "display", "untrusted_error", "transports")
            }
            if "transports" in row:
                details[name][label]["transports"] = {
                    key: {
                        k: v
                        for k, v in item.items()
                        if k in ("success", "result_match", "semantic_match", "error")
                    }
                    for key, item in row["transports"].items()
                }
        channels = (
            data["counts"] if label in probes else data["counts"].get("transports", {})
        )
        if channels:
            transports[label] = {
                f"{key} · {metric}": ratio(value, len(rows))
                for key, items in channels.items()
                for metric, value in items.items()
            }
    result.append(
        "<p>Reviewed wrappers use their own expectations. Native means a session, "
        "browser means intercepted Chromium, HTTP uses the binder and MCP uses SDK stdio. "
        "A null wrapper outcome gives no observed result.</p>"
    )
    result.append(
        table("Direct & wrapper", {k: matrix_counts(v) for k, v in runs.items()})
    )
    if transports:
        result.append(
            "<h3>Direct transports</h3><p>Native and web sessions have no rendered window. "
            "HTTP and MCP measure calls. Semantic comparison allows reviewed alternative representations.</p>"
        )
        result.append(table("Transport", transports))
    for name, (pkg, args) in targets.items():
        outcomes = []
        for label in runs:
            row = details[name][label]
            direct = (
                "match"
                if row["result_match"]
                else "different"
                if row["cli"]
                else "no result"
            )
            wrapper = {True: "pass", False: "fail", None: "—"}[
                row.get("wrapper", {}).get("cli")
            ]
            outcomes.append(f"{label} CLI {direct}, wrapper {wrapper}")
        if before is not None:
            details[name]["Initial exit codes"] = {
                k: before[name][k]["exit"] for k in ("inspect", "run")
            }
        result.append(
            record(
                "packages",
                f"{pkg} · {name}",
                " · ".join(outcomes),
                {"arguments": args, **details[name]},
            )
        )
    return "".join(result)


def standard(runs):
    inventory, totals, modules, checks = {}, {}, {}, {}
    for label, data in runs.items():
        inv = data["inventory"]
        rows = index(data["modules"], "name")
        if (
            len(rows) != inv["total"]
            or sum(r["available"] for r in rows.values()) != inv["available"]
        ):
            raise ValueError(f"Incomplete inventory for {label}")
        inventory[label] = {
            "top level": inv["top_level"],
            "available": ratio(inv["available"], len(rows)),
            **inv["by_kind"],
        }
        for mode in ("source_only", "with_stubs"):
            counts = data["totals"][mode]
            totals[label + " · " + mode.replace("_", " ")] = {
                key.replace("_", " "): counts.get(key, 0)
                for key in (
                    "candidates",
                    "discovered_candidates",
                    "callables",
                    "signatures",
                    "typed",
                    "unresolved",
                    "forms",
                    "enabled_forms",
                    "enabled_modules",
                )
                if data["forms_measured"]
                or "form" not in key
                and key != "enabled_modules"
            }
        for name, row in rows.items():
            modules.setdefault(name, {})[label] = row
        checks[label] = data["execution"]
    result = [table("Inventory", inventory), table("Static coverage", totals)]
    categories = {
        label: {
            key.removeprefix("with_stubs.").replace(".", " · "): ratio(
                values.get("enabled", 0), sum(values.values())
            )
            for key, values in data["eligibility"].items()
            if key.startswith(("with_stubs.kind.", "with_stubs.shape."))
        }
        for label, data in runs.items()
        if data["forms_measured"]
    }
    if any(categories.values()):
        result.append(
            "<h3>Eligibility with stubs</h3><p>Enabled / assessed within each callable kind or signature shape. Categories can overlap.</p>"
        )
        result.append(table("Category", categories))
    for label, data in runs.items():
        result.append(
            f"<details><summary>{show(label)} · definitions, inventory gaps, callable kinds, signature shapes and restrictions</summary>"
            + evidence(
                {
                    k: data[k]
                    for k in ("denominators", "inventory", "eligibility", "errors")
                }
            )
            + "</details>"
        )
    result.append(
        "<h3>Module directory</h3><p>Enabled / suggested forms with stubs. Expand for both modes, missing candidates and denial reasons. Absent counts in sparse measured rows mean zero.</p>"
    )
    for name, group in sorted(modules.items()):
        summaries = []
        for label, data in runs.items():
            row = group.get(label)
            if row is None:
                summaries.append(label + " absent")
                continue
            counts = row["with_stubs"]
            forms = (
                ratio(counts.get("enabled_forms", 0), counts.get("forms", 0))
                if data["forms_measured"]
                else "—"
            )
            summaries.append(f"{label} {row['kind']} {forms}")
        result.append(record("modules", name, " · ".join(summaries), group))
    return "".join(result), journeys(checks, False)


def journeys(runs, rendered):
    columns, records = {}, []
    suite = None
    for label, rows in runs.items():
        cases = [
            (r["module"], r["symbol"])
            if rendered
            else (r["name"], r["values"], r["expected"])
            for r in rows
        ]
        if suite is not None and cases != suite:
            raise ValueError(f"Different reviewed cases for {label}")
        suite = cases
        passed = [r for r in rows if r["status"] == "passed"]
        columns[label] = {
            "passed calls": ratio(len(passed), len(rows)),
            "passing modules": ratio(
                len({r["module"] for r in passed}), len({r["module"] for r in rows})
            ),
            **Counter(r["status"] for r in rows if r["status"] != "passed"),
        }
        for i, row in enumerate(rows, 1):
            name = row["module"] + "." + row["symbol"] if rendered else row["name"]
            records.append(
                record(
                    "rendered" if rendered else "execution",
                    name,
                    f"{label} · #{i} · {row['status']}",
                    row,
                )
            )
    for key in sorted(set().union(*columns.values())):
        for counts in columns.values():
            counts.setdefault(key, 0)
    return table("Reviewed cases", columns) + "".join(records)


WIDGET_STATUSES = ("result", "unavailable", "launch_refusal", "error", "driver_error")


def widget_flags(row, title):
    warning = row.get("warning", "")
    if not isinstance(warning, str):
        raise TypeError(f"Invalid widget warning for {title} · {row['target']}")
    flags = {
        "trust prompt": bool(warning.strip()),
        "cancel preserved inputs": row["cancel_preserved"],
        "confirmed": row["confirmed"],
    }
    if row["status"] == "result":
        flags.update(
            {
                "incomplete preview": row["truncated"],
                "exact match": row["result_match"],
                "semantic match": row["semantic_match"],
            }
        )
    if row["status"] not in WIDGET_STATUSES or not all(
        isinstance(value, bool) for value in flags.values()
    ):
        raise ValueError(f"Invalid widget outcome for {title} · {row['target']}")
    return flags


def widgets(runs, manifest, sources):
    columns, records = {}, []
    targets = package_targets(manifest)
    for label, directory in runs:
        expectations = {}
        for host in ("native", "web"):
            title = f"{label} · {host}"
            if title in columns:
                raise ValueError(f"Repeated widget label {label}")
            folder = Path(directory) / ("external-" + host)
            raw = (folder / "build.json").read_bytes()
            build = json.loads(raw)
            if (
                build["host"] != host
                or build["manifest"] != sources["Frozen targets"]["sha256"]
            ):
                raise ValueError(f"Wrong host or manifest for {title}")
            identity = {k: build[k] for k in ("hug", "python", "projections")}
            if host == "native":
                native = identity
            elif identity != native:
                raise ValueError(f"Widget builds differ for {label}")
            sources["widgets · " + title] = {
                "sha256": digest(raw),
                "host": host,
                "manifest": build["manifest"],
                **identity,
                **({"chromium": build["chromium"]} if host == "web" else {}),
            }
            files = {p.stem: p for p in folder.glob("*.json") if p.name != "build.json"}
            if files.keys() != targets.keys():
                changed = sorted(files.keys() ^ targets.keys())
                raise ValueError(f"Widget files differ for {title}: {changed}")
            counts = Counter()
            for name, (pkg, args) in targets.items():
                raw = files[name].read_bytes()
                row = json.loads(raw)
                if not isinstance(row, dict):
                    raise TypeError(f"Invalid widget receipt for {title} · {name}")
                if (
                    row["host"] != host
                    or row["target"] != name
                    or row["package"] != pkg
                    or json.dumps(row["values"], sort_keys=True)
                    != json.dumps(args, sort_keys=True)
                    or expectations.setdefault(name, row["expected"]) != row["expected"]
                ):
                    raise ValueError(f"Widget receipt differs for {title} · {name}")
                status = row["status"]
                flags = widget_flags(row, title)
                counts[status] += 1
                counts.update(flags)
                summary = " · ".join(
                    key + (" yes" if value else " no") for key, value in flags.items()
                )
                records.append(
                    record(
                        "widgets",
                        f"{pkg} · {name}",
                        f"{title} · {status} · {summary}",
                        {"status": status, **flags, "sha256": digest(raw)},
                    )
                )
            columns[title] = {
                key: ratio(counts[key], len(targets))
                for key in (
                    *WIDGET_STATUSES,
                    "trust prompt",
                    "cancel preserved inputs",
                    "confirmed",
                    "exact match",
                    "semantic match",
                )
            }
            columns[title]["incomplete previews among results"] = ratio(
                counts["incomplete preview"], counts["result"]
            )
    return (
        "<p>Direct installed targets in Flutter windows and Chromium. Each column "
        "counts frozen calls separately from session probes and reviewed wrappers. "
        "A trust prompt, preserved inputs after Cancel and confirmation are separate "
        "observations. A result view can contain an incomplete preview. Exact and "
        "semantic scores use all calls, including those without results.</p>"
        + table("Package widgets", columns)
        + "".join(records)
    )


def generate(args):
    sources = {}

    def read(label, path):
        raw = Path(path).read_bytes()
        data = json.loads(raw)
        sources[label] = {
            "sha256": digest(raw),
            **{
                k: data[k]
                for k in (
                    "python",
                    "platform",
                    "cli_sha256",
                    "hug_records",
                    "manifest_sha256",
                    "packages",
                    "untested_direct",
                    "corrected_expectation",
                    "frozen_sha256",
                )
                if k in data
            },
        }
        return data

    manifest = read("Frozen targets", args.manifest)
    before = read("Initial probe", args.before) if args.before else None

    def load(kind):
        runs = {}
        for label, path in getattr(args, kind, []):
            key = kind + " · " + label
            if key in sources or label in ("arguments", "Initial exit codes"):
                raise ValueError(f"Repeated label {key}")
            data = read(key, path)
            if (
                kind in ("matrix", "transport", "generated")
                and data["manifest_sha256"] != sources["Frozen targets"]["sha256"]
            ):
                raise ValueError(f"Wrong manifest for {key}")
            runs[label] = data
        return runs

    matrices, probes = load("matrix"), load("transport")
    if matrices.keys() & probes.keys():
        raise ValueError("Use distinct matrix and transport labels")
    libraries = load("stdlib")
    modules, execution = standard(libraries)
    rendered = load("rendered")
    if len({r["frozen_sha256"] for r in rendered.values()}) != 1:
        raise ValueError("Rendered suites differ")
    clients = {
        label + " · " + client: data[client]["rows"]
        for label, data in rendered.items()
        for client in ("native", "web")
    }
    overview = []
    for name, run in matrices.items():
        counts = run["counts"]
        overview.append(f"{show(name)} {ratio(counts['cli'], len(run['rows']))}")
    highlights = "<strong>Direct CLI results</strong> · " + " → ".join(overview)
    forms = [
        f"{show(name)} {run['totals']['with_stubs'].get('enabled_forms', 0):,}"
        for name, run in libraries.items()
        if run["forms_measured"]
    ]
    if forms:
        highlights += (
            "<br><strong>Enabled stdlib forms with stubs</strong> · "
            + " → ".join(forms)
        )
    sections = {
        "packages": ("External packages", packages(manifest, matrices, probes, before)),
        "modules": ("Standard library", modules),
        "execution": (
            "Python execution",
            "<p>Reviewed examples only. Each module needs one passing case to count. Disabled calls remain in the total.</p>"
            + execution,
        ),
        "rendered": (
            "Rendered Flutter journeys",
            "<p>Separate native window and web browser runs. Dotted module names count separately. See provenance for corrected expectations.</p>"
            + journeys(clients, True),
        ),
    }
    if drafts := load("generated"):
        sections["generated"] = (
            "Generated applications",
            generated_outcomes(manifest, drafts),
        )
    widget_runs = getattr(args, "widgets", [])
    if widget_runs:
        sections["widgets"] = (
            "Rendered package widgets",
            widgets(widget_runs, manifest, sources),
        )
    sections["sources"] = (
        "Provenance",
        "<p>SHA-256 of each supplied file and available environment metadata. Labels are supplied by the operator. A missing build identifier cannot be inferred from the label.</p>"
        + evidence(sources),
    )
    links = "".join(
        f'<a href="#{key}">{title}</a>' for key, (title, _) in sections.items()
    )
    options = "".join(
        f'<option value="{key}">{title}</option>'
        for key, (title, _) in sections.items()
        if key != "sources"
    )
    body = "".join(
        f'<section id="{key}"><h2>{title}</h2>{content}<p><a href="#top">Back to search</a></p></section>'
        for key, (title, content) in sections.items()
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{policy_hash(STYLE)}'; script-src 'sha256-{policy_hash(SCRIPT)}'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hug 3 · Compatibility report</title><style>{STYLE}</style>
<header id="top"><small>HUG 3 / OFFLINE BENCHMARK</small>
<h1>Compatibility report</h1>
<p>{highlights}</p>
<p>Read each series from left to right in supplied order. Builds and test suites vary by section.
No combined pass rate. Search filters individual records, leaving all totals unchanged.</p>
<div class="tools" hidden><label for="q">Search records</label>
<input id="q" type="search" placeholder="Module, target, reason…">
<select aria-label="Evidence group"><option value="">All evidence</option>{options}</select>
<button>Clear</button><button id="jump">First match</button><output aria-live="polite"></output></div>
<p>Use the links to reach matching records. Expand a row for receipt details.</p>
<nav>{links}</nav></header><main>{body}</main><script>{SCRIPT}</script></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--before")
    for kind in ("matrix", "transport", "stdlib", "rendered", "generated"):
        parser.add_argument(
            "--" + kind,
            action="append",
            nargs=2,
            metavar=("LABEL", "JSON"),
            default=[],
            required=kind not in ("transport", "generated"),
        )
    parser.add_argument(
        "--widgets",
        action="append",
        nargs=2,
        metavar=("LABEL", "DIRECTORY"),
        default=[],
        help="Read paired external-native and external-web receipts",
    )
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        page = generate(args)
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.error(str(error))
    args.output.write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()

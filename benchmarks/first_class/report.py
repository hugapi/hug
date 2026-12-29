"""An offline view of the same evidence as report.json."""

import json
import math
import re
from html import escape
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
STACKS = {"native": "Hug", "reference": "FastAPI + Typer"}
MEASURES = {
    "help_ms": "Shipping help · ms",
    "installed_ms": "Installed inventory users list -r reader · ms",
    "quote_ms": "Shipping result · ms",
    "ready_ms": "HTTP address announced · ms",
    "first_ms": "First greeting from launch · ms",
    "latency_ms": "Warm greeting · ms",
    "requests_per_second": "Warm greetings/s",
    "rss_bytes": "Server tree RSS · MiB",
}


def summary(samples):
    metrics = {}
    for key in MEASURES:
        metrics[key] = {}
        for stack in STACKS:
            values = [pair[stack][key] for pair in samples]
            if key == "latency_ms":
                values = [value for batch in values for value in batch]
            if values:
                metrics[key][stack] = {
                    "n": len(values),
                    "median": median(values),
                    "p95": sorted(values)[math.ceil(len(values) * 0.95) - 1]
                    if len(values) >= 100
                    else None,
                }
    return metrics


SERVERS = {
    "native": "Hug dev · watcher",
    "reference": "Uvicorn · asyncio + h11 · no reload",
    "fast": "Uvicorn · uvloop + httptools · no reload",
}


def load_summary(result):
    summary = {}
    for level, rounds in result["load"].items():
        summary[level] = {}
        for mode in result["install"]:
            batches = [r[mode] for r in rounds if mode in r]
            if not batches:
                continue
            connections = [s for batch in batches for s in batch["latency_ms"]]
            latencies = sorted(ms for s in connections for ms in s["200"])
            n = len(latencies)
            rejected = sum(len(s["503"]) for s in connections)
            summary[level][mode] = {
                "rounds": len(batches),
                "successes": n,
                "rejected": rejected,
                "median_requests_per_second": median(
                    b["requests_per_second"] for b in batches
                ),
                "median_ms": median(latencies) if n else None,
                "p95_ms": latencies[math.ceil(n * 0.95) - 1] if n >= 100 else None,
            }
    return summary


def load_table(result):
    rows = []
    for level, modes in result["load_summary"].items():
        for mode, stats in modes.items():
            good, busy = stats["successes"], stats["rejected"]
            latency = " / ".join(
                f"{stats[key]:.3f}" if stats[key] is not None else "—"
                for key in ("median_ms", "p95_ms")
            )
            rows.append(f"""<tr><th>{SERVERS[mode]}</th><td>{level}</td><td>{stats["rounds"]}</td>
                <td>{good:,}</td><td class="{"failed" if busy else ""}">{busy:,} ({busy / (good + busy):.2%})</td>
                <td>{stats["median_requests_per_second"]:,.0f}</td><td>{latency}</td></tr>""")
    fast = (
        ""
        if "fast" in result["install"]
        else "<p>Optional Uvicorn uvloop + httptools run omitted. Use --fast to include it.</p>"
    )
    return f"""<p>One worker. Each round uses a fresh server and {result["load_seconds"]} seconds of closed-loop traffic
    after priming each socket. One asyncio client process checks status, media type and exact JSON.
    Only HTTP 200 greetings contribute to the median rate and pooled latency. HTTP 503 responses count
    as rejections, with no retries. Compare rejection rates alongside latency.</p>
    <div class="scroll"><table><thead><tr><th>Server</th><th>Connections</th><th>Rounds</th><th>200</th>
    <th>503</th><th>200/s</th><th>Median / p95 ms</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
    {fast}<p>Server order rotates each round. Client overhead and scheduling on this shared host can limit rates.</p>"""


def timing_table(result):
    pairs = len(result["samples"])
    if pairs != result["launches"]:
        return f"<p>Incomplete run. Only {pairs} of {result['launches']} pairs finished. See failures.</p>"
    rows = []
    for key, name in MEASURES.items():
        cells = []
        for stack in STACKS:
            stats = result["summary"][key][stack]
            unit = 2**20 if key == "rss_bytes" else 1
            value = f"{stats['median'] / unit:,.3f}"
            if stats["p95"] is not None:
                value += f" / {stats['p95'] / unit:,.3f}"
            cells.append(f"<td>{value}</td>")
        rows.append(f"<tr><th>{name}</th>{''.join(cells)}</tr>")
    return f"""
    <p>{pairs} alternating launch pairs, {result["requests"]} warm requests per launch.
    Median / p95 where at least 100 samples are available.
    {"Short diagnostic run." if pairs < 100 else ""}</p>
    <div class="scroll"><table><thead><tr><th>Observed workload</th><th>Hug</th><th>FastAPI + Typer</th></tr></thead>
    <tbody>{"".join(rows)}</tbody></table></div>
    <p>One application worker per stack. Hug dev watches files. Uvicorn uses asyncio and h11 without reload.
    Warm filesystem, fresh processes. Server announcement can precede readiness.
    First result includes launch. Warm latency includes JSON checking and pools all requests.
    Rates use one sequential loopback connection. These are client-observed rates, not capacity estimates.
    RSS sums the server and children after the batch, including shared pages more than once.</p>"""


def detail(title, value):
    return f"<details><summary>{escape(title)}</summary><pre>{escape(value)}</pre></details>"


def card(name, stack, record):
    outcome = record["outcome"]
    evidence = "\n".join(record["observations"] + [record.get("error", "")])
    return f"""<div><h3>{STACKS[stack]} <span class="{outcome}">{outcome}</span></h3>
    <small>{record["lines"]} nonblank lines · {record["bytes"]} bytes · {record["decorators"]} route/command decorators</small>
    <pre>{escape(evidence)}</pre>
    {detail("Application source", (ROOT / stack / (name + ".py")).read_text())}</div>"""


def footprint(result, stack):
    installed = result["install"][stack]
    packages = installed["packages"]
    extras = installed["testing_only"]
    size = sum(p["bytes"] for name, p in packages.items() if name not in extras)
    tests = sum(packages[name]["bytes"] for name in extras)
    label = "FastAPI + Typer with fast Uvicorn" if stack == "fast" else STACKS[stack]
    return f"""<div><h3>{label}</h3>
    <p>{len(packages) - len(extras)} runtime packages · {size / 2**20:.2f} MiB<br>
    {len(extras)} additional test packages · {tests / 2**20:.2f} MiB</p>
    {detail("Versions and bytes", json.dumps(installed, indent=2, sort_keys=True))}</div>"""


def migration_table(result):
    rows = []
    for label, probes in result["migration"].items():
        cells = []
        for stack in STACKS:
            outcome = probes[stack]
            if outcome == "pass":
                cells.append('<td class="pass">pass</td>')
            else:
                cells.append(
                    f'<td class="failed">{detail("Failed · diagnostic", outcome)}</td>'
                )
        rows.append(f"<tr><th>{escape(label)}</th>{''.join(cells)}</tr>")
    return f"""<p>Separate porting checks, outside the ten frozen cases. A failure identifies a difference
    in this exact example. Other configuration or adapters may support it.</p>
    <div class="scroll"><table><thead><tr><th>Probe</th><th>Hug</th><th>FastAPI + Typer</th></tr></thead>
    <tbody>{"".join(rows)}</tbody></table></div>"""


def render(result):
    outcomes = re.split(
        r"^\d+\. ", (ROOT / "frozen.md").read_text(), flags=re.MULTILINE
    )[1:]
    cards = []
    for i, ((name, records), goal) in enumerate(
        zip(result["cases"].items(), outcomes, strict=True), 1
    ):
        columns = "".join(card(name, stack, records[stack]) for stack in STACKS)
        cards.append(
            f'<article><h2>{i:02} · {escape(name)}</h2><p>{escape(goal.strip())}</p><div class="pair">{columns}</div></article>'
        )
    failures = result["failures"]
    verdict = (
        escape(" · ".join(failures))
        if failures
        else "Both stacks passed the frozen outcomes and follow-up checks."
    )
    gaps = sum(row["native"] != "pass" for row in result["migration"].values())
    overload = result["load_summary"]["64"].get("native")
    warning = ""
    if overload and overload["rejected"]:
        busy = overload["rejected"]
        fraction = busy / (busy + overload["successes"])
        warning = f'<p class="failed">At 64 connections Hug rejected {fraction:.2%} of requests with HTTP 503. Latency below covers successful requests only.</p>'
    probes = []
    for stack, label in STACKS.items():
        values = {
            key: result[key][stack]
            for key in ("docs", "client", "runner", "installed_cli", "change")
        }
        edit = result["resource_change"][stack]
        changes = detail(
            "Resource change diff", edit.get("diff", edit.get("error", ""))
        )
        if "checks" in edit:
            changes = (
                f"<p>{escape(edit['checks'])} · +{edit['added']} / −{edit['removed']} lines</p>"
                + changes
            )
        probes.append(
            f"<div><h3>{label}</h3><pre>{escape(json.dumps(values, indent=2, ensure_ascii=False))}</pre>{changes}</div>"
        )
    host = result["host"]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Hug and FastAPI + Typer · ten applications</title>
    <style>
    body{{font:1rem/1.5 system-ui;background:#f6f6f0;color:#142b34;margin:auto;max-width:70rem;padding:3vw}}
    h1,h2,h3{{line-height:1.2}} h1{{font-size:clamp(2rem,5vw,3.5rem);max-width:22ch}}
    article,section{{padding:1rem 1.5rem;margin:1rem 0;background:white;border:1px solid #ccd4ce;border-radius:.6rem}}
    .pair{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,24rem),1fr));gap:1.5rem}}
    .pair>div{{min-width:0}}.pass{{color:#006144}}.failed{{color:#a52a1b}}
    summary{{cursor:pointer;color:#135a81}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.88rem}}
    input{{font:inherit;width:100%;padding:.6rem;box-sizing:border-box}}.scroll{{overflow:auto}}
    table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
    td,th{{text-align:right;padding:.5rem;border-bottom:1px solid #ccd4ce}}th:first-child{{text-align:left}}
    </style><main><header>HUG 3 / COMPARISON · {escape(result["utc"][:10])}</header>
    <h1>Ten applications on two Python stacks</h1>
    <p class="{"failed" if failures else "pass"}">{verdict}</p>
    {warning}
    <p><a href="#migration">{gaps} of {len(result["migration"])} separate Hug migration probes failed</a> ·
    <a href="#query">Search the ten applications</a> · <a href="#reproduce">Reproduce</a></p>
    <p>Wheel source {escape(result["revision"][:12])} · Python {escape(result["install"]["native"]["python"])} · {escape(host["cpu"])} · {escape(host["os"])} {escape(host["arch"])}</p>
    <label for="sections">Search measurements, migration probes, versions and changes</label>
    <input id="sections" type="search" placeholder="Try 503, lifespan, author or Uvicorn">
    <output aria-live="polite" id="matches"></output>
    <section><h2>Warm greetings under load</h2>{load_table(result)}</section>
    <section><h2>Launch and sequential loopback measurements</h2>{timing_table(result)}</section>
    <section><h2>Installed footprint</h2><p>Files attributed to distributions across the full suite, excluding bytecode and Python itself. Both include idna.</p>
    <div class="pair">{"".join(footprint(result, s) for s in result["install"])}</div></section>
    <section id="migration"><h2>Migration differences</h2>{migration_table(result)}</section>
    <section><h2>Documentation, testing and two changes</h2>
    <p>Required query in the greeting schema, in-process CRUD and CLI checks, and raising the double limit from 10 to 12.
    A second change requires author on nested create and replace, then returns both title and author.
    The edit count measures source changes. No developer time was estimated.</p><div class="pair">{"".join(probes)}</div>
    <h3>Interpretation</h3><p>The double example shows the difference in sharing validation.
    Hug attaches one bound to the callable. FastAPI and Typer share a constant with separate parameter declarations.
    The checks cover CLI, HTTP and direct Python. They cannot establish behavior on other interfaces or parity of error wording.</p></section>
    <h2>Frozen cases</h2><label for="query">Filter by outcome, diagnostic or source</label>
    <input id="query" type="search" placeholder="Try SQLite, failed or -r"><output aria-live="polite" id="count"></output>
    {"".join(cards)}
    <section id="reproduce"><h2>Reproduce and inspect</h2>
    {detail("Instructions and sources", (ROOT / "README.md").read_text())}
    {detail("Raw JSON", json.dumps(result, ensure_ascii=False))}</section></main>
    <script>
    const query=document.querySelector('#query'), cards=document.querySelectorAll('article');
    function filter() {{
      let visible=0;
      for (const card of cards) {{
        card.hidden=!card.textContent.toLowerCase().includes(query.value.trim().toLowerCase());
        if (!card.hidden) visible++;
      }}
      document.querySelector('#count').textContent=visible+' of '+cards.length+' cases';
    }}
    query.addEventListener('input',filter); filter();
    </script>
    <script>
    const sections=document.querySelectorAll('section:not(#reproduce)'), search=document.querySelector('#sections');
    function filterSections() {{
      const term=search.value.trim().toLowerCase();
      let matches=0;
      for (const section of sections) {{
        section.hidden=!section.textContent.toLowerCase().includes(term);
        if (!section.hidden) matches++;
      }}
      document.querySelector('#matches').textContent=matches+' of '+sections.length+' sections';
    }}
    search.addEventListener('input',filterSections); filterSections();
    document.querySelector('a[href="#migration"]').addEventListener('click',()=>{{
      search.value=''; filterSections();
    }});
    </script></html>"""


def write(result, directory):
    result["summary"] = summary(result["samples"])
    result["load_summary"] = load_summary(result)
    (directory / "report.json").write_text(
        json.dumps(result, ensure_ascii=False) + "\n"
    )
    (directory / "index.html").write_text(render(result))

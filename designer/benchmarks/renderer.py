"""Compare local parsing, fetching and applying inert previews in fresh browser processes."""

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from browser import VIEWPORT, project
from pss import PROC, chromium_role, identity, memory
from session import sampler, wheel_hash
from startup import HUG, NAME, api, fingerprint, generate, server

SETUP = """
({token, fixture}) => {
  const frame=document.querySelector("#preview");
  const paint=async html=>{
    await new Promise(done=>{frame.onload=done;frame.srcdoc=html;});
    const doc=frame.contentDocument;
    if(!doc.body.offsetHeight || doc.querySelector("form,script,button:enabled"))
      throw new Error("Unexpected preview");
    return doc.querySelectorAll(".preview-fields [name]").length;
  };
  window.replay=async ({fetching,painting,cycles})=>{
    let count=0;
    for(let i=0;i<cycles;i++){
      for(const item of fixture){
        let text=item.text;
        if(fetching){
          const result=await fetch("/api",{
            method:"POST",headers:{"Content-Type":"application/json","X-GuiBuilder":token},
            body:item.request
          });
          if(!result.ok)throw new Error("Request failed");
          text=await result.text();
        }
        const {html}=JSON.parse(text);
        if(html!==item.html)throw new Error("The inert response changed.");
        if(painting && (await paint(html))!==item.fields)
          throw new Error("The visible field count changed.");
        count++;
      }
    }
    return {count,entries:performance.getEntriesByType("resource").length,history:history.length};
  };
  return paint(fixture.at(-1).html);
}"""


def templates(url):
    targets = api(url, "project")["targets"]

    def index(name):
        (target,) = [i for i, t in enumerate(targets) if t["name"] == name]
        return target

    shipping = index(NAME)
    short = index("short_quote")
    revision = api(url, "open", target=shipping)["revision"]
    fixture = []
    for op, parameters in [
        *[
            ("preview", {"target": shipping, "revision": revision, "overrides": change})
            for change in ({"fields": {"weight": {"label": "Weight (kg)"}}}, {}) * 2
        ],
        ("open", {"target": short}),
        ("open", {"target": shipping}),
    ]:
        result = api(url, op, **parameters)
        html = result["html"]
        fixture.append(
            {
                "request": json.dumps({"op": op, **parameters}),
                "text": json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                "html": html,
                "fields": 1 if parameters["target"] == short else 200,
            }
        )
    return fixture


def renderer(cdp):
    (pid,) = [
        i["id"]
        for i in cdp.send("SystemInfo.getProcessInfo")["processInfo"]
        if i["type"] == "renderer"
    ]
    proc = PROC / str(pid)
    ancestor = proc
    chain = {}
    while ancestor != PROC / str(os.getpid()):
        if ancestor in chain:
            raise ValueError("Invalid process ancestry")
        chain[ancestor] = identity(ancestor)
        ancestor = PROC / str(chain[ancestor][0])
    if chromium_role(proc) != "renderer":
        raise ValueError("Unexpected process")
    counts = memory(proc)
    if any(identity(p) != before for p, before in chain.items()):
        raise ValueError("Trial process changed")
    return counts


def compare(browser, url, fixture, mode, args):
    errors = []
    origin = "http://" + url.netloc

    def watch(request):
        if request.url not in (origin + "/editor.css", origin + "/api"):
            errors.append("unexpected request")
        if request.method == "POST":
            sent[0] += 1

    sent = [0]
    with browser.new_context(viewport=VIEWPORT) as context:
        context.on("request", watch)
        page = context.new_page()
        page.on("pageerror", lambda _: errors.append("page error"))
        page.goto(origin + "/editor.css")
        page.set_content(
            '<!doctype html><iframe id="preview" sandbox="allow-same-origin"></iframe>'
        )
        count = page.evaluate(SETUP, {"token": url.fragment, "fixture": fixture})
        if count != 200:
            raise ValueError(f"Expected 200 fields and got {count}")
        sample = sampler(page)
        cdp = browser.new_browser_cdp_session()
        snapshots = []
        options = {
            "fetching": "fetch" in mode,
            "painting": "paint" in mode,
            "cycles": 5,
        }
        if args.network_mib:
            probe = context.new_cdp_session(page)
            probe.send(
                "Network.enable", {"maxTotalBufferSize": args.network_mib * 1024**2}
            )
        for i in range(args.blocks + 1):
            work = page.evaluate("o=>window.replay(o)", options)
            if (
                errors
                or work["count"] != 30
                or sent[0] != int(options["fetching"]) * 30 * (i + 1)
            ):
                raise ValueError("Wrong replay workload")
            state = sample(
                "post", i, collect=args.collect == "all" or i in (0, args.blocks)
            )
            snapshots.append({"renderer": renderer(cdp), "snapshot": state, **work})
        result = {"mode": mode, "samples": snapshots, "posts": sent[0]}
        if args.network_mib:
            probe.send("Network.disable")
            probe.detach()
            state = sample("detached", args.blocks, collect=True)
            result["detached"] = {"renderer": renderer(cdp), "snapshot": state}
        cdp.detach()
        return result


def main(args):
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        root = Path(folder)
        source = root / generate(root, 100)
        source.write_bytes(project(200)[0])
        other = min(p for p in root.rglob("*.py") if p != source)
        other.write_bytes(
            b'open("imported", "w").close()\ndef short_quote(units: int): return units\n'
        )
        before = fingerprint(root)
        with server(
            root, HUG, "design", ".", "--no-open", python=sys.executable
        ) as url:
            fixture = templates(url)
            modes = args.modes
            for repeat in range(args.repeats):
                for mode in modes if repeat % 2 == 0 else reversed(modes):
                    with pw.chromium.launch() as browser:
                        if repeat == 0 and mode == modes[0]:
                            print(
                                json.dumps(
                                    {
                                        "options": vars(args),
                                        "affinity": sorted(os.sched_getaffinity(0)),
                                        "tree": before,
                                        "python": platform.python_version(),
                                        "playwright": version("playwright"),
                                        "chromium": browser.version,
                                        "fixture_bytes": sum(
                                            len(f["text"].encode()) for f in fixture
                                        ),
                                        "driver": hashlib.sha256(
                                            Path(__file__).read_bytes()
                                        ).hexdigest(),
                                        "wheels": {
                                            pkg: wheel_hash(pkg)
                                            for pkg in ("hug", "hug-designer")
                                        },
                                    }
                                ),
                                flush=True,
                            )
                        result = compare(browser, url, fixture, mode, args)
                        if fingerprint(root) != before:
                            raise ValueError("Project changed")
                        print(json.dumps({"repeat": repeat, **result}), flush=True)
    print(json.dumps({"complete": True}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", type=int, default=1)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--collect", choices=("all", "boundary"), default="all")
    parser.add_argument(
        "--network-mib",
        type=int,
        default=0,
        help="Add another Chromium Network observer with this response-buffer limit in MiB.",
    )
    modes = ["parse", "fetch", "paint", "fetch+paint"]
    parser.add_argument("--modes", nargs="+", choices=modes, default=modes)
    args = parser.parse_args()
    if (
        min(args.blocks, args.repeats) < 1
        or args.network_mib < 0
        or len(set(args.modes)) != len(args.modes)
    ):
        parser.error(
            "Use positive counts, a nonnegative buffer size and distinct modes."
        )
    try:
        main(args)
    except Error as error:
        raise SystemExit(f"Browser check failed ({type(error).__name__})") from None

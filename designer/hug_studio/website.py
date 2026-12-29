"""Local website workspace. Only explicit export may execute saved Python."""

import argparse
import ast
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from hug._site_plan import entry, local, plan


def model(path):
    if path.is_symlink():
        raise ValueError("Reopen a real file")
    source = path.read_bytes()
    rows = plan(path)
    literals = {}
    lines = source.splitlines(keepends=True)
    for fn in ast.parse(source).body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        for row in rows:
            if row["function"] != fn.name or row["reason"]:
                continue
            for call in ast.walk(fn):
                if (
                    not isinstance(call, ast.Call)
                    or ast.unparse(call.func) not in ("hug.heading", "hug.text")
                    or not call.args
                ):
                    continue
                arg = call.args[0]
                if (
                    not isinstance(arg, ast.Constant)
                    or type(arg.value) is not str
                    or arg.lineno != arg.end_lineno
                ):
                    continue
                start = sum(map(len, lines[: arg.lineno - 1]))
                key = str(start + arg.col_offset)
                literals[key] = start + arg.end_col_offset
                row.setdefault("fields", []).append(
                    {"key": key, "kind": call.func.attr, "text": arg.value}
                )
    return (
        {"rows": rows, "revision": hashlib.sha256(source).hexdigest()},
        source,
        literals,
    )


def action(file, data):
    state, raw, slots = model(file)
    op = data["op"]
    if op == "open":
        return state
    if state["revision"] != data["revision"]:
        raise ValueError("Source changed. Reopen before saving or exporting.")
    if op == "export":
        if data.get("trusted") is not True or data["mode"] not in ("static", "hybrid"):
            raise ValueError("Confirm trust in the saved project first.")
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-m",
                "hug._website",
                "build",
                str(file),
                "--" + data["mode"],
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode:
            raise ValueError(result.stderr[-1500:])
        return {**state, "message": result.stdout[-500:]}
    if op != "save":
        raise ValueError("Unknown edit")
    candidate = raw
    for key, value in sorted(
        data["changes"].items(), key=lambda item: int(item[0]), reverse=True
    ):
        if key not in slots or type(value) is not str:
            raise ValueError("Choose an editable text block")
        candidate = (
            candidate[: int(key)] + repr(value).encode() + candidate[slots[key] :]
        )
    if data.get("path"):
        path = local(data["path"])
        if any(row["path"] == path for row in state["rows"]):
            raise ValueError("Choose an unused page URL")
        if not any(
            isinstance(node, ast.Import)
            and any(a.name == "hug" and not a.asname for a in node.names)
            for node in ast.parse(raw).body
        ):
            raise ValueError("Add import hug before creating a page")
        name = "page_" + hashlib.sha256(path.encode()).hexdigest()[:10]
        if name.encode() in raw:
            raise ValueError("Page function already exists")
        candidate += f"\n\n@hug.page({path!r})\ndef {name}():\n    return hug.heading({data['heading']!r})\n".encode()
    ast.parse(candidate)
    with tempfile.TemporaryDirectory(dir=file.parent) as tmp:
        new = Path(tmp) / file.name
        new.write_bytes(candidate)
        new.chmod(file.stat().st_mode & 0o777)
        if file.is_symlink() or file.read_bytes() != raw:
            raise ValueError("Source changed during save")
        os.replace(new, file)
    return {**model(file)[0], "message": "Saved. Preview reflects the source on disk."}


UI = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
<title>Websites · Hug Studio</title>
<style>body{font:1rem/1.5 system-ui;color:#163d36;background:#f6f6ee;max-width:70rem;margin:auto;padding:4vw}main{display:grid;grid-template-columns:1fr 1fr;gap:2rem}section,aside{background:white;padding:1.5rem;border-radius:1rem;min-width:0;overflow-wrap:anywhere}label{display:block;margin:.8rem 0}input,select,button{font:inherit;max-width:100%;box-sizing:border-box;padding:.55rem;border:1px solid #679388;border-radius:.4rem}button{background:#135949;color:white}button:disabled{opacity:.55}output{display:block;white-space:pre-wrap;margin:1em 0} @media(max-width:650px){main{display:block}}</style>
<h1>Hug Studio / Websites</h1><main><section><h2>Pages</h2><div id=pages></div>
<h3>New page</h3><label>URL <input id=path placeholder="/about"></label><label>Heading <input id=heading></label>
<button id=save>Save changes</button> <button id=reopen>Reopen</button></section>
<aside><h2>Inert preview</h2><p>Literal text only. Templates, scripts and handlers stay off.</p><div id=preview></div></aside></main>
<h2>Export saved website</h2><label>Format <select id=mode><option>static</option><option>hybrid</option></select></label>
<label><input id=trust type=checkbox> I trust this project. Export runs its Python and replaces its generated dist folder.</label>
<button id=build disabled>Export</button><output aria-live=polite></output>
<script>
const $=id=>document.getElementById(id),statusBox=document.querySelector('output');
let revision, changes={};
function add(parent,tag,text){let el=document.createElement(tag);el.textContent=text;parent.append(el);return el}
function lock(){ $('trust').checked=false;$('build').disabled=true }
function dirty(){return Object.keys(changes).length||$('path').value||$('heading').value}
document.oninput=e=>{if(e.target!==$('trust'))lock();$('build').disabled=!!dirty()||!$('trust').checked};
async function run(op){
 const body={op,revision,changes,path:$('path').value,heading:$('heading').value,mode:$('mode').value,trusted:$('trust').checked};
 lock();statusBox.textContent='Working…';
 const response=await fetch(location.pathname,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 const data=await response.json();
 if(data.error){statusBox.textContent=data.error;return}
 revision=data.revision;changes={};$('path').value=$('heading').value='';
 $('pages').replaceChildren();$('preview').replaceChildren();
 for(const row of data.rows){
 add($('pages'),'h3',row.path+' · '+row.mode);add($('pages'),'p',row.reason||row.function);
 add($('preview'),'small',row.path);
 for(const field of row.fields||[]){
 const label=add($('pages'),'label',field.kind+' '),input=add(label,'input','');input.value=field.text;
 const copy=add($('preview'),field.kind==='heading'?'h2':'p',field.text);
 input.oninput=()=>{changes[field.key]=input.value;copy.textContent=input.value}
 }}
 statusBox.textContent=data.message||'Opened without running Python from this project.';
}
$('save').onclick=()=>run('save');$('reopen').onclick=()=>run('open');$('build').onclick=()=>run('export');run('open')
</script></html>"""


class Studio(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != self.server.token or self.headers.get_all("Host") != [
            self.server.host
        ]:
            return self.send_error(404)
        mime = "text/html"
        payload = UI
        if self.command == "POST":
            if (
                self.headers.get_all("Origin") != ["http://" + self.server.host]
                or self.headers.get("Content-Type") != "application/json"
            ):
                return self.send_error(403)
            mime = "application/json"
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 1000000:
                    raise ValueError("Edit too large")
                payload = json.dumps(
                    action(self.server.file, json.loads(self.rfile.read(size)))
                )
            except (
                KeyError,
                TypeError,
                ValueError,
                OSError,
                SyntaxError,
                subprocess.TimeoutExpired,
            ) as exc:
                payload = json.dumps({"error": str(exc)})
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(payload.encode())

    do_POST = do_GET


def main():
    parser = argparse.ArgumentParser(prog="hug design")
    parser.add_argument("action")
    parser.add_argument("--site", action="store_true")
    parser.add_argument("target")
    args = parser.parse_args()
    with HTTPServer(("127.0.0.1", 0), Studio) as server:
        server.file = entry(args.target)
        server.host = f"127.0.0.1:{server.server_port}"
        server.token = "/" + secrets.token_urlsafe(32)
        print("http://" + server.host + server.token, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

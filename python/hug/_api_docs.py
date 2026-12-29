"""Self-contained documentation for the application's own OpenAPI snapshot."""

import json


def render(document, schema_url, interactive):
    # Keep user text inert even when a description contains </script>.
    data = json.dumps([document, schema_url, interactive], allow_nan=False)
    return _PAGE.replace("HUG_DOCUMENT", json.dumps(data).replace("<", r"\u003c"))


_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>API reference</title>
<style>
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui;color:#152c36;background:#f5f8f8}
main{margin:auto;max-width:62rem;padding:clamp(1rem,4vw,3rem);overflow-wrap:anywhere}
header{display:flex;align-items:center;justify-content:space-between;gap:1rem;flex-wrap:wrap}
h1{font-size:2rem;letter-spacing:-.04em;margin:.4rem 0}h2{font-size:1rem;margin:1.4rem 0 .4rem}
a,b{color:#006256}small{display:block;color:#415965}code,pre,textarea{font:14px/1.55 monospace}
details{border:1px solid #c8d7d9;background:white;border-radius:.65rem;margin:.7rem 0}
summary{padding:1rem;cursor:pointer}summary b{display:inline-block;min-width:5.5rem}
dt{font-weight:600}dd{margin:0 0 .8rem;color:#415965}h3{font-size:1rem}
summary small{display:inline;margin-left:.75rem}section{padding:0 1rem 1rem}
input,textarea,button{font:inherit;border:1px solid #81989c;border-radius:.4rem;padding:.6rem .8rem}
input,textarea{width:100%;margin:.3rem 0 .7rem;color:inherit}textarea{font-family:monospace}
button{cursor:pointer;background:#006256;color:white;font-weight:600}button:disabled{opacity:.6}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#eef4f5;padding:.8rem;border-radius:.4rem}
[role=status]:empty{display:none}:focus-visible{outline:3px solid #bb5900;outline-offset:2px}
</style></head><body><main><header></header>
<p id="intro"></p><label>Filter operations<input type="search" placeholder="Method, path, tag or name"></label>
<small id="count" aria-live="polite"></small><div id="operations"></div>
<noscript>Enable JavaScript to explore this local API.</noscript></main>
<script nonce="HUG_SCRIPT_NONCE">
"use strict";
const [spec, schemaUrl, interactive] = JSON.parse(HUG_DOCUMENT);
const select = name => document.querySelector(name);
const pretty = value => JSON.stringify(value, null, 2);
function add(parent, tag, text) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
}
document.title = spec.info.title + " · API reference";
const head = select("header");
add(head, "h1", spec.info.title);
add(head, "small", spec.info.version);
if (schemaUrl) add(head, "a", "OpenAPI 3.1 JSON").href = schemaUrl;
select("#intro").textContent = interactive ?
    "Examples are editable. Send request calls this server with your browser session and can change data." :
    "Read-only reference. Expand an operation to see its inputs, examples and responses.";
function sample(s) {
    if (s.default !== undefined) return s.default;
    if (s.enum) return s.enum[0];
    const type = Array.isArray(s.type) ? s.type[0] : s.type;
    if (type === "object") return Object.fromEntries((s.required || []).map(k => [k, sample(s.properties[k])]));
    if (type === "array") return [sample(s.items)];
    if (type === "boolean") return false;
    if (type === "number" || type === "integer") return s.minimum ?? 1;
    return ({date:"2026-01-01",email:"user@example.org"})[s.format] || "example";
}
function example(item) {
    const first = Object.values(item.examples || {})[0];
    return first ? first.value : sample(item.schema);
}
const quote = text => "'" + text.replaceAll("'", "'\\''") + "'";
function reference(panel, op) {
    const auth = Object.keys(op.security?.[0] || {});
    if (auth.length) add(panel,"p","Authentication · " + auth.join(" and "));
    if (op.parameters?.length || op.requestBody) {
        add(panel,"h3","Inputs");
        const fields = add(panel,"dl");
        function describe(name, location, schema, required) {
            add(fields,"dt",name);
            const labels = [location, schema.type, required ? "required" : "optional"];
            if (schema.default !== undefined) labels.push("default " + JSON.stringify(schema.default));
            if (schema.minimum !== undefined) labels.push("minimum " + schema.minimum);
            if (schema.maximum !== undefined) labels.push("maximum " + schema.maximum);
            if (schema.enum) labels.push(schema.enum.join(" / "));
            add(fields,"dd",labels.join(" · "));
        }
        for (const p of op.parameters || []) describe(p.name,p.in,p.schema,p.required);
        if (op.requestBody) {
            const media = op.requestBody.content["application/json"];
            if (!media.schema.properties || Array.isArray(media.schema.type))
                describe("Body","JSON",media.schema,op.requestBody.required);
            for (const [name, schema] of Object.entries(media.schema.properties || {}))
                describe(name,"JSON",schema,media.schema.required.includes(name));
            add(panel,"h3","Example body");
            add(panel,"pre",pretty(example(media)));
        }
    }
    add(panel,"h3","Responses");
    const responses = add(panel,"dl");
    for (const [code,r] of Object.entries(op.responses)) {
        add(responses,"dt",code + " · " + r.description);
        for (const [type, value] of Object.entries(r.content || {})) {
            const fields = Object.keys(value.schema.properties || {});
            add(responses,"dd",[type, ...fields].join(" · "));
        }
    }
}
function controls(panel, path, method, op) {
    const inputs = [];
    const headers = [];
    const queryKeys = [];
    function field(label, value, secret = false) {
        const el = add(add(panel, "label", label), "input");
        el.autocomplete = "off";
        if (secret) el.type = "password";
        el.value = value;
        return el;
    }
    for (const p of op.parameters || []) {
        if (p.in === "cookie") {
            add(panel, "p", "Browser cookie · " + p.name + " (sent by the browser when present)");
            continue;
        }
        const many = p.schema.type === "array";
        const value = p.required || p.examples ? example(p) : "";
        const label = p.in + " · " + p.name + (p.required ? " (required)" : "") + (many ? " · JSON array" : "");
        const input = field(label, Array.isArray(value) ? JSON.stringify(value) : value, p.in === "header");
        inputs.push({p, input, many});
    }
    for (const name of Object.keys(op.security?.[0] || {})) {
        const scheme = spec.components.securitySchemes[name];
        if (scheme.type === "http" || scheme.in === "header") {
            const key = scheme.type === "http" ? "Authorization" : scheme.name;
            const hint = scheme.scheme === "bearer" ? " · include Bearer prefix" : "";
            headers.push([key, field(name + " · " + key + hint, "", true)]);
        } else if (scheme.type === "apiKey" && scheme.in === "query") {
            queryKeys.push([scheme.name,field(name + " · sent in URL", "", true)]);
        } else add(panel, "p", "Requires " + name + " · " + (scheme.in || scheme.type));
    }
    let body;
    if (op.requestBody) {
        body = add(add(panel, "label", "JSON body"), "textarea");
        body.value = pretty(example(op.requestBody.content["application/json"]));
        body.rows = Math.min(14, body.value.split("\n").length + 1);
    }
    function request(preview = false) {
        let target = path;
        const query = new URLSearchParams();
        const h = new Headers();
        for (const {p,input,many} of inputs) {
            const v = input.value;
            if (!v && !p.required) continue;
            if (!v) throw Error("Enter " + p.name);
            if (p.in === "path") {
                if (/[/\\%]/.test(v) || v === "." || v === "..") throw Error("Use one path segment.");
                target = target.replace("{" + p.name + "}", encodeURIComponent(v));
            } else if (p.in === "header") h.set(p.name, v);
            else {
                const values = many ? JSON.parse(v) : [v];
                if (!Array.isArray(values)) throw Error("Enter a JSON array for " + p.name);
                for (const item of values) query.append(p.name,item);
            }
        }
        for (const [key,input] of headers) if (input.value) h.set(key,input.value);
        for (const [key,input] of queryKeys) if (input.value) query.set(key,preview ? "REPLACE_ME" : input.value);
        const url = new URL(target, location.origin);
        if (url.origin !== location.origin) throw Error("Only this server is available.");
        url.search = query;
        if (body) {
            JSON.parse(body.value);
            h.set("Content-Type","application/json");
        }
        return [url.href, {method, headers:h, body:body?.value, redirect:"manual", mode:"same-origin"}];
    }
    const snippets = add(panel, "details");
    add(snippets,"summary","cURL and Python · headers redacted");
    const code = add(snippets,"pre");
    function refresh() {
        try {
            const [url, opts] = request(true);
            const h = Object.fromEntries([...opts.headers].map(([k,v]) => [k, k === "content-type" ? v : "REPLACE_ME"]));
            const args = Object.entries(h).map(([k,v]) => " -H " + quote(k + ": " + v)).join("");
            code.textContent = "curl -i -X " + method + " " + quote(url) + args +
                (body ? " --data-raw " + quote(opts.body) : "") +
                "\n\nimport httpx\nresponse = httpx.request(" + JSON.stringify(method) + ", " + JSON.stringify(url) +
                ", headers=" + JSON.stringify(h) + (body ? ", content=" + JSON.stringify(opts.body) + ".encode()" : "") +
                ")\nprint(response.status_code, response.text)";
        } catch (e) { code.textContent = e.message; }
    }
    panel.addEventListener("input", refresh);
    refresh();
    const button = add(panel, "button", "Send request");
    button.type = "button";
    const stop = add(panel, "button", "Stop waiting");
    stop.hidden = true;
    const out = add(panel, "pre");
    out.setAttribute("role","status");
    button.onclick = async () => {
        const controller = new AbortController();
        button.disabled = true;
        stop.hidden = false;
        stop.onclick = () => controller.abort();
        out.textContent = "Sending…";
        try {
            const [url, options] = request();
            const response = await fetch(url, {...options, signal:controller.signal});
            if (response.type === "opaqueredirect") {
                out.textContent = "Redirect returned. Destination was not followed.";
                return;
            }
            out.textContent = "HTTP " + response.status + "\n";
            if (!response.body) return;
            const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
            const preview = document.createTextNode("");
            out.append(preview);
            while (true) {
                const {done,value} = await reader.read();
                if (done) break;
                preview.appendData(value.slice(0,65536 - preview.length));
                if (preview.length >= 65536) {
                    await reader.cancel();
                    preview.appendData("\n[preview limit reached]");
                    break;
                }
            }
        } catch (e) { out.textContent = e.message + " · Check the outcome before retrying."; }
        finally { button.disabled = false; stop.hidden = true; }
    };
}
const panels = [];
for (const [path,methods] of Object.entries(spec.paths)) {
    for (const [verb,op] of Object.entries(methods)) {
        const method = verb.toUpperCase();
        const box = add(select("#operations"), "details");
        const summary = add(box, "summary");
        add(summary,"b",method);
        add(summary,"code",path);
        add(summary,"small",(op.tags || []).join(" · "));
        const panel = add(box,"section");
        add(panel,"h2",op.operationId);
        if (op.description) add(panel,"p",op.description);
        if (!interactive) reference(panel, op);
        const schema = add(panel,"details");
        add(schema,"summary","Inputs, examples and responses · " + Object.keys(op.responses).join(", "));
        add(schema,"pre",pretty(op));
        if (interactive) controls(panel,path,method,op);
        panels.push([box,(summary.textContent + " " + op.operationId + " " + op.description).toLowerCase()]);
    }
}
function filter() {
    const term = select("input").value.trim().toLowerCase();
    let count = 0;
    for (const [panel,text] of panels) {
        panel.hidden = !text.includes(term);
        if (!panel.hidden) count++;
    }
    select("#count").textContent = count + " of " + panels.length + " operations";
}
select("input").addEventListener("input",filter);
filter();
</script></body></html>"""

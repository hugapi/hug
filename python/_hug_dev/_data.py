"""Review a selected live data contract without opening a form or running a reader."""

import inspect
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import fields
from pathlib import Path

from ._invariants import requirements
from ._postconditions import guarantees
from ._projection import planning
from ._record_rules import result_bounds
from ._records import row_type
from ._registry import bindings
from ._signatures import _hide_default, operation_signature, signature
from ._snapshot import _inputs, _shape


def _controls(descriptions):
    for control, field in zip(
        _inputs(descriptions, _hide_default), descriptions, strict=True
    ):
        name, kind, choices, *_ = field
        control["kind"] = control.pop("type")
        control.pop("default")
        if not control["choices"]:
            control.pop("choices")
        if kind == "records":
            control["items"] = list(_controls(choices))
        if name in getattr(descriptions, "references", {}):
            control["reference"] = True
        if unit := getattr(descriptions, "durations", {}).get(name):
            control["duration_unit"] = unit
        for rules in ("requirements", "available"):
            if rule := getattr(descriptions, rules, {}).get(name):
                control["requirement"] = {
                    k: rule[k] for k in ("field", "op", "equals") if k in rule
                }
        yield control


def _report(fn, sig, entry, review, handler):
    mode = "ui" if entry is None else (entry.action)
    # An authored page may inject an actor into a form action. Compile
    # only its public controls. Never synthesize a provider or invoke it.
    actor = entry is None and "_actor" in sig.parameters
    if actor:
        if sig.parameters["_actor"].kind != inspect.Parameter.KEYWORD_ONLY:
            raise ValueError
        sig = sig.replace(
            parameters=[p for p in sig.parameters.values() if p.name != "_actor"]
        )
    _, _, _, controls = handler(fn, sig, mode, entry, None, local_form=entry is None)
    inputs = list(_controls(controls))
    for field in inputs:
        name = field["name"]
        if review and name in review[2]:
            field["selected_text"] = True
        elif (
            name in sig.parameters
            and sig.parameters[name].annotation is inspect.Parameter.empty
        ):
            field["inferred_from_default"] = True
    result = sig.return_annotation
    kind, types, _ = _shape(result, entry.include if entry else None)
    info = {
        "function": fn.__name__,
        "binding": entry.kind if entry else "local",
        "inputs": inputs,
        "result": kind,
    }
    if actor:
        info["binding"] = "context"
        info["private_inputs_required"] = True
    if entry:
        info["providers"] = len(entry.provide)
    if checks := [list(names) for _, names, _, _ in requirements(fn)] + list(
        getattr(controls, "record_checks", ())
    ):
        info["preconditions"] = checks
    if checks := [["result", *names] for _, names in guarantees(fn)]:
        info["postconditions"] = checks
    if rule := result_bounds(result):
        info["output_bounds"] = json.loads(rule[2][0])
    if types and not any(_hide_default(name) for name in types):
        columns = [{"name": n, "type": t} for n, t in types.items()]
        row = row_type(result)
        if row and not row.__name__.startswith("_") and not _hide_default(row.__name__):
            writers = vars(fn).get("__hug_refresh__", ())
            info["display_rows"] = {
                "record": row.__name__,
                "columns": columns,
                "output_only": [
                    f.name for f in fields(row) if not f.init and f.name in types
                ],
                "after": [
                    w.__name__
                    for w in writers
                    if inspect.isfunction(w)
                    and not w.__name__.startswith("_")
                    and w.__name__ in fn.__globals__.get("__all__", [w.__name__])
                ],
            }
        else:
            info["output_fields"] = columns
    return info


def _print_inputs(inputs, prefix=""):
    for f in inputs:
        hints = []
        if f.get("selected_text"):
            hints.append("selected raw text, Python type unknown")
        if f.get("inferred_from_default"):
            hints.append("inferred from default")
        if f.get("reference"):
            hints.append("record reference")
        if unit := f.get("duration_unit"):
            hints.append("duration in " + unit)
        if options := f.get("choices"):
            hints.append("choices " + json.dumps(options))
        if bounds := f.get("bounds"):
            hints.append("bounds " + json.dumps(bounds))
        if rule := f.get("requirement"):
            key = prefix + rule["field"]
            hints.append(
                {
                    "positive": f"available when {key} > 0",
                    "true": f"required when {key} is true",
                    "equals": f"required when {key} equals {json.dumps(rule.get('equals'))}",
                    "not_before": f"cannot precede {key}",
                }[rule["op"]]
            )
        print(
            "  "
            + "   ".join(
                (
                    prefix + f["name"],
                    f["kind"],
                    "required" if f["required"] else "default",
                    *hints,
                )
            )
        )
        _print_inputs(f.get("items", []), prefix + f["name"] + "[].")


def _print(info):
    print(f"{info['function']} ({info['binding']})")
    if info.get("private_inputs_required"):
        print("  Private application input required. Check the page's access rules.")
    if info.get("providers"):
        print("  Private providers", info["providers"])
    _print_inputs(info["inputs"])
    print("  Returns", info["result"] or "unknown")
    if bounds := info.get("output_bounds"):
        print("    Guarantee", json.dumps(bounds))
    rows = info.get("display_rows", {})
    for field in rows.get("columns", info.get("output_fields", [])):
        extra = (
            "   output only (init=False)"
            if field["name"] in rows.get("output_only", ())
            else ""
        )
        print("    " + field["name"] + "   " + field["type"] + extra)
    if writers := rows.get("after"):
        print("  Declared refresh after success of " + ", ".join(writers))
    for rule in ("preconditions", "postconditions"):
        for names in info.get(rule, []):
            print(f"  {rule[:-1].title()} on " + ", ".join(names))


@planning()
def inspect_data(filename, name, machine, load, handler, selected_signature):
    path = Path(filename)
    review = os.environ.pop("HUG_INTERNAL_SELECTED_TEXT", None)
    try:
        with (
            open(os.devnull, "w") as sink,
            redirect_stdout(sink),
            redirect_stderr(sink),
        ):
            module = load(path)
            fn = vars(module)[name]
            if (
                not inspect.isfunction(fn)
                or fn.__name__ != name
                or fn.__module__ != module.__name__
                or name.startswith("_")
                or name not in vars(module).get("__all__", [name])
            ):
                raise ValueError
            entries = [item for item in bindings(module) if item.function is fn]
            if any(item.kind == "page" or item.streaming for item in entries):
                raise ValueError
            if review:
                review = json.loads(review)
                sig = selected_signature(fn, path, name, review)
            else:
                sig = signature(fn)
            reports = [
                _report(fn, operation_signature(sig, entry), entry, review, handler)
                for entry in entries or [None]
            ]
    except (Exception, SystemExit):  # noqa: BLE001 - exceptions can contain private project values
        print(
            "Cannot inspect this function's inputs and result. Use hug check FILE.py --runtime for diagnostics or hug inspect --runtime FILE.py for pages and streams.",
            file=sys.stderr,
        )
        return 1
    if machine:
        print(json.dumps({"version": 1, "evidence": "runtime", "functions": reports}))
    else:
        print("Trusted import. No handler calls. Review access and effects separately.")
        for info in reports:
            _print(info)
    return 0

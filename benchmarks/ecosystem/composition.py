"""Repeat the original handwritten projections using explicitly approved local calls.

No projection here counts as a direct result. Never run this against unreviewed
packages. Even str() and list() can execute code and consume live objects.
"""

import argparse
import json
import runpy
import tempfile
from contextlib import chdir
from pathlib import Path

from hug._workspace import Workspace

from hug._explorer import Explorer

ROOT = Path(__file__).resolve().parent
AUDIT = runpy.run_path(str(ROOT / "audit.py"))


def probe(workspace, name, values, expected):
    if name == "pydantic.SecretStr":
        return {"error": "Sensitive inputs remain excluded."}
    explorer = Explorer(name)
    catalog = explorer.request({"action": "inventory"})
    module, symbol = catalog["module"], catalog["symbol"]
    details = explorer.request({"action": "describe", "module": module})
    form = next(
        (entry for entry in details.get("symbols", []) if entry["name"] == symbol), None
    )
    if (
        not form
        or form["reason"]
        or form["kind"] not in ("class", "function")
        or name != f"{module}.{symbol}"
    ):
        return {
            "error": (form or {}).get("reason") or "No enabled top-level object form."
        }

    def request(op, **fields):
        reply = workspace.request({"op": op, "approval": "once", **fields})
        if not reply["ok"]:
            raise ValueError(reply["error"])
        return reply["result"]

    def call(function, *args):
        return request("call", module="builtins", name=function, args=list(args))

    def ref(item):
        return {"$ref": item["token"]}

    result = request("call", module=module, name=symbol, args=values)
    initial = result["preview"]["kind"]

    def method(member, *args, **kwargs):
        return request(
            "invoke", token=result["token"], name=member, args=list(args), kwargs=kwargs
        )

    if name == "PIL.Image.new":
        mode = call("getattr", ref(result), "mode")
        size = call("getattr", ref(result), "size")
        pixel = method("getpixel", [0, 0])
        result = call("tuple", [ref(mode), ref(size), ref(pixel)])
    elif name == "idna.encode":
        result = method("decode", "ascii")
    elif name == "pandas.DataFrame":
        result = method("to_dict", "list")
    elif name in {"numpy.array", "numpy.add", "pandas.isna"}:
        result = method("tolist")
    elif name in {
        "more_itertools.chunked",
        "more_itertools.distinct_permutations",
        "toolz.partition_all",
    }:
        result = call("list", ref(result))
    elif name == "msgpack.packb":
        result = method("hex")
    elif name == "bs4.dammit.UnicodeDammit":
        result = call("getattr", ref(result), "unicode_markup")
    elif name == "jinja2.Template":
        result = method("render", name="Ada")
    elif name in AUDIT["PROJECTIONS"]:
        return {"error": "Projection requires a different object form."}
    text = call("str", ref(result))["preview"]["text"].rstrip()
    return {"initial": initial, "projected": text, "match": text == expected}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    expected = json.loads((ROOT / "expected.json").read_text())
    rows = []
    for package, group in AUDIT["targets"]().items():
        for name, values in group.items():
            workspace = Workspace()
            try:
                with tempfile.TemporaryDirectory() as folder, chdir(folder):
                    observation = probe(workspace, name, values, expected[name])
            except ValueError as exc:
                observation = {"error": str(exc)}
            finally:
                workspace.close()
            rows.append(
                {
                    "package": package,
                    "target": name,
                    "expected": expected[name],
                    **observation,
                }
            )
    with args.output.open("x") as file:
        json.dump(rows, file, indent=2)
    print(
        sum(row.get("match", False) for row in rows),
        "of",
        len(rows),
        "explicit projections matched",
    )


if __name__ == "__main__":
    main()

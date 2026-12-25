"""Compare page representations against the actual board with no project imports.

This is a fixture-specific experiment. It edits only in-memory copies of the
Hug example. It is neither an editor implementation nor a component parser.
"""

import argparse
import ast
import json
import subprocess
import tempfile
import tomllib
from pathlib import Path

# Hypothetical ordered, nested data. No Hug runtime support is implied.
DATA = """\
[home]
route = "/"

[[home.column]]
heading = "Post board"

[[home.column]]
form = "create_post"
name = "composer"
clear_on_success = ["text"]
focus_on_success = "text"

[[home.column]]
table = "recent_posts"
columns = ["created", "text"]
page_size = 20
refresh_on = "composer.success"
refresh_every = 30
"""
SPLIT = """\
import hug
from actions import create_post, recent_posts


"""


def describe(title, text):
    print(
        title,
        sum(bool(line.strip()) for line in text.splitlines()),
        "nonblank lines,",
        len(text.encode("utf-8")),
        "UTF-8 bytes",
    )


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"Revisit the board experiment. Expected one {before!r}")
    return text.replace(before, after)


def ten_rows(board):
    # Tests whether a single literal can be changed without regenerating code.
    # CPython offsets count UTF-8 bytes. Run only on our fixed test variants.
    function = ast.parse(board).body[-1]
    assert isinstance(function, ast.FunctionDef) and function.name == "home"
    (node,) = [
        kw.value
        for call in ast.walk(function)
        if isinstance(call, ast.Call) and ast.unparse(call.func) == "hug.table"
        for kw in call.keywords
        if kw.arg == "page_size"
    ]
    if not isinstance(node, ast.Constant) or type(node.value) is not int:
        return None
    lines = board.encode().splitlines(keepends=True)
    start = sum(map(len, lines[: node.lineno - 1])) + node.col_offset
    end = sum(map(len, lines[: node.end_lineno - 1])) + node.end_col_offset
    raw = board.encode()
    assert raw[start:end] == b"20"
    return (raw[:start] + b"10" + raw[end:]).decode()


def probe_text_edits(board):
    variant = replace_once(
        board, "page_size=20,", 'key="café", page_size = (20),  # keep this note'
    ).replace("\n", "\r\n")
    changed = ten_rows(variant)
    assert changed == replace_once(variant, "(20)", "(10)")
    ast.parse(changed)
    assert "# keep this note" not in ast.unparse(ast.parse(variant))
    assert ten_rows(replace_once(board, "page_size=20", "page_size=rows()")) is None

    # A manual TOML patch must distinguish a literal dot from a dotted path.
    dotted = 'home."columns.posts".page_size = 20  # posts\r\n'
    dotted += "home.columns.posts.page_size = 20\r\n"
    parsed = tomllib.loads(replace_once(dotted, "20  # posts", "10  # posts"))
    assert parsed["home"]["columns.posts"]["page_size"] == 10
    assert parsed["home"]["columns"]["posts"]["page_size"] == 20
    print("Hand-edit checks passed")


def check(hug, source):
    # No working project and no file named board.py. Only stdin supplies code.
    with tempfile.TemporaryDirectory() as directory:
        result = subprocess.run(
            [hug, "check", "--strict", "--stdin", "--json", "board.py"],
            cwd=directory,
            check=False,
            input=source.encode(),
            capture_output=True,
            timeout=10,
        )
        if result.returncode not in (0, 1):
            raise RuntimeError(f"Hug check exited with {result.returncode}")
        report = json.loads(result.stdout)
        assert report["version"] == 1 and report["evidence"] == "source"
        assert not list(Path(directory).iterdir())
    codes = ", ".join(item["code"] for item in report["diagnostics"])
    return f"{result.returncode} ({codes or 'no diagnostics'})"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hug", type=Path, help="Absolute path to a trusted Hug CLI")
    args = parser.parse_args()
    hug = args.hug.resolve(strict=True)
    board = Path(__file__).resolve().parents[2] / "examples/board/board.py"
    text = board.read_text(encoding="utf-8")
    actions, marker, body = text.partition('@hug.page("/")')
    assert marker
    page = marker + body

    describe("Python page", page)
    describe("Python page in a separate module", SPLIT + page)
    describe("Candidate TOML", DATA)
    probe_text_edits(text)
    variants = [
        ("Original", page, DATA),
        ("Ten rows", ten_rows(page), replace_once(DATA, "size = 20", "size = 10")),
    ]
    for name, before, after in [
        ("Stale reset", '["text"]', '["message"]'),
        ("Private column", '"created"', '"_email"'),
        ("Broken link", "composer.success", "missing.success"),
        ("Oversized page", "20", "101"),
    ]:
        variants.append(
            (name, replace_once(page, before, after), replace_once(DATA, before, after))
        )
    variants.append(
        ("Computed reset", replace_once(page, '["text"]', "fields()"), None)
    )
    print("Case | Same module | Separate module")
    for name, python, toml in variants:
        if toml is not None:
            tomllib.loads(toml)
        print(f"{name} | {check(hug, actions + python)} | {check(hug, SPLIT + python)}")


if __name__ == "__main__":
    main()

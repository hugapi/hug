"""Scripted source maintenance checks. No app imports or participant timings."""

import argparse
import difflib
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# F1–F10 from research/usability/cards.md, in order. Test fixtures only.
EDITS = [
    ("hug.NonEmpty()]", "hug.NonEmpty(), hug.TextArea(rows=5)]"),
    ("page_size=20,", "page_size=10,"),
    ('"Post board"', '"Dispatches"'),
    ("        create_post,", '        create_post,\n        button="Share",'),
    ('["created", "text"]', '["text", "created"]'),
    ("refresh_every=30,", "refresh_every=15,"),
    (
        "        composer,",
        '        hug.text("Please use fictional data."),\n        composer,',
    ),
    ("rows=5", "rows=7"),
    ("limit: int = 20", "limit: int = 5"),
    ("            refresh_every=15,\n", ""),
]

# One signature addition and one separate rename for each temporary form.
FORMS = [
    (
        "board/board.py",
        "create_post",
        "composer",
        "text",
        "message",
        "hug.NonEmpty()],",
        "notify",
    ),
    (
        "csv_tool/app.py",
        "spreadsheet_to_csv",
        "spreadsheet",
        "text",
        "cells",
        "trim: bool = False",
        "header",
    ),
    (
        "express/file.py",
        "calculate_shipping",
        "express",
        "weight",
        "mass",
        ' = "standard",',
        "insured",
    ),
]


def edit(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Revisit the source fixture. Expected one {old!r}")
    return text.replace(old, new)


def repair(text):
    # G changes the function parameter and its use, leaving Post.text alone.
    text = edit(text, "text: Annotated", "message: Annotated")
    text = edit(text, "Post(email, text,", "Post(email, message,")
    yield text
    text = edit(text, '["text"]', '["message"]')
    yield text
    text = edit(text, 'focus_on_success="text"', 'focus_on_success="message"')
    yield text


def board(hug, folder):
    def diagnose(source, status=0):
        result = subprocess.run(
            [hug, "check", "--stdin", "--strict", "--json", "board.py"],
            cwd=folder,
            input=source.encode(),
            capture_output=True,
            timeout=10,
            check=False,
        )
        report = json.loads(result.stdout)
        assert result.returncode == status and report["evidence"] == "source"
        return [item["code"] for item in report["diagnostics"]]

    start = (ROOT / "examples/board/board.py").read_text(encoding="utf-8")
    text = start
    for step, (old, new) in enumerate(EDITS, 1):
        text = edit(text, old, new)
        assert not diagnose(text)
        if step in {2, 5, 10}:
            changes = list(difflib.ndiff(start.splitlines(), text.splitlines()))
            added = sum(line.startswith("+ ") for line in changes)
            removed = sum(line.startswith("- ") for line in changes)
            print(f"F{step} against original board +{added} -{removed}")

    broken, partial, repaired = repair(text)
    assert diagnose(broken, 1) == ["HUG-FORM-001", "HUG-FORM-001"]
    assert diagnose(partial, 1) == ["HUG-FORM-001"]
    assert not diagnose(repaired)
    assert not list(folder.iterdir())
    print("Reset and focus repair 2 → 1 → 0 diagnostics")


def form(hug, folder, path, name, fixture, field, renamed, tail, extra):
    source = folder / Path(path).name
    settings = source.with_suffix(".hug.toml")
    original = (ROOT / "examples" / path).read_bytes()
    saved = (ROOT / "research/authoring" / f"{fixture}.hug.toml").read_text(
        encoding="utf-8"
    )
    # Preserve unrelated content, including a comment and another table.
    saved += '\n# Keep this note\n[another]\nbutton = "Example"\n'

    def inspect(code, choices, status=0):
        source.write_bytes(code.encode())
        settings.write_bytes(choices.encode())
        result = subprocess.run(
            [hug, "inspect", f"{source.name}:{name}", "--presentation", "--json"],
            cwd=folder,
            capture_output=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == status, (name, status, result.returncode)
        assert source.read_bytes() == code.encode()
        assert settings.read_bytes() == choices.encode()
        assert set(folder.iterdir()) == {source, settings}
        if status:
            return result.stderr.decode()
        report = json.loads(result.stdout)
        assert report["evidence"] == "source"
        return report["presentation"]

    text = original.decode()
    ordered = inspect(text, saved)
    unordered = "".join(
        line for line in saved.splitlines(True) if not line.startswith("order = ")
    )
    grown = edit(text, tail, tail.rstrip(",") + f", {extra}: bool = False,")
    assert extra in inspect(grown, unordered)["order"]["value"]
    assert "order" in inspect(grown, saved, 2)
    fixed = edit(saved, '"]\nbutton', f'", "{extra}"]\nbutton')
    assert inspect(grown, fixed)["order"]["value"] == ordered["order"]["value"] + [
        extra
    ]

    # Change only the input declaration. This probes only source inspection.
    declaration = f"{field}: " + ("float" if field == "weight" else "Annotated")
    moved = edit(text, declaration, declaration.replace(field, renamed))
    for version, count in ((unordered, 1), (saved, 2)):
        assert f"fields.{field}" in inspect(moved, version, 2)
        fixed = edit(version, f"fields.{field}]", f"fields.{renamed}]")
        if count == 2:
            assert "order" in inspect(moved, fixed, 2)
            fixed = edit(fixed, f'"{field}"', f'"{renamed}"')
        result = inspect(moved, fixed)
        assert result["fields"][renamed] == ordered["fields"][field]
    print(f"{name} settings repairs for inferred / saved order • add 0/1 • rename 1/2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hug", type=Path, help="Path to a trusted installed Hug CLI")
    hug = parser.parse_args().hug.resolve(strict=True)
    with tempfile.TemporaryDirectory() as folder:
        board(hug, Path(folder))
    for case in FORMS:
        with tempfile.TemporaryDirectory() as folder:
            form(hug, Path(folder), *case)


if __name__ == "__main__":
    main()

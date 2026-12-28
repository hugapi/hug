"""Drive the installed TUI in a PTY and replay only the reviewed Pillow sequence."""

import ast
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import pexpect
import pyte


@contextmanager
def terminal(target, verbose=False):
    screen = pyte.Screen(130, 42)
    stream = pyte.Stream(screen)
    with (
        tempfile.TemporaryDirectory() as cwd,
        pexpect.spawn(
            str(Path(sys.executable).with_name("hug")),
            ["tui", target],
            cwd=cwd,
            env=dict(os.environ, HUG_PYTHON=sys.executable, TERM="xterm-256color"),
            dimensions=(42, 130),
            encoding="utf-8",
        ) as child,
    ):

        def step(keys, text):
            child.send(keys)
            until = time.monotonic() + 10
            while time.monotonic() < until:
                try:
                    stream.feed(child.read_nonblocking(30000, timeout=0.15))
                except pexpect.EOF:
                    print("\n".join(screen.display)[:800])
                    raise
                except pexpect.TIMEOUT:
                    pass
                if text in "\n".join(screen.display):
                    if verbose:
                        print(text, flush=True)
                    return
            print("\n".join(screen.display))
            raise AssertionError(text)

        yield step, screen, cwd
        child.send("qq")
        child.expect(pexpect.EOF, timeout=5)


def pillow():
    with terminal("PIL.Image.new", verbose=True) as (step, screen, cwd):
        step("", "Run PIL.Image.new")
        step("w", "[a] Arguments")
        step('a["RGB",[8,4],"blue"]\r', "[8, 4]")
        step("nimage\r", "Name · image")
        step("r", "Type yes")
        step("yes\r", "8 × 4")
        step("mresize\r", "image.resize")
        step("a[[2,2]]\r", "[[2, 2]]")
        step("nsmall\r", "Name · small")
        step("r", "Type yes")
        step("yes\r", "2 × 2")
        step("mconvert\r", "small.convert")
        step('a["L"]\r', '["L"]')
        step("r", "Type yes")
        step("yes\r", "2 × 2 · L")
        print("\n".join(line.rstrip() for line in screen.display if line.strip()))
        step("eexport.py\r", "Saved Python")
        step("i\r", "8 × 4")
        step("d", "Type yes")
        step("yes\r", "Object released")
        step("x", "Type yes")
        step("yes\r", "Workspace reset")
        source = Path(cwd, "export.py").read_text()
        print(source)
        expected = """import PIL.Image
image = PIL.Image.new("RGB", [8,4], "blue")
small = image.resize([2,2])
result_3 = small.convert("L")
"""
        if ast.dump(ast.parse(source)) != ast.dump(ast.parse(expected)):
            raise ValueError("Review unexpected export before running.")
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                source
                + "\nassert image.size==(8,4) and small.size==(2,2) and result_3.tobytes()==bytes([29])*4",
            ],
            check=True,
            cwd=cwd,
        )
        print("fresh replay passed")


# Only reviewed in-memory operations with deterministic observable results.
JOURNEYS = [
    ("datetime.date", [2024, 2, 29], "isoformat", [], "2024-02-29"),
    ("datetime.datetime", [2024, 2, 29, 13, 5], "weekday", [], "3"),
    ("datetime.time", [14, 3], "isoformat", [], "14:03:00"),
    ("datetime.timedelta", [2], "total_seconds", [], "172800.0"),
    ("collections.Counter", [["red", "red", "blue"]], "get", ["red"], "2"),
    ("collections.deque", [[5, 7]], "popleft", [], "5"),
    ("pathlib.PurePath", ["data.csv"], "with_suffix", [".json"], "data.json"),
    ("decimal.Decimal", ["0.100"], "normalize", [], "0.1"),
    ("fractions.Fraction", [5, 2], "is_integer", [], "False"),
    ("statistics.NormalDist", [], "cdf", [0], "0.5"),
    ("builtins.str", ["pears"], "upper", [], "PEARS"),
    ("builtins.list", [[1, 2, 3]], "pop", [], "3"),
    ("builtins.dict", [{"fruit": "lime"}], "get", ["fruit"], "lime"),
    ("builtins.set", [[1, 2]], "issubset", [[1, 2, 3]], "True"),
    ("builtins.tuple", [["lime", "pear"]], "index", ["pear"], "1"),
    ("json.loads", ['{"fruit":"fig"}'], "get", ["fruit"], "fig"),
    (
        "urllib.parse.urlparse",
        ["https://example.org/path"],
        "geturl",
        [],
        "https://example.org/path",
    ),
    ("textwrap.TextWrapper", [12], "fill", ["green pear"], "green pear"),
    ("string.Template", ["hello"], "substitute", [], "hello"),
    ("html.unescape", ["a&amp;b"], "replace", ["&", "+"], "a+b"),
    ("base64.b64decode", ["dGVzdA=="], "hex", [], "74657374"),
    ("string.capwords", ["sample fruit"], "endswith", ["Fruit"], "True"),
    ("math.sqrt", [9], "is_integer", [], "True"),
    ("binascii.unhexlify", ["4142"], "decode", ["ascii"], "AB"),
    ("unicodedata.normalize", ["NFC", "abc"], "capitalize", [], "Abc"),
    ("colorsys.rgb_to_hsv", [0, 0, 0], "count", [0], "3"),
    (
        "email.message_from_string",
        ["Subject: Fruit\n\nhello"],
        "get",
        ["Subject"],
        "Fruit",
    ),
]


def journey(target, args, method, inputs, expected):
    with terminal(target) as (step, screen, _):
        step("", "Run " + target)
        step("w", "[a] Arguments")
        for index, values in enumerate([args, inputs], 1):
            if index == 2:
                step("m" + method + "\r", "result_1." + method)
            if values:
                raw = json.dumps(values)
                step("a" + raw + "\r", "Arguments · " + raw)
            step("r", "Type yes")
            step("yes\r", f"Inspect retained objects ({index})")
        lines = [line.strip() for line in screen.display]
        heading = next(
            i for i, line in enumerate(lines) if line.startswith("result_2 ·")
        )
        observed = lines[heading + 1]
        return {
            "target": target,
            "method": method,
            "expected": expected,
            "observed": observed,
            "passed": observed == expected,
        }


if __name__ == "__main__":
    if len(sys.argv) == 1:
        pillow()
    else:
        rows = []
        for case in JOURNEYS:
            try:
                row = journey(*case)
            except (AssertionError, pexpect.EOF, pexpect.TIMEOUT, StopIteration) as exc:
                row = {
                    "target": case[0],
                    "method": case[2],
                    "error": str(exc)[:150],
                    "passed": False,
                }
            rows.append(row)
            print(row, flush=True)
        with Path(sys.argv[1]).open("x") as output:
            json.dump(rows, output, indent=2)
        sys.exit(int(any(not row["passed"] for row in rows)))

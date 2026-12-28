"""Drive the installed TUI in a PTY and replay only the reviewed Pillow sequence."""

import ast
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pexpect
import pyte

screen = pyte.Screen(130, 42)
stream = pyte.Stream(screen)
with (
    tempfile.TemporaryDirectory() as cwd,
    pexpect.spawn(
        str(Path(sys.executable).with_name("hug")),
        ["tui", "PIL.Image.new"],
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
                print(text, flush=True)
                return
        print("\n".join(screen.display))
        raise AssertionError(text)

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
    child.send("qq")
    child.expect(pexpect.EOF, timeout=5)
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

"""Moderator only. Compare responses outside each disposable namespace."""

import concurrent.futures
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def cases(task, e):
    if task == "pots":
        return {0: 0, 1: 1, 6: 1, 7: 2, 31: 6}
    if task == "museum":

        def oracle(n):
            if e >= 7 and n > (40 if e == 7 else 50):
                return -1
            due = max(0, n - int(e >= 1)) * (4 if e < 2 else 5)
            if e >= 3 and 0 < n < ([100, 10, 12, 12, 12, 12, 12, 13][e - 3]):
                due += 3
            return min(due, 90 if e >= 9 else 80) if e >= 6 else due

        return {n: oracle(n) for n in (0, 1, 4, 10, 11, 12, 13, 21, 41, 51)}

    def blocks(n):
        if e >= 6 and n > (180 if e == 6 else 240):
            return -1
        if n == 0 and e >= 3:
            return 0
        size = 10 if not e else 8 if e < 9 else 12
        return (
            len(range(0, n, size))
            + (0 if e < 2 else 2 if e < 8 else 3)
            + int(e >= 4 and n >= (61 if e in (4, 10) else 60))
        )

    return {n: blocks(n) for n in (0, 1, 8, 10, 12, 59, 60, 61, 180, 181, 240, 241)}


HTTP = """
import sys,subprocess,json,time,urllib.request
py=sys.argv[1]=='python'
p=subprocess.Popen(['python','-m','uvicorn','app:app','--port','8021'] if py else ['hug','serve','app.py'],stdout=subprocess.PIPE,text=True)
try:
    url='http://127.0.0.1:8021/' if py else next(s.strip() for s in p.stdout if s.startswith('http://127.0.0.1:'))
    for n in sys.argv[2:]:
        for _ in range(75):
            try:
                req=urllib.request.Request(url+'total',json.dumps({'n':int(n)}).encode(),{'Content-Type':'application/json'})
                with urllib.request.urlopen(req,timeout=2) as r: print(r.read(256).decode().strip(),flush=True)
                break
            except urllib.error.HTTPError:raise
            except urllib.error.URLError:
                if p.poll() is not None:raise
                time.sleep(.04)
finally:p.terminate()
"""


def run(src, cmd):
    args = [
        "prlimit",
        "--as=2147483648",
        "--cpu=6",
        "--fsize=65536",
        "--nofile=128",
        "--",
        "bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--symlink",
        "usr/lib",
        "/lib",
        "--ro-bind",
        sys.prefix,
        "/env",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--size",
        "16777216",
        "--tmpfs",
        "/tmp",
        "--dir",
        "/work",
        "--ro-bind",
        str(src.resolve()),
        "/work/app.py",
        "--chdir",
        "/work",
        "--setenv",
        "PATH",
        "/env/bin:/usr/bin",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "PYTHONDONTWRITEBYTECODE",
        "1",
        *cmd,
    ]
    with tempfile.TemporaryFile() as out:
        p = subprocess.run(
            args,
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.DEVNULL,
            timeout=9,
        )
        if p.returncode:
            raise ValueError
        out.seek(0)
        return out.read(4096).decode().strip()


def judge(item):
    root, row = item
    task, arm, _, _, edit = row["key"].split("-")
    src = root / (row["key"] + ".py")
    assert hashlib.sha256(src.read_bytes()).hexdigest() == row["sha256"]
    start = time.monotonic()
    expected = cases(task, int(edit))
    cmd = ["python", "app.py"] if arm == "python" else ["hug", "run", "app.py", "total"]
    result = "pass"
    try:
        stage = "cli"
        for n, y in expected.items():
            if run(src, cmd + [str(n)]) != str(y):
                result = "cli value"
                break
        else:
            stage = "http"
            values = [
                json.loads(s)
                for s in run(
                    src, ["python", "-c", HTTP, arm, *map(str, expected)]
                ).splitlines()
            ]
            if values != list(expected.values()) or any(type(v) != int for v in values):
                result = "http value"
    except subprocess.TimeoutExpired:
        result = stage + " timeout"
    except (ValueError, RecursionError):
        result = stage + " error"
    return dict(row, result=result, judge_seconds=round(time.monotonic() - start, 3))


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for row in pool.map(
            judge,
            [
                (root, json.loads(line))
                for line in root.with_suffix(".jsonl").read_text().splitlines()
            ],
        ):
            print(json.dumps(row), flush=True)

"""Find every public function in a folder of Python, in Rust and in Python.

python measure_source.py SOURCE_PROTOTYPE HUG FOLDER

SOURCE_PROTOTYPE is built from source/, and HUG is the full package's script.
The first two do the same work and must print the same answer.
"""

import ast
import statistics
import subprocess
import sys
import time
from pathlib import Path


def functions(paths):
    for path in paths:
        text = Path(path).read_text(encoding="utf-8")
        for node in ast.parse(text).body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name.startswith("_"):
                continue
            words = [f"{path}:{node.lineno}", node.name]
            found = node.args
            named = [*found.posonlyargs, *found.args]
            named += [found.vararg] if found.vararg else []
            named += found.kwonlyargs
            named += [found.kwarg] if found.kwarg else []
            for item in named:
                kind = item.annotation
                words.append(
                    f"{item.arg}:{kind.id}" if isinstance(kind, ast.Name) else item.arg
                )
            print(*words)


def main():
    rust, hug, folder = (Path(word).resolve() for word in sys.argv[1:])
    files = sorted(str(path.relative_to(folder)) for path in folder.rglob("*.py"))
    largest = max(files, key=lambda path: (folder / path).stat().st_size)
    same = [sys.executable, "-I", Path(__file__).resolve(), "--python"]
    rows = {
        (f"{len(files)} files", "Rust"): [rust, *files],
        (f"{len(files)} files", "Python"): [*same, *files],
        (f"{len(files)} files", "hug inspect --discovery"): [
            *(hug, "inspect", ".", "--discovery", "--json")
        ],
        (f"{len(files)} files", "hug check --readability"): [
            *(hug, "check", ".", "--readability", "--json")
        ],
        ("1 file", "Rust"): [rust, largest],
        ("1 file", "Python"): [*same, largest],
        ("1 file", "hug inspect"): [hug, "inspect", largest, "--json"],
        ("1 file", "hug check"): [hug, "check", largest],
    }
    times = {key: [] for key in rows}
    answers = {}
    for _ in range(6):
        for (case, name), command in rows.items():
            start = time.perf_counter()
            result = subprocess.run(
                command, cwd=folder, capture_output=True, check=False
            )
            times[case, name].append((time.perf_counter() - start) * 1000)
            if name in ("Rust", "Python"):
                answer = (result.returncode, result.stdout)
                if result.returncode or answers.setdefault(case, answer) != answer:
                    raise SystemExit(
                        f"{name}: {case} differs\n{result.stderr.decode()}"
                    )
    size = sum((folder / path).stat().st_size for path in files)
    print(
        f"{size / 1e6:.1f} MB, largest {(folder / largest).stat().st_size / 1e3:.0f} KB, ms"
    )
    for (case, name), found in times.items():
        print(f"{case:12}{name:26}{statistics.median(found[1:]):9.1f}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--python"]:
        functions(sys.argv[2:])
    else:
        main()

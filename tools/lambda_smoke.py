"""Run fixed fictional greeting and invariant checks with AWS Lambda's local RIE."""

import argparse
import io
import subprocess
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

from hug import _lambda_package as package

IMAGE = "public.ecr.aws/lambda/python@sha256:9935ca3dbb043ffd9655914870cb24ee6700649cb69782761c630a5c4d490eb6"
PROBE = Path(__file__).with_name("lambda_probe.py").read_text(encoding="utf-8")
SHIPPING = """from typing import Annotated
from pathlib import Path
import hug

Weight = Annotated[float, hug.Range(ge=0)]


def quote_shipping(weight: Weight) -> Weight:
    if weight < 0:
        Path("/tmp/rejected").touch()
    return -1.0 if weight == 99 else weight*1.25
"""
GREETING = """from words import greet


def greeting(name: str):
    return greet(name)
"""
WORDS = """def greet(name):
    return "Hello " + name
"""
WITH_WHEELS = """import six
from markupsafe import _speedups, escape


def greet(name):
    return "Hello " + six.text_type(escape(name))
"""


def run(name, task, handler="hug_lambda.handler"):
    result = subprocess.run(
        [
            "podman",
            "run",
            "--rm",
            "--pull",
            "never",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp",
            "--cap-drop",
            "all",
            "--security-opt",
            "no-new-privileges",
            "-v",
            f"{task}:/var/task:ro,Z",
            "--entrypoint",
            "/var/lang/bin/python",
            IMAGE,
            "-IB",
            "-c",
            PROBE,
            handler,
            name,
        ],
        timeout=60,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr[-3000:] + result.stdout)
    print(result.stdout, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--wheel",
        action="append",
        type=Path,
        default=[],
        help="Pass trusted six and MarkupSafe wheels together to also exercise native dependencies.",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        task = Path(temp)
        (task / "bare.py").write_text(
            'def handler(event,context): return "Hello " + event["name"]\n'
        )
        run("bare", task, "bare.handler")
    for name, source in (("greeting", GREETING), ("quote_shipping", SHIPPING)):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "file.py"
            path.write_text(source, encoding="utf-8")
            (root / "words.py").write_text(
                WITH_WHEELS if args.wheel else WORDS, encoding="utf-8"
            )
            start = time.perf_counter()
            archive = package.build(
                path,
                name,
                modules=["words.py"] if name == "greeting" else [],
                wheels=args.wheel if name == "greeting" else [],
            )
            print(
                name,
                "zip bytes",
                len(archive),
                "build ms",
                round(1000 * (time.perf_counter() - start), 2),
            )
            task = root / "task"
            with ZipFile(io.BytesIO(archive)) as package_zip:
                package_zip.extractall(task)
            run(name, task)


if __name__ == "__main__":
    main()

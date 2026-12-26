"""Offline only. Run the trusted workshop ZIP under a simulated numbered version."""

import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from hug import _lambda_package

# -I -S excludes the working directory and installed site packages. The child
# must load both the adapter and the native extension from this build.
CALL = """
import contextlib, io, json, sys
sys.path.insert(0, sys.argv[1])
import hug_lambda
output = io.StringIO()
with contextlib.redirect_stdout(output):
    reply = hug_lambda.handler(json.load(sys.stdin), None)
print(json.dumps([reply, output.getvalue()]))
"""


def rehearse():
    archive = _lambda_package.build(Path(__file__).with_name("file.py"), "checklist")
    _lambda_package.inspect(archive)
    with tempfile.TemporaryDirectory() as task:
        # Never accept an external ZIP. This extracts only our own fresh build.
        with ZipFile(io.BytesIO(archive)) as package:
            package.extractall(task)

        def call(version, event):
            result = subprocess.run(
                [sys.executable, "-ISB", "-c", CALL, task],
                cwd=task,
                env={"AWS_LAMBDA_FUNCTION_VERSION": version},
                input=json.dumps(event),
                text=True,
                stdout=subprocess.PIPE,
                timeout=20,
                check=True,
            )
            return json.loads(result.stdout)

        version = "7"
        description, _ = call(version, {"action": "describe", "name": "checklist"})
        event = {
            "action": "invoke",
            "name": "checklist",
            "id": description["id"],
            "values": {"station": "Saw"},
        }
        target = {
            "Arn": f"arn:aws:lambda:us-west-2:123456789012:function:hug-checklist:{version}",
            "Input": json.dumps(event),
        }
        fixed = json.loads(target["Input"])
        return {
            "offline": True,
            "target_fragment": target,
            "first": call(version, fixed),
            "duplicate": call(version, fixed),
            "bad_choice": call(version, {**fixed, "values": {"station": "Unknown"}}),
            "stale_input_on_version_8": call("8", fixed),
        }


if __name__ == "__main__":
    print(json.dumps(rehearse(), indent=2))

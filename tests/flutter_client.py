"""Exercise the installed Flutter pipe without needing a running display.

The peer stands in for window gestures. The installed CLI and Python
renderer handle discovery, validation and invocation. The actual window
and its accessibility controls are covered by flutter/native_smoke.py.
"""

import importlib.util
import os
import shlex
import shutil
import sys
import sysconfig
import tempfile
import unittest
import venv
from contextlib import contextmanager
from pathlib import Path

from test_runtime import HUG

HAS_FLUTTER = importlib.util.find_spec("hug_flutter") is not None
native = unittest.skipUnless(
    sys.platform.startswith("linux") and HAS_FLUTTER,
    "requires the Linux hug-flutter wheel",
)

PEER = """import json
import sys
from pathlib import Path

def send(action, **arguments):
    print("hug:1 " + json.dumps({"action": action, **arguments}), flush=True)
    return json.loads(input())

"""


@contextmanager
def client(script, *, protocol=None, executable=True):
    """Keep the peer and its executable permissions out of the real wheel."""
    import hug_flutter

    import hug

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        venv.EnvBuilder(symlinks=True).create(root)
        site = Path(sysconfig.get_path("purelib", vars={"base": tmp}))
        (site / "hug").symlink_to(Path(hug.__file__).parent)
        (root / "bin/hug").symlink_to(HUG)
        package = site / "hug_flutter"
        package.mkdir()
        source = Path(hug_flutter.__file__).parent
        for name in ("__init__.py", "runtime.py"):
            shutil.copyfile(source / name, package / name)
        if protocol:
            (package / "__init__.py").write_text(f"PROTOCOL_TAG = {protocol!r}\n")
        binary = package / "build/linux/x64/release/bundle/hug_flutter"
        binary.parent.mkdir(parents=True)
        peer = root / "peer.py"
        peer.write_text(PEER + script, encoding="utf-8")
        binary.write_text(
            "#!/bin/sh\nexec " + shlex.join([sys.executable, "-IB", str(peer)]) + "\n"
        )
        if executable:
            binary.chmod(0o700)
        yield dict(os.environ, HUG_PYTHON=str(root / "bin/python"), DISPLAY=":test")

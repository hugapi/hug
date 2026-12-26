"""An ordinary nested package, for static inspection and isolated execution tests.

Pass a fresh temporary directory to build(). Point a source explorer at
fixture.source or install fixture.wheel into fixture.installed with --target.
Both copies write only names to fixture.events on import or call. When using
a separate venv, set PARCEL_LEDGER_EVENTS to that same directory. Keep the
directory outside the source tree and check both logs before choosing Run.
"""

import base64
import hashlib
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile, ZipInfo

PACKAGE = "parcel_ledger"
DIST = "parcel_ledger-1.0.0"
# Record module execution even when a tool loads a file directly and its
# subsequent package-relative imports fail. No machinery from hug is needed.
_PROBE = """import os as _os
from pathlib import Path as _Path


def _note(event, name):
    default = _Path(__file__).resolve().parents[DEPTH] / ".parcel-ledger-events"
    folder = _Path(_os.environ.get("PARCEL_LEDGER_EVENTS", default))
    if folder.is_dir():
        with (folder / event).open("a", encoding="utf-8") as log:
            print(name, file=log)


_note("imports", __name__)
"""
FILES = {
    "__init__.py": """from .rates.parcel import quote as calculate_shipping

__all__ = ["calculate_shipping"]
""",
    "rates/__init__.py": "",
    "rates/parcel.py": '''__all__ = ["quote"]


def quote(weight, international=False):
    """Price a parcel in credits.

    Args:
        weight (float): Parcel weight in kilograms.
        international (bool): Ship across a border.

    Returns:
        float: Price in credits.
    """
    _note("calls", __name__ + ".quote")
    return weight * (4.5 if international else 1.25)


def internal_rate():
    _note("calls", __name__ + ".internal_rate")
    return 1.25
''',
    "rates/letters.py": '''

def quote(sheets, priority=False):
    """Price a letter in credits.

    Parameters
    ----------
    sheets : int
        Number of sheets.
    priority : bool, optional
        Use priority mail.

    Returns
    -------
    float
        Price in credits.
    """
    _note("calls", __name__ + ".quote")
    return sheets * 0.25 + (2.0 if priority else 1.0)
''',
    "labels.py": '''

def label(destination, copies=1):
    """Print a destination on separate lines.

    :param destination: Delivery town.
    :type destination: str
    :param copies: Number of labels.
    :type copies: int
    :returns: Printable text.
    :rtype: str
    """
    _note("calls", __name__ + ".label")
    return "\\n".join([destination] * copies)
''',
    "labels.pyi": "def label(destination: str, copies: int = ...) -> str: ...\n",
    "py.typed": "",
    "dispatch.py": '''

def combine(*weights, **options):
    _note("calls", __name__ + ".combine")
    return sum(weights) + options.get("packing", 0)


def deliver(callback):
    """Hand a parcel to another program.

    :type callback: Callable[[str], None]
    """
    _note("calls", __name__ + ".deliver")
    callback("parcel")


def _private():
    _note("calls", __name__ + "._private")
''',
}
for _name, _body in FILES.items():
    if _name.endswith(".py"):
        _depth = _name.count("/") + 2
        FILES[_name] = _PROBE.replace("DEPTH", str(_depth)) + _body


def snapshot(root: Path) -> dict[str, bytes | None]:
    """Compare files and directory entries, including unexpected bytecode."""
    result = {}
    for entry in root.rglob("*"):
        if entry.is_symlink():
            raise ValueError("A fixture entry was replaced with a link.")
        name = entry.relative_to(root).as_posix()
        result[name] = None if entry.is_dir() else entry.read_bytes()
    return result


def _wheel(path: Path) -> None:
    """Write a reproducible pure Python wheel without running a build backend."""
    info = DIST + ".dist-info"
    members = {f"{PACKAGE}/{name}": text for name, text in FILES.items()}
    members[f"{info}/METADATA"] = (
        "Metadata-Version: 2.1\nName: parcel-ledger\nVersion: 1.0.0\n\n"
    )
    members[f"{info}/WHEEL"] = (
        "Wheel-Version: 1.0\nGenerator: parcel-ledger-fixture\n"
        "Root-Is-Purelib: true\nTag: py3-none-any\n"
    )
    record = f"{info}/RECORD"
    lines = []
    with ZipFile(path, "x") as archive:
        for name, text in members.items():
            data = text.encode()
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
            lines.append(f"{name},sha256={digest.decode().rstrip('=')},{len(data)}\n")
            archive.writestr(ZipInfo(name), data)
        archive.writestr(ZipInfo(record), "".join(lines) + f"{record},,\n")


@dataclass(frozen=True)
class Fixture:
    source: Path
    package: Path
    wheel: Path
    installed: Path
    events: Path

    def _read(self, event: str) -> list[str]:
        path = self.events / event
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def imports(self) -> list[str]:
        return self._read("imports")

    def calls(self) -> list[str]:
        return self._read("calls")

    def invoke(self, *, installed: bool = False) -> float:
        """Positive control. Call the known public alias once in a fresh process."""
        root = self.installed if installed else self.source
        before = snapshot(root)
        expected = {name: text.encode() for name, text in FILES.items()}
        if snapshot(root / PACKAGE) != {"rates": None, **expected}:
            raise ValueError("Only invoke an unchanged fixture package.")
        output = subprocess.check_output(
            [
                sys.executable,
                "-ISB",
                "-c",
                (
                    "import sys; sys.path.append(sys.argv[1]); "
                    "from parcel_ledger import calculate_shipping; "
                    "print(calculate_shipping(10, international=True))"
                ),
                str(root),
            ],
            cwd=self.events,
            env={
                **{
                    key: os.environ[key]
                    for key in ("SYSTEMROOT", "WINDIR")
                    if key in os.environ
                },
                "PARCEL_LEDGER_EVENTS": str(self.events),
            },
            timeout=15,
        )
        if snapshot(root) != before:
            raise AssertionError("Invocation changed the library tree.")
        return float(output)


def build(base: Path) -> Fixture:
    """Create fresh source, wheel and sentinel paths without importing the package."""
    base = base.resolve()
    source = base / "source"
    package = source / PACKAGE
    events = base / ".parcel-ledger-events"
    wheel = base / f"{DIST}-py3-none-any.whl"
    source.mkdir()
    events.mkdir()
    for name, text in FILES.items():
        path = package / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
    _wheel(wheel)
    return Fixture(source, package, wheel, base / "installed", events)

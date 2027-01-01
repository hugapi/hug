"""Build an explicit, offline zip for the managed Python Lambda runtime."""

import ast
import base64
import hashlib
import io
import json
import re
import stat
import sys
from importlib import metadata
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

from ._build_id import PARTS

_MAX_ZIP = 50 * 1024**2
_MAX_UNPACKED = 250 * 1024**2
_NATIVE = "_hug_dev/_native.abi3.so"
_DESCRIPTION = "hug-operation.json"
_HANDLER = b"""import json
from pathlib import Path

from hug._execution import handle

spec = json.loads(Path(__file__).with_name("hug-operation.json").read_bytes())


def handler(event, context):
    return handle(spec["source"], spec["operation"], event, spec["contract"])
"""


def _entries(archive):
    """Check names and declared sizes before reading any compressed entry."""
    seen = set()
    total = 0
    for item in archive.infolist():
        name = item.filename
        mode = stat.S_IFMT(item.external_attr >> 16)
        total += item.file_size
        if total >= _MAX_UNPACKED:
            raise ValueError("Keep the expanded Lambda package under 250 MiB.")
        if (
            name != item.orig_filename
            or not re.fullmatch(r"[A-Za-z0-9_+.@/-]+", name)
            or any(
                not part or part.startswith(".") for part in name.rstrip("/").split("/")
            )
            or mode not in (0, stat.S_IFREG, stat.S_IFDIR)
            or item.flag_bits & 1
            or name in seen
        ):
            raise ValueError("Unsafe, duplicate or unsupported archive member.")
        seen.add(name)
        if not item.is_dir():
            yield item


def inspect(archive: bytes) -> dict:
    """List the actual zip inventory without extracting or executing it."""
    if len(archive) > _MAX_ZIP:
        raise ValueError("Keep direct Lambda uploads at or below 50 MiB.")
    try:
        with ZipFile(io.BytesIO(archive)) as package:
            entries = list(_entries(package))
            files = sorted(item.filename for item in entries)
            if (
                _NATIVE not in files
                or package.getinfo("hug_lambda.py").file_size != len(_HANDLER)
                or package.read("hug_lambda.py") != _HANDLER
                or package.getinfo(_DESCRIPTION).file_size > 1024**2
            ):
                raise ValueError("Expected a Hug Lambda package.")
            spec = json.loads(package.read(_DESCRIPTION))
            if (
                spec["source"] not in files
                or not spec["operation"].isidentifier()
                or spec["operation"].startswith("_")
            ):
                raise ValueError("Invalid Lambda operation description.")
    except (BadZipFile, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError("Expected a Hug Lambda package.") from exc
    return {
        "files": files,
        "sha256": hashlib.sha256(archive).hexdigest(),
        "size": len(archive),
        "unpacked": sum(item.file_size for item in entries),
        "runtime": "python3.12",
        "architecture": "x86_64",
        "handler": "hug_lambda.handler",
        "operation": spec["operation"],
        "source": spec["source"],
    }


def _native_check(name, data):
    if not (data[:6] == b"\x7fELF\x02\x01" and data[16:20] == b"\x03\0>\0"):
        raise ValueError(f"{name} requires an x86-64 Linux shared object.")
    # Conservative compatibility screen. Only a runtime test can confirm all dependencies.
    versions = re.findall(rb"\x00GLIBC_(\d+)\.(\d+)(?:\.\d+)?(?=\x00)", data)
    if any((int(major), int(minor)) > (2, 34) for major, minor in versions):
        raise ValueError(
            f"{name} needs a newer glibc than Lambda Python 3.12. "
            "Install a matching manylinux x86_64 wheel built for glibc 2.34 or earlier."
        )


def _runtime():
    # Use RECORD to avoid bundling neighboring files or modified installed code.
    entries = [e for part in PARTS for e in metadata.files(part) or ()]
    for entry in entries:
        name = str(entry)
        if not (
            (
                entry.parent.name in PARTS.values()
                and len(entry.parts) == 2
                and entry.suffix == ".py"
            )
            or name == _NATIVE
            or re.fullmatch(
                r"hug(?:_cli|_dev)?-[^/]+\.dist-info/licenses/(LICENSE|THIRD_PARTY_NOTICES\.txt)",
                name,
            )
        ):
            continue
        data = _read(entry.locate(), 32 * 1024**2)
        digest = (
            base64.urlsafe_b64encode(hashlib.sha256(data).digest())
            .rstrip(b"=")
            .decode()
        )
        if not entry.hash or entry.hash.mode != "sha256" or entry.hash.value != digest:
            raise ValueError(
                f"Changed runtime file {name}. Reinstall a verified Hug wheel."
            )
        if name == _NATIVE:
            _native_check(name, data)
        yield name, data


def _read(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"Choose a regular file up to {limit} bytes for {path.name}.")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Exceeded size limit for {path.name}.")
    return data


def _module(root, path):
    path = root / path
    if not path.is_relative_to(root):
        raise ValueError("Choose a module inside the selected source folder.")
    relative = path.relative_to(root)
    if (
        relative.suffix != ".py"
        or not all(
            part.isidentifier() and part.isascii()
            for part in relative.with_suffix("").parts
        )
        or any((root / parent).is_symlink() for parent in relative.parents)
        or relative.stem in {"credentials", "secrets", "sitecustomize", "usercustomize"}
    ):
        raise ValueError("Choose a plain Python module within the selected folder.")
    return f"_app/{relative.as_posix()}", _read(path, 1024**2)


def _compatible(tag):
    python, abi, platform = tag.split("-")
    if python in {"py3", "py312"} and (abi, platform) == ("none", "any"):
        return True
    if not (
        (python == "cp312" and abi == "cp312")
        or (abi == "abi3" and re.fullmatch(r"cp3(?:[6-9]|1[0-2])", python))
    ):
        return False
    return bool(
        re.fullmatch(r"manylinux(?:2014|_2_(?:1[7-9]|2\d|3[0-4]))_x86_64", platform)
    )


def _dependency(path):
    if path.suffix != ".whl":
        raise ValueError("Pass a trusted local wheel for --wheel.")
    with ZipFile(io.BytesIO(_read(path, _MAX_ZIP))) as wheel:
        entries = list(_entries(wheel))
        manifests = [
            entry
            for entry in entries
            if re.fullmatch(r"[^/]+\.dist-info/WHEEL", entry.filename)
        ]
        if len(manifests) != 1 or manifests[0].file_size > 65536:
            raise ValueError(f"Expected one WHEEL manifest in {path.name}.")
        tags = re.findall(
            r"^Tag: (\S+)", wheel.read(manifests[0]).decode(), re.MULTILINE
        )
        supported = [tag for tag in tags if _compatible(tag)]
        if not supported:
            raise ValueError(
                f"{path.name} requires a Python 3.12 pure or compatible manylinux x86_64 wheel."
            )
        for item in entries:
            name = item.filename
            root = name.split("/")[0].split(".")[0]
            if (
                root in sys.stdlib_module_names
                or root
                in {"_app", "hug_lambda", "sitecustomize", "usercustomize"}
                | set(PARTS.values())
                or ".data/" in name
                or name.endswith(
                    (
                        ".pth",
                        ".pyc",
                        ".pyo",
                        ".pyd",
                        ".dll",
                        ".dylib",
                        ".pem",
                        ".key",
                        ".sqlite",
                        ".sqlite3",
                        ".db",
                    )
                )
                or Path(name).name in {"credentials", "direct_url.json"}
            ):
                raise ValueError(f"Unsupported Lambda wheel member {name}.")
            data = wheel.read(item)
            if name.endswith(".so") or data.startswith(b"\x7fELF"):
                if all(tag.endswith("-any") for tag in supported):
                    raise ValueError(
                        f"Unexpected native code in pure wheel {path.name}."
                    )
                _native_check(name, data)
            yield name, data


def _check_imports(files):
    """Flag obvious omissions without importing application code or resolving dependencies."""
    available = set(sys.stdlib_module_names)
    for name in files:
        root = name.removeprefix("_app/").split("/", 1)[0]
        available.add(root.split(".", 1)[0])
    for name, data in files.items():
        if not name.startswith("_app/"):
            continue
        try:
            module = ast.parse(
                data.decode("utf-8-sig"), filename=name, feature_version=(3, 12)
            )
        except (SyntaxError, ValueError, RecursionError) as error:
            raise ValueError(f"Cannot parse {name} for Lambda Python 3.12.") from error
        # Catch common pasted secrets before a plan ever reaches AWS.
        # This is deliberately conservative, not a comprehensive secret scanner.
        from ._signatures import _sensitive

        for node in ast.walk(module):
            names = []
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = (
                    node.targets if isinstance(node, ast.Assign) else [node.target]
                )
                names = [t.id for t in targets if isinstance(t, ast.Name)]
            elif isinstance(node, ast.keyword) and node.arg:
                names = [node.arg]
            if (
                names
                and isinstance(node.value, ast.Constant)
                and node.value.value
                and any(
                    _sensitive(n)
                    or n.lower() in {"aws_access_key_id", "access_key", "private_key"}
                    for n in names
                )
            ):
                raise ValueError(
                    f"Remove literal credentials from {name} before packaging."
                )
        if re.search(
            rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}", data
        ):
            raise ValueError(
                f"Review possible embedded credentials in {name} before packaging."
            )
        for node in module.body:
            if isinstance(node, ast.Import):
                imports = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    if str(Path(name).parent / "__init__.py") not in files:
                        raise ValueError(
                            f"{name} uses a relative import. Include the package __init__.py with --module."
                        )
                    continue
                imports = [node.module]
            else:
                continue
            for module_name in imports:
                key = module_name.partition(".")[0]
                if key not in available:
                    raise ValueError(
                        f"{name} imports {key}. Include its source with --module or pass a compatible wheel with --wheel."
                    )


def build(source: Path, operation: str, *, modules=(), wheels=()) -> bytes:
    """Ship only the selected file, explicit modules, trusted wheels and Hug runtime."""
    from ._execution import describe

    source = Path(source).absolute()
    root = source.parent
    filename, content = _module(root, source)
    contract = describe(source, operation)
    if _read(source, 1024**2) != content:
        raise ValueError("Source changed during inspection. Rebuild and review.")
    spec = {"operation": operation, "contract": contract, "source": filename}
    files = {
        "hug_lambda.py": _HANDLER,
        _DESCRIPTION: json.dumps(spec, sort_keys=True, allow_nan=False).encode(),
        filename: content,
        **dict(_runtime()),
    }
    if _NATIVE not in files or "_hug_dev/_execution.py" not in files:
        raise ValueError(
            "Install a complete Hug Linux x86_64 wheel for Lambda packaging."
        )
    total = sum(map(len, files.values()))

    def add(name, data):
        nonlocal total
        total += len(data)
        if name in files:
            raise ValueError(f"Duplicate Lambda file {name}.")
        if total >= _MAX_UNPACKED:
            raise ValueError("Keep the expanded Lambda package under 250 MiB.")
        files[name] = data

    for module in modules:
        add(*_module(root, Path(module)))
    for wheel in wheels:
        try:
            for name, data in _dependency(Path(wheel)):
                add(name, data)
        except BadZipFile as exc:
            raise ValueError(f"Invalid dependency wheel {Path(wheel).name}.") from exc
    _check_imports(files)
    result = io.BytesIO()
    with ZipFile(result, "w") as archive:
        for name, data in sorted(files.items()):
            item = ZipInfo(name)
            item.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(item, data, compress_type=ZIP_DEFLATED)
    payload = result.getvalue()
    inspect(payload)
    return payload

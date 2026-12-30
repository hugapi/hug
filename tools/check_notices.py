"""Collect offline notices for Cargo dependencies and the bundled Swagger UI."""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"
TARGETS = (
    "aarch64-apple-darwin",
    "x86_64-apple-darwin",
    "x86_64-pc-windows-msvc",
    "x86_64-unknown-linux-gnu",
)
PRODUCTS = ("hug-cli", "hug-python")
NOTICE = re.compile(
    r"(?:^|[-_.])(?:unlicen[cs]e|licen[cs]es?|copyright|copying|notices?|authors|third[-_]party)(?:$|[-_.])",
    re.IGNORECASE,
)
RUFF_COMMIT = "9c57bfb5156c57d704518ceee4fbbc39545a5ace"
RUFF_SHA = "f8cefa12192e013795946d1156753043cf70aeaf21995c2e0679e6abb7bed54e"
RUFF = {
    "ruff_python_ast",
    "ruff_python_parser",
    "ruff_python_trivia",
    "ruff_source_file",
    "ruff_text_size",
}


def graph(*, root=ROOT, products=PRODUCTS):
    """Resolve products separately to avoid unifying CLI and extension features."""
    selected = {}
    for product in products:
        for target in TARGETS:
            result = subprocess.run(
                [
                    "cargo",
                    "tree",
                    "--offline",
                    "--locked",
                    "--color",
                    "never",
                    "-p",
                    product,
                    "--target",
                    target,
                    "--edges",
                    "normal,no-proc-macro",
                    "--prefix",
                    "none",
                    "--format",
                    "{p}",
                ],
                cwd=root,
                text=True,
                capture_output=True,
                check=False,
                timeout=90,
            )
            if result.returncode:
                raise ValueError(result.stderr.strip() or "Cargo tree failed")
            count = 0
            for line in result.stdout.splitlines():
                if not line.strip():
                    continue
                match = re.fullmatch(r"([\w-]+) v([^ ]+)(?: .*)?", line)
                if not match:
                    raise ValueError(f"Unexpected cargo tree output: {line}")
                key = match.groups()
                selected.setdefault(key, set()).add((product, target))
                count += 1
            if not count:
                raise ValueError(f"No dependency graph for {product} on {target}")
    return selected


def packages(lock, selected, *, products=PRODUCTS):
    found = {}
    for package in lock["package"]:
        name = package["name"]
        key = name, package["version"]
        if key not in selected:
            continue
        if key in found:
            raise ValueError(f"Ambiguous package {key}")
        if "source" not in package and (
            name in products or (ROOT / "crates" / name / "Cargo.toml").is_file()
        ):
            found[key] = None
        elif package.get("source") == REGISTRY and package.get("checksum"):
            found[key] = package["checksum"]
        else:
            raise ValueError(f"Review non-registry dependency {key}")
    if missing := selected.keys() - found.keys():
        raise ValueError(f"Missing from Cargo.lock: {sorted(missing)}")
    return {key: sha for key, sha in found.items() if sha}


def archive(cache, filename, checksum):
    # Cargo may have multiple registry cache directories. Accept only the
    # exact bytes pinned in Cargo.lock, never an unpacked working copy.
    for candidate in sorted(cache.glob(f"*/{filename}")):
        data = candidate.read_bytes()
        if hashlib.sha256(data).hexdigest() == checksum:
            return data
    raise ValueError(
        f"Missing or incorrect checksum for {filename}. Check the Cargo cache."
    )


def ruff_license(name, version, package, vcs):
    if (
        name not in RUFF
        or version != "0.0.25"
        or package.get("repository") != "https://github.com/astral-sh/ruff"
        or package.get("license") != "MIT"
        or vcs.get("git", {}).get("sha1") != RUFF_COMMIT
        or vcs.get("path_in_vcs") != f"crates/{name}"
    ):
        raise ValueError(f"No reviewed notice text for {name} {version}")
    text = (
        (ROOT / "packaging/notices/ruff-LICENSE").read_bytes().replace(b"\r\n", b"\n")
    )
    if hashlib.sha256(text).hexdigest() != RUFF_SHA:
        raise ValueError("Ruff license differs from the reviewed upstream copy")
    return {f"https://github.com/astral-sh/ruff/blob/{RUFF_COMMIT}/LICENSE": text}


def texts(data, name, version):
    """Read license and attribution files at every depth without extracting."""
    prefix = f"{name}-{version}/"
    notices = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as source:
        entries = {}
        for member in source:
            path = member.name.removeprefix(prefix)
            if (
                not member.name.startswith(prefix)
                or ".." in path.split("/")
                or path in entries
            ):
                raise ValueError(f"Unexpected archive member in {prefix}: {path}")
            if not member.isdir():
                entries[path] = member

        def read(path):
            if path not in entries or not entries[path].isfile():
                raise ValueError(f"Missing regular file {prefix}{path}")
            content = source.extractfile(entries[path]).read()
            if not content.strip():
                raise ValueError(f"Empty {prefix}{path}")
            return content

        package = tomllib.loads(read("Cargo.toml").decode())["package"]
        if (package["name"], package["version"]) != (name, version):
            raise ValueError(f"Manifest identity mismatch in {prefix}")
        declared = package.get("license-file")
        if not declared and not package.get("license"):
            raise ValueError(f"Missing license declaration in {prefix}")
        if declared:
            notices[declared] = read(declared)
        for path in sorted(entries):
            if any(NOTICE.search(part) for part in path.split("/")):
                notices[path] = read(path)
        if not notices:
            vcs = json.loads(read(".cargo_vcs_info.json")) if name in RUFF else {}
            notices = ruff_license(name, version, package, vcs)
    return package.get("license") or f"See {declared}", notices


def generate(
    lock,
    selected,
    cache,
    *,
    products=PRODUCTS,
    title="Hug native dependency notices",
    description="Normal Cargo dependencies of the CLI and Python extension across the listed targets.",
):
    products = tuple(products)
    if any(
        product not in products for uses in selected.values() for product, _ in uses
    ):
        raise ValueError("Dependency graph contains an unexpected product")
    checksums = packages(lock, selected, products=products)
    lines = [
        title,
        "=" * len(title),
        "",
        description,
        "Entries describe build inputs. Individual wheels may use only a subset.",
        "License expressions are reproduced from the crate manifests.",
        "Identical notice texts appear once and are referenced by number.",
        "",
    ]
    bodies = {}
    for (name, version), checksum in sorted(checksums.items()):
        filename = f"{name}-{version}.crate"
        data = archive(cache, filename, checksum)
        license_name, notices = texts(data, name, version)
        lines.extend(
            [
                f"{name} {version}",
                f"  License: {license_name}",
                f"  Source: https://static.crates.io/crates/{name}/{filename}",
                f"  SHA-256: {checksum}",
            ]
        )
        for product in products:
            targets = sorted(t for p, t in selected[name, version] if p == product)
            if targets:
                lines.append(f"  {product}: {', '.join(targets)}")
        for path, content in sorted(notices.items()):
            number = bodies.setdefault(content, len(bodies) + 1)
            lines.append(f"  {path} -> Text {number}")
        lines.append("")
    if not bodies:
        raise ValueError("No dependency notices collected")
    for content, number in bodies.items():
        lines.extend([f"===== Text {number} =====", ""])
        lines.extend(line.rstrip(" \t") for line in content.decode().splitlines())
        lines.append("")
    return ("\n".join(lines).rstrip("\n") + "\n").encode()


def swagger_notices():
    directory = ROOT / "crates/hug-python/swagger-ui"
    lines = ["", "===== Swagger UI =====", ""]
    for name in ("README.md", "LICENSE", "NOTICE", "swagger-ui-bundle.js.LICENSE.txt"):
        content = (directory / name).read_text(encoding="utf-8")
        lines.extend(line.rstrip() for line in content.splitlines())
        lines.append("")
    return ("\n".join(lines).rstrip() + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "file",
        type=Path,
        nargs="?",
        default=ROOT / "THIRD_PARTY_NOTICES.txt",
        help="Local notice file to check (default THIRD_PARTY_NOTICES.txt)",
    )
    parser.add_argument(
        "--write", action="store_true", help="Generate the file instead of checking it"
    )
    args = parser.parse_args()
    try:
        lock = tomllib.loads((ROOT / "Cargo.lock").read_text(encoding="utf-8"))
        cache = (
            Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))
            / "registry/cache"
        )
        expected = generate(lock, graph(), cache) + swagger_notices()
        if args.write:
            args.file.write_bytes(expected)
        elif args.file.read_bytes().replace(b"\r\n", b"\n") != expected:
            raise ValueError(
                "Dependency notices differ. Regenerate with --write and review."
            )
        print(
            f"{len(expected):,} bytes   SHA-256 {hashlib.sha256(expected).hexdigest()}"
        )
    except (
        OSError,
        ValueError,
        KeyError,
        tarfile.TarError,
        subprocess.TimeoutExpired,
    ) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

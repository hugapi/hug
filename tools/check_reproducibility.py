"""Compare two builds of one wheel. Only byte-identical archives pass."""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path


def inspect(path):
    with path.open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
        with zipfile.ZipFile(source) as archive:
            entries = {}
            for info in archive.infolist():
                if info.filename in entries:
                    raise ValueError(f"Duplicate ZIP member {info.filename!r}")
                with archive.open(info) as member:
                    digest = hashlib.file_digest(member, "sha256").digest()
                entries[info.filename] = (info, digest)
            if not entries:
                raise ValueError("Empty wheel archive")
            return checksum, entries, archive.comment


def compare(left, right):
    if left.samefile(right) or left.name != right.name or left.suffix != ".whl":
        raise ValueError("Choose distinct wheel builds with the same filename.")
    first, before, comment = inspect(left)
    second, after, new_comment = inspect(right)
    shared = sorted(before.keys() & after.keys())
    attributes = (
        "date_time",
        "external_attr",
        "compress_type",
        "create_system",
        "flag_bits",
        "extra",
        "comment",
    )
    changed = {}
    for key in attributes:
        names = [
            name
            for name in shared
            if getattr(before[name][0], key) != getattr(after[name][0], key)
        ]
        if names:
            changed[key] = names
    return {
        "identical": first == second,
        "sha256": [first, second],
        "shared_entries": len(shared),
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "content_changed": [
            name for name in shared if before[name][1] != after[name][1]
        ],
        "zip_fields_changed": changed,
        "order_changed": [name for name in before if name in after]
        != [name for name in after if name in before],
        "archive_comment_changed": comment != new_comment,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    try:
        report = compare(args.first, args.second)
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))
    return int(not report["identical"])


if __name__ == "__main__":
    raise SystemExit(main())

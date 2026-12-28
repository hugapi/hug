"""Refresh offline proposal metadata from reviewed, local HOPE Git revisions."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path


def inventory(repo, revisions):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args])

    result = {}
    index = {}
    redirects = set()
    for i, rev in enumerate(revisions):
        revision = git("rev-parse", "--verify", f"{rev}^{{commit}}").decode().strip()
        tree = git("ls-tree", "-r", revision, "all", "drafts").decode().splitlines()
        for entry in tree:
            meta, path = entry.split("\t")
            if not meta.startswith("100644") or not re.search(r"/HOPE-\d+-", path):
                continue
            draft = "/HOPE-9999-" in path
            if i and not draft:
                continue
            raw = git("show", f"{revision}:{path}")
            body = raw.decode()
            redirect = re.fullmatch(
                r"# [^\n]+\n\nAccepted as \[.+?\]\(\.\./all/(HOPE-\d+[-\w]+\.md)\)\.\s*",
                body,
            )
            if draft and redirect:
                redirects.add(redirect[1])
                continue
            header = dict(re.findall(r"^\| (\w+): \| (.+?) \|", body, re.MULTILINE))
            if not {"HOPE", "Title", "Type", "Status"} <= header.keys():
                raise ValueError(f"Missing proposal metadata in {path}")
            key = (
                Path(path).stem.removeprefix("HOPE-9999--").lower()
                if draft
                else header["HOPE"]
            )
            if key in result:
                if (
                    not draft
                    or result[key]["sha256"] != hashlib.sha256(raw).hexdigest()
                ):
                    raise ValueError(f"Resolve competing versions of {key}")
                continue
            if draft != (header["Status"] == "Draft") or not Path(path).name.startswith(
                f"HOPE-{header['HOPE']}-"
            ):
                raise ValueError(path)
            result[key] = {
                "title": header["Title"],
                "status": header["Status"],
                "type": header["Type"],
                "revision": revision,
                "path": path,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "sections": re.findall(r"^## (.+)", body, re.MULTILINE),
            }
            if key == "0":
                for number, title, file, kind, status in re.findall(
                    r"^\| (\d+) \| \[(.*?)\]\((.*?)\) \| (.*?) \| (.*?) \|$",
                    body,
                    re.MULTILINE,
                ):
                    if number in index:
                        raise ValueError(f"Duplicate index entry {number}")
                    index[number] = (title, file, kind, status)
    numbered = {
        k: (v["title"], Path(v["path"]).name, v["type"], v["status"])
        for k, v in result.items()
        if k.isdigit()
    }
    if not index or numbered != index:
        raise ValueError("HOPE 0 and canonical numbered proposals disagree")
    if redirects - {
        file for _, file, _, status in numbered.values() if status == "Accepted"
    }:
        raise ValueError("Draft redirect has no accepted target")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument(
        "revisions",
        nargs="+",
        help="Numbered corpus followed by additional draft sources",
    )
    args = parser.parse_args()
    print(
        json.dumps(inventory(args.repo, args.revisions), indent=2, ensure_ascii=False)
    )

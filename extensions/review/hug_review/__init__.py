"""Optional provider boundary. No source text crosses it."""

import argparse
import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path

from hug.extensions import Kind, select


def preview(report):
    if not isinstance(report, dict) or not isinstance(report.get("findings"), list):
        raise ValueError("Pipe a readability JSON report")  # noqa: TRY004 - invalid JSON input
    codes = set()
    for row in report["findings"]:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or not re.fullmatch("HFR0(0[1-9]|10)", row["id"])
        ):
            raise ValueError("Unknown finding")
        codes.add(row["id"])
    return json.dumps(
        {
            "rules": sorted(codes),
            "task": "Ask a maintainer one verification question per Hug rule.",
        },
        sort_keys=True,
    )


def fake(payload):
    return [
        f"{rule}: Which test would disprove this concern?"
        for rule in json.loads(payload)["rules"]
    ]


def dispatch(payload, confirmation, provider, destination="fake"):
    fingerprint = hashlib.sha256((destination + "\n" + payload).encode()).hexdigest()
    if confirmation is None:
        return {
            "destination": destination,
            "payload": json.loads(payload),
            "confirm": fingerprint,
        }
    if confirmation != fingerprint:
        raise ValueError("Context changed. Preview again.")
    return {"untrusted": provider(payload)}


def review(args):
    parser = argparse.ArgumentParser(prog="hug ai_review", allow_abbrev=False)
    parser.add_argument("--confirm")
    options = parser.parse_args(args)
    config = tomllib.loads(Path("pyproject.toml").read_text("utf8"))["tool"]["hug"]
    authoring = config.get("authoring", {})
    settings = authoring.get("review", {}) if isinstance(authoring, dict) else None
    if not isinstance(settings, dict):
        raise ValueError("Use [tool.hug.authoring.review]")  # noqa: TRY004 - invalid configuration
    provider = settings.get("provider", "fake")
    if provider == "fake":
        provider = "hug-review:offline_questions"
    if not isinstance(provider, str) or provider.count(":") != 1:
        raise ValueError("Choose distribution:function")
    distribution, name = provider.split(":")
    if distribution not in config["extensions"]["enabled"]:
        raise ValueError("Explicitly enable the review provider distribution")
    (hook,) = select(Kind.FUNCTION, distribution, (name,))
    destination = f"{provider} ({hook.target})"
    raw = sys.stdin.read(1048577)
    if len(raw) > 1048576:
        raise ValueError("Select a smaller report")
    payload = preview(json.loads(raw))

    def invoke(context):
        return hook.load()(context)

    print(json.dumps(dispatch(payload, options.confirm, invoke, destination)))

"""Optional provider boundary. No source text crosses it."""

import argparse
import hashlib
import json
import sys
import tomllib
from pathlib import Path

from hug.authoring import explain
from hug.extensions import Kind, select


def preview(report):
    if not isinstance(report, dict) or not isinstance(report.get("findings"), list):
        raise ValueError("Pipe a readability JSON report")  # noqa: TRY004 - invalid JSON input
    rules = {}
    for row in report["findings"]:
        if not isinstance(row, dict) or "id" not in row:
            raise ValueError("Expected a readability finding with an id")
        # Discard even apparently harmless report text. Anyone can pipe JSON.
        rules[row["id"]] = explain(row["id"])
    return json.dumps(
        {
            "rules": rules,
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
    parser.add_argument("--local-socket", type=Path)
    parser.add_argument("--model")
    options = parser.parse_args(args)
    config = tomllib.loads(Path("pyproject.toml").read_text("utf8"))["tool"]["hug"]
    authoring = config.get("authoring", {})
    settings = authoring.get("review", {}) if isinstance(authoring, dict) else None
    if not isinstance(settings, dict):
        raise ValueError("Use [tool.hug.authoring.review]")  # noqa: TRY004 - invalid configuration
    provider = settings.get("provider", "fake")
    raw = sys.stdin.read(1048577)
    if len(raw) > 1048576:
        raise ValueError("Select a smaller report")
    payload = preview(json.loads(raw))

    if provider == "local":
        address = options.local_socket
        if (
            not options.model
            or address is None
            or not address.is_absolute()
            or not address.is_socket()
        ):
            raise ValueError(
                "Choose --model NAME and --local-socket /absolute/path.sock"
            )
        info = address.stat()
        destination = f"{address} ({info.st_dev},{info.st_ino})"
        payload = json.dumps(
            {
                "model": options.model,
                "messages": [{"role": "user", "content": payload}],
                "max_tokens": 384,
            },
            sort_keys=True,
        )

        def invoke_local(context):
            from .local import ask

            return ask(address, context)

        print(json.dumps(dispatch(payload, options.confirm, invoke_local, destination)))
        return
    if options.model is not None or options.local_socket is not None:
        raise ValueError("Choose provider = 'local' for local socket review")
    if provider == "fake":
        provider = "hug-review:offline_questions"
    if not isinstance(provider, str) or provider.count(":") != 1:
        raise ValueError("Choose distribution:function")
    distribution, name = provider.split(":")
    if distribution not in config["extensions"]["enabled"]:
        raise ValueError("Explicitly enable the review provider distribution")
    (hook,) = select(Kind.FUNCTION, distribution, (name,))
    destination = f"{provider} ({hook.target})"

    def invoke(context):
        return hook.load()(context)

    print(json.dumps(dispatch(payload, options.confirm, invoke, destination)))

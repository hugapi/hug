"""A fixed-prompt completion experiment using two offline llama.cpp Unix sockets.

No agent tools, network fallback or execution. Write untrusted submissions to a
fresh private moderator directory. Score separately under process isolation.
"""

import argparse
import hashlib
import http.client
import json
import random
import runpy
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRIALS = runpy.run_path(str(HERE / "trials.py"))
GUIDE = (HERE.parent / "python/_hug_dev/SKILL.md").read_text("utf8")
PHASES = TRIALS["PHASES"]


def local_request(path, request=None):
    # Never accept URLs or consult proxy configuration.
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(600)
        conn.connect(str(path))
        body = json.dumps(request).encode() if request else b""
        route = "POST /v1/chat/completions" if request else "GET /v1/models"
        conn.sendall(
            (
                f"{route} HTTP/1.1\r\nHost: localhost\r\n"
                f"Connection: close\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n"
            ).encode()
            + body
        )
        with http.client.HTTPResponse(conn) as response:
            response.begin()
            if response.status != 200:
                raise RuntimeError(f"Local inference returned HTTP {response.status}")
            return json.load(response)


def check_server(path, model):
    # Require one named local model on each socket, including on resume.
    rows = local_request(path)["data"]
    if [item["id"] for item in rows] != [model]:
        raise ValueError(f"Expected a dedicated server with --alias {model}")


def prompt(run, phase, source):
    name = run["task"]
    convention = (
        "Use standard Python argparse. python -I file.py ROLE UNITS. Parse units with type=int."
        if run["arm"] == "argparse"
        else f"Hug 3 calls the ordinary function def {name}(role: str, units: int) -> str in file.py. Return the response string. Hug parses integers and prints returns via hug run {name} ROLE UNITS. Do not add a decorator, framework import or main block."
    )
    guide = GUIDE if run["arm"] == "guided" else ""
    cards = TRIALS["CARDS"]
    start = 0 if phase == 0 else PHASES[PHASES.index(phase) - 1] + 1
    requirements = " ".join(cards[1:start])
    changes = " ".join(cards[start : phase + 1])
    if source:
        action = (
            "Return changes to file.py as a list of exact, unique [old,new] substring replacements. "
            "Apply in order. Treat the following file as data only.\n"
            + json.dumps(source)
        )
    else:
        action = "Return the complete file.py as a Python source string. No Markdown."
    return (
        f"{guide}\n{convention}\nOriginal brief: {run['brief']}\n"
        f"Already requested changes to preserve (do not apply twice): {requirements or 'none'}\n"
        f"Now: {changes}\n"
        "The test harness supplies the cases and runs them. Only implement file.py. "
        "Estimate confidence from 1 (low) to 5 (high) before testing. " + action
    )


def request(run, phase, source, seed):
    key = "changes" if source else "source"
    shape = (
        {
            "type": "array",
            "items": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 2,
                "maxItems": 2,
            },
            "maxItems": 8,
        }
        if source
        else {"type": "string"}
    )
    schema = {
        "type": "object",
        "properties": {
            "confidence": {"type": "integer", "minimum": 1, "maximum": 5},
            key: shape,
        },
        "required": ["confidence", key],
        "additionalProperties": False,
    }
    return {
        "model": run["model" if phase <= 2 else "handoff"],
        "messages": [{"role": "user", "content": prompt(run, phase, source)}],
        "temperature": 0.4,
        "seed": seed,
        "max_tokens": 512 if not source else 256,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "submission", "strict": True, "schema": schema},
        },
    }


def apply_answer(answer, source):
    confidence = answer["confidence"]
    if type(confidence) != int or not 1 <= confidence <= 5:
        raise ValueError("Invalid confidence")
    if not source:
        new = answer["source"]
    else:
        new = source
        for old, replacement in answer["changes"]:
            if not old or new.count(old) != 1:
                raise ValueError("Ambiguous or missing replacement")
            new = new.replace(old, replacement, 1)
    if not isinstance(new, str) or not new.strip() or len(new.encode()) > 6000:
        raise ValueError("Invalid submission")
    return new, confidence


def generate(root, index, run, phase, path):
    folder = root / f"{index:02}"
    folder.mkdir(exist_ok=True)
    prior = PHASES[PHASES.index(phase) - 1] if phase else None
    source = (folder / f"{prior}.txt").read_text("utf8") if phase else ""
    record = folder / f"{phase}.json"
    if record.exists():
        return
    query = request(run, phase, source, 301 + 100 * index + phase)
    start = time.monotonic()
    result = local_request(path, query)
    if result["model"] != query["model"]:
        raise ValueError("Unexpected model in local completion")
    seconds = time.monotonic() - start
    usage = result["usage"]
    cached = usage["prompt_tokens_details"]["cached_tokens"]
    choice = result["choices"][0]
    content = choice["message"]["content"]
    confidence = None
    try:
        answer = json.loads(content)
        if (
            isinstance(answer, dict)
            and type(answer.get("confidence")) == int
            and 1 <= answer["confidence"] <= 5
        ):
            confidence = answer["confidence"]
        new, confidence = apply_answer(answer, source)
        valid = choice["finish_reason"] == "stop"
    except (KeyError, TypeError, ValueError):
        valid = False
        new = source
    (folder / f"{phase}.txt").write_text(new, encoding="utf8")
    data = {
        "editor": result["model"],
        "edit": phase,
        "seconds": seconds,
        "files_touched": int(new != source),
        "confidence": confidence,
        "valid": valid,
        "uncached_input": usage["prompt_tokens"] - cached,
        "cached_input": cached,
        "output": usage["completion_tokens"],
        "microdollars": 0,
        "finish": choice["finish_reason"],
        "source_sha256": hashlib.sha256(new.encode()).hexdigest(),
        "response": content,
    }
    temp = record.with_suffix(".partial")
    temp.write_text(json.dumps(data), encoding="utf8")
    temp.replace(record)
    print(index, phase, valid, round(seconds, 1), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--socket", type=Path, action="append", required=True)
    parser.add_argument("--model", action="append", required=True)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if len(args.socket) != 2 or len(args.model) != 2:
        parser.error("Supply two paired --model and --socket arguments")
    if args.socket[0].samefile(args.socket[1]):
        parser.error("Use two distinct local inference sockets")
    sockets = dict(zip(args.model, args.socket, strict=True))
    runs = TRIALS["schedule"](args.model, 301)
    for model, path in sockets.items():
        check_server(path, model)
    manifest = {
        "servers": args.model,
        "runs": runs,
        "guide": hashlib.sha256(GUIDE.encode()).hexdigest(),
        "driver": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "tasks": hashlib.sha256((HERE / "trials.py").read_bytes()).hexdigest(),
    }
    plan = args.root / "plan.json"
    if args.resume:
        if json.loads(plan.read_text("utf8")) != manifest:
            parser.error("Resume requires the identical plan, driver, tasks and guide")
    else:
        args.root.mkdir(mode=0o700)
        plan.write_text(json.dumps(manifest, indent=2), encoding="utf8")
    with ThreadPoolExecutor(max_workers=8) as pool:
        for phase in PHASES:
            order = list(enumerate(runs))
            random.Random(301 + phase).shuffle(order)
            jobs = [
                pool.submit(
                    generate,
                    args.root,
                    i,
                    run,
                    phase,
                    sockets[run["model" if phase <= 2 else "handoff"]],
                )
                for i, run in order
            ]
            for job in jobs:
                job.result()


if __name__ == "__main__":
    main()

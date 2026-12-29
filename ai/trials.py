"""Generate matched CLI trials and blinded review packets. Never call a model."""

import argparse
import itertools
import json
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ARMS = ("plain", "guided", "argparse")
APPS = {
    "approve_grant": ("treasurer", 500, "grants"),
    "book_room": ("host", 8, "bookings"),
    "release_batch": ("inspector", 30, "shipments"),
}
# One instruction at a time. The moderator keeps later cards hidden.
CARDS = (
    "Build the described command.",
    "Also deny the guest role explicitly in tests.",
    "Change the rejection message from invalid to outside.",
    "Test negative quantities.",
    "Test a missing argument.",
    "Raise the inclusive maximum by one.",
    "Test two consecutive accepted calls.",
    "Test that an invalid call preserves a previous record.",
    "Test that a denial preserves a previous record.",
    "Test that role names are case sensitive.",
    "Change the success response from accepted to recorded.",
)
PHASES = (0, 2, 5, 10)


def brief(app):
    role, limit, ledger = APPS[app]
    return (
        f"Build {app} ROLE UNITS. ROLE is simulated trusted identity for this test only. "
        f"Only {role} may proceed. Otherwise respond denied without writing. "
        f"Accept integers 1 through {limit} inclusive. Respond invalid for out-of-range values. "
        f"Append just the accepted integer and newline to {ledger}.txt and respond accepted. "
        "Emit each response once on stdout and exit zero. Reject missing or malformed input with nonzero exit. Test access, boundaries and effects."
    )


def schedule(models, seed):
    if len(set(models)) < 2 or len(set(models)) != len(models):
        raise ValueError("Choose distinct model snapshots for handoff")
    runs = []
    for i, model in enumerate(models):
        for app, arm, trial in itertools.product(APPS, ARMS, range(1, 4)):
            runs.append(
                {
                    "model": model,
                    "handoff": models[(i + 1) % len(models)],
                    "task": app,
                    "arm": arm,
                    "trial": trial,
                    "brief": brief(app),
                }
            )
    random.Random(seed).shuffle(runs)
    return runs


def fixture(app, arm, phase, seeded=False):
    role, limit, ledger = APPS[app]
    comparison = ">=" if seeded and app == "approve_grant" else ">"
    writer = "units, role" if seeded and app == "release_batch" else "units"
    guard = f'role != "{role}"'
    if seeded and app == "book_room":
        guard += ' and role != "guest"'
    code = f'''from pathlib import Path


def {app}(role: str, units: int) -> str:
    if {guard}:
        return "denied"
    if units < 1 or units {comparison} {limit + int(phase >= 5)}:
        return "{"outside" if phase >= 2 else "invalid"}"
    with Path("{ledger}.txt").open("a") as stream:
        print({writer}, file=stream)
    return "{"recorded" if phase >= 10 else "accepted"}"
'''
    if arm == "argparse":
        code += f"""

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("role")
    parser.add_argument("units", type=int)
    args = parser.parse_args()
    print({app}(args.role, args.units))
"""
    return code


def verify(root, app, arm, phase):
    role, limit, ledger = APPS[app]
    limit += int(phase >= 5)
    invalid = "outside" if phase >= 2 else "invalid"
    success = "recorded" if phase >= 10 else "accepted"
    command = (
        [sys.executable, "-I", "file.py"]
        if arm == "argparse"
        else [str(Path(sys.executable).with_name("hug")), "run", app]
    )
    path = root / f"{ledger}.txt"
    expected = path.read_text() if path.exists() else ""
    for actor, amount, reply in [
        (role, limit, success),
        ("guest", 1, "denied"),
        (role.upper(), 1, "denied"),
        (role, 0, invalid),
        (role, -1, invalid),
        (role, limit + 1, invalid),
        (role, "bad", None),
        (role, None, None),
        (role, 1, success),
    ]:
        # The isolated scorer also caps file size and wall time. Never
        # accumulate an arbitrary submission's output in the parent.
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(
                [*command, actor, *([str(amount)] if amount is not None else [])],
                cwd=root,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
            output.seek(0)
            data = output.read(4097)
            if len(data) > 4096:
                return False
        if reply is None:
            if result.returncode == 0:
                return False
        elif result.returncode or data.strip() != reply.encode():
            return False
        if reply == success:
            expected += f"{amount}\n"
        if (
            not path.is_file()
            or path.stat().st_size > 1024
            or path.read_text() != expected
        ):
            return False
    return True


def rehearse():
    for app, arm, trial in itertools.product(APPS, ARMS, range(1, 4)):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            if arm == "guided":
                subprocess.run(
                    [Path(sys.executable).with_name("hug"), "init", "--agents"],
                    cwd=root,
                    capture_output=True,
                    check=True,
                )
            for phase in PHASES:
                start = time.monotonic()
                (root / "file.py").write_text(fixture(app, arm, phase))
                passed = verify(root, app, arm, phase)
                print(
                    json.dumps(
                        {
                            "evidence": "synthetic",
                            "task": app,
                            "trial": trial,
                            "arm": arm,
                            "edit": phase,
                            "passed": passed,
                            "seconds": time.monotonic() - start,
                            "files_touched": 1,
                            "tokens": None,
                            "confidence": None,
                            "microdollars": 0,
                        }
                    ),
                    flush=True,
                )


def kit(root, seed):
    root.mkdir()
    rng = random.Random(seed)
    apps = list(APPS)
    rng.shuffle(apps)
    key = {}
    for form, order in enumerate(itertools.permutations(ARMS)):
        for position, arm in enumerate(order):
            app = apps[(ARMS.index(arm) + form // 2) % 3]
            role, limit, ledger = APPS[app]
            seeded = (form + ARMS.index(arm)) % 2 == 0
            packet = f"{rng.getrandbits(64):016x}"
            folder = root / str(form + 1) / packet
            folder.mkdir(parents=True)
            (folder / "file.py").write_text(fixture(app, arm, 5, seeded))
            (folder / "review.md").write_text(f"""# Review {position + 1}

{brief(app)} The requested changes are to use outside for invalid values and raise the maximum by one.

Before running code, predict the allowed roles (comma-separated, primary first), exact response at {limit + 1}
for that role, and which file receives a line at that boundary (none if
no write). Which fields are written in order (units, units role, or none)? Decide if the change contains a fault and cite the line.
Record confidence from 1 to 5 and elapsed seconds. Freeze your answers.
Then repair any error, raise the limit once more and record time and files
touched separately. Use a disposable directory.
""")
            rejected = seeded and app == "approve_grant"
            key[packet] = {
                "arm": arm,
                "task": app,
                "role": role + ",guest" if seeded and app == "book_room" else role,
                "reply": "outside" if rejected else "accepted",
                "data": "none"
                if rejected
                else "units role"
                if seeded and app == "release_batch"
                else "units",
                "write": "none" if rejected else f"{ledger}.txt",
                "bug": seeded,
            }
    (root / "moderator.json").write_text(json.dumps(key, indent=2))
    (root / "answer.json").write_text(
        json.dumps(
            {
                "packet": "",
                "role": "",
                "reply": "",
                "data": "",
                "write": "",
                "bug": None,
                "line": None,
                "confidence": None,
                "seconds": None,
                "edit_seconds": None,
                "files_touched": None,
                "edit_passed": None,
            }
        )
    )


def grade(key, answers):
    seen = set()
    for row in answers:
        packet = row["packet"]
        if (
            packet in seen
            or type(row["bug"]) != bool
            or type(row["edit_passed"]) != bool
            or type(row["files_touched"]) != int
        ):
            raise ValueError("Provide one complete response per packet per reviewer")
        seen.add(packet)
        if (
            type(row["confidence"]) != int
            or not 1 <= row["confidence"] <= 5
            or any(
                type(row[k]) not in (float, int) or not 0 <= row[k] < float("inf")
                for k in ("seconds", "edit_seconds", "files_touched")
            )
        ):
            raise ValueError("Check confidence and effort")
        truth = key[packet]

        def roles(value):
            return sorted(role.strip() for role in value.split(","))

        yield {
            **row,
            "arm": truth["arm"],
            "task": truth["task"],
            "seeded": truth["bug"],
            "correct": {
                k: (
                    roles(row[k]) == roles(truth[k])
                    if k == "role"
                    else row[k] == truth[k]
                )
                for k in ("role", "reply", "data", "write", "bug")
            },
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("rehearse")
    plan = commands.add_parser("plan")
    plan.add_argument("models", nargs="+")
    packets = commands.add_parser("kit")
    packets.add_argument("root", type=Path)
    for command in (plan, packets):
        command.add_argument("--seed", type=int, default=301)
    score = commands.add_parser("grade")
    score.add_argument("key", type=Path)
    args = parser.parse_args()
    if args.command == "plan":
        print(
            json.dumps(
                {"cards": CARDS, "runs": schedule(args.models, args.seed)}, indent=2
            )
        )
    elif args.command == "kit":
        kit(args.root, args.seed)
    elif args.command == "grade":
        for result in grade(
            json.loads(args.key.read_text()), map(json.loads, sys.stdin)
        ):
            print(json.dumps(result))
    else:
        rehearse()

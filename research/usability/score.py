"""Summarize the five first-exposure Hug sessions without printing individual rows."""

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path
from typing import NamedTuple

PLANNED = 5
LIMIT = {"A": 300, "B": 300, "C": 600}
STATUSES = {"pass", "fail", "timeout", "assisted", "stopped", "unverified"}


class Card(NamedTuple):
    status: str
    first: bool
    full: bool
    known: bool


def seconds(value):
    if not value:
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError
    return number


def read_sessions(stream):
    reader = csv.DictReader(stream, strict=True)
    header = Path(__file__).with_name("scores.csv").read_text().strip().split(",")
    if reader.fieldnames != header:
        raise ValueError
    people = {}
    for row in reader:
        if None in row or None in row.values():
            raise ValueError
        row = {k: v.strip() for k, v in row.items()}
        task = row["task"].upper()
        if (
            task not in LIMIT
            or row["check"]
            or row["cohort"].lower() != "primary"
            or row["stack"].lower() != "hug"
            or row["visit"] != "1"
            or row["starting_point"].lower() != "empty"
            or row["ai_tokens"]
        ):
            continue
        person = row["study_id"]
        cards = people.setdefault(person, {})
        status = row["status"].lower()
        if (
            not person
            or len(people) > PLANNED
            or task in cards
            or status not in STATUSES
        ):
            raise ValueError
        elapsed = seconds(row["elapsed_s"])
        first = seconds(row["first_result_s"])
        if first is not None and elapsed is not None and first > elapsed:
            raise ValueError
        if (
            status == "pass"
            and (row["checks_attempted"] or row["checks_passed"])
            and not (0 < int(row["checks_passed"]) == int(row["checks_attempted"]))
        ):
            raise ValueError
        # An observed first result may precede failure of a later check.
        first_on_time = (
            first is not None
            and first <= LIMIT[task]
            and status in ("pass", "fail", "timeout")
        )
        full = status == "pass" and elapsed is not None and elapsed <= LIMIT[task]
        known = status in ("timeout", "fail") or (
            status == "pass" and elapsed is not None
        )
        if task == "A" and status == "pass" and first is None:
            known = False
        cards[task] = Card(status, first_on_time, full, known)
    return people.values()


def summarize(stream):
    sessions = read_sessions(stream)
    report = {"planned": PLANNED, "observed": len(sessions), "threshold": "unmeasured"}
    if not sessions:
        return report

    for task in LIMIT:
        rows = [cards[task] for cards in sessions if task in cards]
        full = sum(row.full for row in rows)
        report[task] = {
            "full_on_time": full,
            "incomplete": PLANNED - full,
            "missing": PLANNED - len(rows),
            "statuses": Counter(row.status for row in rows),
        }
        if task != "C":
            report[task]["first_on_time"] = sum(row.first for row in rows)

    paired = sum(
        "A" in c and "B" in c and c["A"].first and c["B"].full for c in sessions
    )
    known = sum(
        "A" in c and "B" in c and c["A"].known and c["B"].known for c in sessions
    )
    report.update(same_person=paired, unresolved=PLANNED - known)
    if known == PLANNED:
        report["threshold"] = "met" if paired >= 4 else "not_met"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="Private copy of scores.csv")
    args = parser.parse_args()
    try:
        with args.csv.open(encoding="utf-8-sig", newline="") as stream:
            report = summarize(stream)
    except (OSError, ValueError, csv.Error):
        parser.error(
            "Cannot score. Check the file, CSV header, cohort size, duplicate cards, status and timings."
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

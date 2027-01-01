"""Shared public JSON draft state for the terminal and native example editors."""

import json
import re

from . import _example_suite


class Refused(ValueError):
    pass


class Draft:
    def choices(self, target, report, cases, stub):
        self.target = ascii(target)
        self.fields = report["fields"]
        self.stub = stub
        options = ["New example"]
        saved = []
        # Only offer companion return assertions with the stable ID used by
        # authoring. Never rewrite inline declarations or drop distinct IDs.
        scalar = (
            case
            for case in report["examples"]["cases"]
            if case["source"] == "companion"
        )
        for index, case in enumerate(scalar):
            if (
                case["id"] == case.get("name")
                and case["expectation"]["kind"] == "returns"
                and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", case["id"])
            ):
                options.append("Scalar / " + case["name"])
                saved.append((index, case, False))
        for index, case in enumerate(cases):
            if "name" in case:
                options.append("Interfaces / " + case["name"])
                saved.append((index, case, True))
        self.saved = saved
        return options

    def select(self, choice):
        self.index = None
        self.suite = False
        self.values = {"Name": "", "Expected JSON": "", "Adapters": ""}
        inputs = {}
        if choice:
            self.index, case, self.suite = self.saved[choice - 1]
            inputs = case["inputs"]
            self.values.update(
                {
                    "Name": case["name"],
                    "Expected JSON": json.dumps(
                        case["expect"] if self.suite else case["expectation"]["value"]
                    ),
                    "Adapters": " ".join(case.get("adapters", [])),
                }
            )
        for field in self.fields:
            key = field["name"]
            self.values[("input", key)] = (
                json.dumps(inputs[key]) if key in inputs else ""
            )

    def parse(self, parse):
        name = self.values["Name"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", name):
            raise ValueError(
                "Use 1-80 letters, digits, _ or -, starting with a letter or digit."
            )
        inputs = {}
        try:
            for field in self.fields:
                key = field["name"]
                value = parse(self.values[("input", key)], not field["required"])
                if value is not ...:
                    inputs[key] = value
            key = "Expected JSON"
            expected = parse(self.values[key])
        except ValueError as exc:
            raise ValueError(f"{key}: {exc}") from exc
        choices = self.values["Adapters"].strip()
        return (
            {
                "name": name,
                "inputs": inputs,
                "expect": expected,
                "adapters": _example_suite.adapter_choices(choices),
            },
            self.index,
            self.suite or bool(choices),
        )

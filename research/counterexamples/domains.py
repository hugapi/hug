"""Deliberately small search space. Only synthetic integers and booleans."""

from dataclasses import dataclass
from random import Random


@dataclass
class Domain:
    kind: type
    low: int
    high: int
    outside: list
    choices: list

    def accepts(self, value):
        return (
            type(value) is self.kind
            and self.low <= value <= self.high
            and (not self.choices or value in self.choices)
        )

    def draw(self, rng):
        if self.choices:
            return rng.choice(self.choices)
        return self.kind(rng.randint(self.low, self.high))

    def smaller(self, value):
        if self.choices:
            yield from self.choices[: self.choices.index(value)]
            return
        anchor = min(self.high, max(self.low, 0))
        step = 1 if value > anchor else -1
        for n in (anchor, anchor + step, (value + anchor) // 2, value - step):
            if self.low <= n <= self.high and abs(n) < abs(value):
                yield self.kind(n)


def domain(field, values):
    limits = field.get("bounds", {}).get("limits", {})
    kind = {"int": int, "bool": bool}[field["type"]]
    low, high = (0, 1) if kind is bool else (-100, 100)
    outside = []
    for key, bound in limits.items():
        if type(bound) is not int or abs(bound) > 10**12:
            raise ValueError
        if key in ("ge", "gt"):
            low = bound + (key == "gt")
            outside.append(low - 1)
        elif key in ("le", "lt"):
            high = bound - (key == "lt")
            outside.append(high + 1)
        else:
            raise ValueError
    if limits and not limits.keys() & {"le", "lt"}:
        high = max(high, low + 100)
    if limits and not limits.keys() & {"ge", "gt"}:
        low = min(low, high - 100)
    if low > high:
        raise ValueError
    result = Domain(kind, low, high, outside, [])
    if field["name"] in values:
        choices = values[field["name"]]
        if type(choices) is not list or not 1 <= len(choices) <= 64:
            raise ValueError
        if not all(result.accepts(v) for v in choices):
            raise ValueError
        result.choices = choices
    return result


def candidates(domains, examples, seed, budget, reject):
    base = {k: d.choices[0] if d.choices else d.kind(d.low) for k, d in domains.items()}
    if reject:
        for key, d in domains.items():
            for value in d.outside:
                yield base | {key: value}, key
        return
    yield base, None
    yield (
        {k: d.choices[-1] if d.choices else d.kind(d.high) for k, d in domains.items()},
        None,
    )
    for example in examples:
        if (
            example["source"] in ("decorator", "companion")
            and example["expectation"]["kind"] == "returns"
        ):
            inputs = example["inputs"]
            if inputs.keys() == domains.keys() and all(
                d.accepts(inputs[k]) for k, d in domains.items()
            ):
                yield inputs, None
    rng = Random(seed)
    for _ in range(budget * 2):
        yield {key: d.draw(rng) for key, d in domains.items()}, None

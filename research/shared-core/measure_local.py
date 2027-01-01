"""What a local call costs today, and what its checks alone would cost.

Run it where full Hug is installed: python -I measure_local.py
`prepared` checks the same things by hand, with everything decided once. It is
a floor for a Python implementation, not a proposal.
"""

import statistics
import time

import hug

SAMPLES, CALLS = 30, 1000


def double(count: int) -> int:
    return count * 2


def small(count):
    return count < 100


def even(result):
    return result % 2 == 0


@hug.local()
@hug.require(small, field="count", message="Use a smaller count.")
@hug.ensure(even)
def checked(count: int) -> int:
    return count * 2


def prepared(**given):
    if given.keys() != {"count"}:
        raise hug.InputError("count", "Provide a count.")
    count = given["count"]
    if type(count) is not int:
        raise hug.InputError("count", "Use an integer.")
    if not small(count=count):
        raise hug.InputError("count", "Use a smaller count.")
    result = double(count=count)
    if type(result) is not int or not even(result):
        raise RuntimeError("The result is withheld.")
    return result


def cost(function):
    times = []
    for _ in range(SAMPLES):
        start = time.perf_counter()
        for _ in range(CALLS):
            function(count=2)
        times.append((time.perf_counter() - start) / CALLS * 1e6)
    return statistics.median(times)


if __name__ == "__main__":
    assert checked(count=2) == prepared(count=2) == 4
    for function in (double, prepared, checked):
        print(f"{function.__name__:10}{cost(function):8.2f} microseconds")

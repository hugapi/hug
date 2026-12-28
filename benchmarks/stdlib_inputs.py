"""Exercise selected forms through the installed explorer and isolated worker."""

import math

from hug._explorer import Explorer


def cases():
    yield "decimal", "Context.add", {"x": "0.10", "y": "0.2"}, "0.30"
    yield "decimal", "Context.power", {"a": "2.5", "b": "2"}, "6.25"
    yield (
        "decimal",
        "Decimal.quantize",
        {
            "new.value": "1.225",
            "exp": "0.01",
            "context": '{"prec":4,"rounding":"ROUND_HALF_UP"}',
        },
        "1.23",
    )
    yield (
        "decimal",
        "Decimal.fma",
        {"new.value": "0.1", "other": "0.2", "third": "0.03"},
        "0.05",
    )
    yield "fractions", "Fraction", {"numerator": "0.1"}, "1/10"
    yield "fractions", "Fraction", {"numerator": "2", "denominator": "3"}, "2/3"
    yield "fractions", "Fraction.from_decimal", {"dec": "0.125"}, "1/8"
    yield (
        "datetime",
        "datetime.combine",
        {"date": "2024-02-29", "time": "12:30", "tzinfo": "+05:30"},
        "2024-02-29 12:30:00+05:30",
    )
    yield "datetime", "time.isoformat", {"new.tzinfo": "UTC"}, "00:00:00+00:00"
    yield "datetime", "timezone", {"offset": "+05:30"}, "UTC+05:30"
    for method, expected in (
        ("dst", None),
        ("tzname", "UTC"),
        ("utcoffset", "0:00:00"),
    ):
        yield (
            "datetime",
            "timezone." + method,
            {"new.offset": "UTC", "dt": "null"},
            expected,
        )
    yield (
        "statistics",
        "NormalDist.overlap",
        {"other": '{"mu":1,"sigma":1}'},
        math.erfc(0.5 / math.sqrt(2)),
    )


def rejected():
    yield "decimal", "Context.add", {"x": "1+1", "y": "0"}, "x"
    yield (
        "decimal",
        "Decimal.sqrt",
        {"new.value": "2", "context": '{"prec":false}'},
        "context",
    )
    yield "fractions", "Fraction.from_decimal", {"dec": "1e100000000"}, "dec"
    yield (
        "datetime",
        "datetime.combine",
        {"date": "2023-02-29", "time": "12:00"},
        "date",
    )
    yield "datetime", "timezone", {"offset": "+24:00"}, "offset"
    for method in ("dst", "tzname", "utcoffset"):
        yield (
            "datetime",
            "timezone." + method,
            {"new.offset": "UTC", "dt": "today"},
            "dt",
        )
    yield (
        "statistics",
        "NormalDist.overlap",
        {"other": '{"mu":0,"sigma":false}'},
        "other",
    )


def main():
    explorer = Explorer()
    passed = failed = 0
    for negative, fixtures in ((False, cases()), (True, rejected())):
        for module, symbol, values, expected in fixtures:
            explorer.request({"action": "describe", "module": module})
            response = explorer.request(
                {"action": "run", "module": module, "symbol": symbol, "values": values}
            )
            if negative:
                ok = expected + " — " in response.get("error", "")
            elif isinstance(expected, float):
                ok = "result" in response and math.isclose(response["result"], expected)
            else:
                ok = "result" in response and response["result"] == expected
            if ok:
                passed += 1
            else:
                failed += 1
                print(module, symbol, values, response)
        print("rejections" if negative else "results", passed, "passed")
        passed = 0
    if failed:
        raise SystemExit(f"{failed} failed")


if __name__ == "__main__":
    main()

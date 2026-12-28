# Enter exact numbers and fixed times

Open a reviewed operation in the [standard library explorer](explore-python.md).
Use **Run** after filling the fields. Leave optional fields blank for Python
defaults. A field starting with `new.` belongs to the method's receiver.

| Operation | Fields | Result |
| --- | --- | --- |
| `decimal.Context.add` | `x` = `0.10`, `y` = `0.2` | `0.30` |
| `decimal.Decimal.quantize` | `new.value` = `1.225`, `exp` = `0.01`, `context` = `{"prec":4,"rounding":"ROUND_HALF_UP"}` | `1.23` |
| `fractions.Fraction` | `numerator` = `0.1` | `1/10` |
| `fractions.Fraction.from_decimal` | `dec` = `0.125` | `1/8` |
| `datetime.datetime.combine` | `date` = `2024-02-29`, `time` = `12:30`, `tzinfo` = `+05:30` | `2024-02-29 12:30:00+05:30` |
| `datetime.timezone.tzname` | `new.offset` = `UTC`, `dt` = `null` | `UTC` |
| `statistics.NormalDist.overlap` | `other` = `{"mu":1,"sigma":1}` | Approximately `0.617075` |

Enter decimal operands as unquoted text to preserve trailing zeros and avoid
rounding through a binary float. A decimal context object takes integer
`prec` from 1 through 1000 and optional `rounding`. Fraction fields accept
ratios such as `3/4` and finite decimals. To bound expansion into integers,
use at most 1000 characters and a decimal exponent from −1000 through 1000.
Use `Fraction.from_float` for the exact ratio of a binary float.

Use ISO date and time strings. Fixed offsets accept `UTC`, `Z` or signed
`HH:MM` under 24 hours. Enter `null` to remove `tzinfo` on replacement
or pass no date to a fixed timezone method. No local clock or named zone
lookup is needed. A second normal distribution requires finite JSON numbers
for both `mu` and `sigma` with positive `sigma`.

The explorer chooses formats by module, operation and argument. An annotation
cannot authorize execution. Only the isolated standard library worker builds
these values. External packages and ordinary Python calls keep their own
argument handling.

Run `python -I benchmarks/stdlib_inputs.py` against an integrated installation
to check selected results and field errors. This measures worker calls only.

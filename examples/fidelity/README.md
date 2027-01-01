# One operation across interfaces

Use Python 3.11 or newer. Install a locally built core wheel with the matching
Flutter wheel and MCP 1.x. Work in a disposable copy of this directory.
Review source and run each test command first with `--plan`. The fixtures
need no credentials or external services.

```sh
hug check --examples arithmetic.py
hug check --examples scalars.py
hug test arithmetic.py:calculate --example Tenths
hug test arithmetic.py:calculate --example Zero
hug test arithmetic.py:calculate --interfaces --examples all --include-failures --json
hug test scalars.py:describe --interfaces --examples all --json
hug test scalars.py:equal --interfaces --examples all --json
hug test scalars.py:identical --interfaces --examples all --json
hug test scalars.py:echo --interfaces --examples all --json
hug test records.py:order --interfaces --json
hug test records.py:delivery --interfaces --json
hug test records.py:identify --interfaces --json
```

## What the checks establish

Each number counts assertions for that interface. A dash means the row
does not exercise the interface. Read the transport column before extending
a claim to rendered clients. Session checks run the terminal application,
Flutter session protocol and web loopback respectively. HTTP here uses the
in-memory request path. MCP starts a stdio server. CLI starts a process.
Every expected answer is declared independently of Hug's encoders.

| Operation | Python | CLI | HTTP | MCP | TUI | Flutter | Flutter web | Transport and handler assertions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| calculate | 4 | 4 | 4 | 4 | 4 | 4 | 4 | StrEnum identity including an alias, exact Decimal sums, default, negative scale-preserving result and one correction on b |
| describe | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Both signed 64-bit endpoints, bool, float, Literal, Enum, leap day, empty vs null |
| equal | 1 | 1 | 1 | 1 | 1 | 1 | 1 | Direct str compares equal to StrEnum. The note explains the difference |
| identical | 1 | 1 | 1 | 1 | 1 | 1 | 1 | Every handler receives the same declared member within its process |
| echo | 1 | 1 | 1 | 1 | 1 | 1 | 1 | Actual Enum member in Python, public value on the wire |
| order | 1 | 1 | 1 | 1 | 1 | 1 | 1 | Repeated tags retain order and duplicates. An Annotated integer reaches the inclusive upper bound |
| delivery | – | 1 | 1 | – | – | 1 | – | Dotted inputs or nested JSON become nested dataclasses, a date and Decimal. The native session uses the Flutter bridge |
| identify | – | 2 | 2 | – | – | 1 | – | UUID and local datetime are typed. CLI and HTTP reject a UTC suffix |

The explicit fixtures also report unselected checks, including docs and
doctest, as skipped. They add no passes. The scalar catalog cannot represent
record constructors, arbitrary object graphs, UUID constructors or filesystem
paths. Use ordinary Python objects for direct tests. For example, in this
directory run the following with Python.

```python
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from records import Parcel, Price, delivery, identify

parcel = Parcel(Price(Decimal("12345678901234567890.0300")), date(2024, 2, 29))
assert delivery(parcel) == "2024-02-29 12345678901234567890.0300"
item = UUID("12345678-1234-5678-1234-567812345678")
assert (
    identify(item, datetime(2024, 2, 29, 10, 15))
    == "12345678-1234-5678-1234-567812345678 2024-02-29 10:15:00"
)
```

The installed contract tests cover Path transport as application data.
A path never grants permission to read a file or publish a private example.
The temporal tests reject unsupported offsets before dispatch. The decimal
tests exercise malformed input, nonfinite values, a domain range, scale and
a real HTTP listener. Standalone OpenAPI describes the input as a string,
its default as `"0.00"` and the result as a decimal-formatted string.
The CLI describes a text input. Send a decimal JSON string just as before.

## Rendered checks

From the repository root with the installed environment active, run the
following on Linux. Desktop uses system Python with AT-SPI, a private
KWin compositor and D-Bus. Web requires Playwright and cached Chromium.
The PTY test uses the existing terminal harness.

```sh
/usr/bin/python3 flutter/check_fidelity.py desktop "$(command -v hug)"
python flutter/check_fidelity.py web "$(command -v hug)"
(cd tests && python -m unittest test_tui_pty.Terminal.test_exact_decimal_text_and_default)
```

Enter `12345678901234567890.01` in Amount and keep the `0.02` default.
The displayed result must be `12345678901234567890.03`. Web also loads
Tenths and Zero and checks exactly two submissions, a result and a field
correction. These checks cover decimal text. They make no claim that a
JavaScript number can represent an arbitrary 64-bit integer.

# Acceptance checks for functions and local tools

These observations from a disposable project describe the original
candidate. See the follow-up checks below for changes made during review.
On 2026-12-25 I compared Hug at `7fd1c2fa` plus the pending protocol 23
changes against [HOPEs 303–306, 318 and 320](https://github.com/hugapi/HOPE/tree/4ad5d040b866c6be3c486ad10b88fdcb096eb5a2/all).
These six files were unchanged from the earlier roadmap pin `83496eb`.
The installed Linux x86-64 CPython 3.12 development wheel had SHA-256
`02e4b804cc81ec16ed2f71ffffe6051659b86fb43eee0830cf18cb70eed9e94b`.
Rerun each probe on the next candidate. Use a fresh directory per example.

## 1. A wrong field can pass the CLI fixture (320)

```sh
echo 'def quote(account: int): return account' > rates.py
echo '{"version":1,"cases":[{"cli":["oops"],"error":{"field":"count","code":"invalid_integer"}}]}' > rates.quote.hug.json
hug run quote oops
hug test quote --interfaces
```

The first command reported `account / invalid_integer` and exited 2. The
fixture expected `count`, a suffix of the actual field. It reported
`case 1 cli: PASS` and exited 0. Adding `"http":{"account":"oops"}` to
the same case made HTTP fail correctly. Require an exact field and code
match and an exit of 1 for the incorrect expectation. Changing `count` to
`account` should restore a pass. This is the highest priority because a
developer can trust a passing test that asserted the wrong thing.

## 2. Explain a changed function before calling it (303, 304, 306)

```python
# rates.py
def units(function):
    def converted(weight: str):
        return "input=" + weight

    return converted


@units
def shipping(weight: float):
    return weight * 1.25
```

`hug inspect shipping` described a number. `hug run shipping --help`
showed text under the name `converted`. `hug run shipping abc` printed
`input=abc` and exited 0. The generic warning that decorators may change
signatures never identified the changed input. Compare already selected
source and runtime fields once at launch, explain the change on stderr and
keep stdout clean. Do not resolve this by importing code during discovery.

## 3. Preserve both locations for computed route conflicts (306, 318)

```python
# app.py
import hug


def first():
    return 1


def second():
    return 2


def address():
    return "/catalog"


hug.get(address())(first)
hug.get(address())(second)
```

`hug check app.py --strict --json` correctly reported two unresolved
paths. `hug inspect --runtime app.py` identified both registrations.
`hug check --runtime app.py --strict --json` exited 1 but reported
`HUG-IMPORT-001`, a ValueError on only the second line with no related
location. Keep the line pair as structured evidence at registration.
Never parse an application's exception message to recover the lines.

## 4. Give one usable correction for contradictory defaults (305, 318)

```python
# rates.py
import hug


@hug.cli()
def calculate(weight: float = 2):
    return weight * 1.25
```

`hug check rates.py --strict` exited 0. `hug run rates.py calculate --weight 3`
and `hug run rates.py calculate --help` both exited 2 because the integer
default fails the declared float plan. `hug check --runtime rates.py --strict`
reported a general plan failure on the decorator. Changing the default to
`2.0` aligned the types on this wheel. The accepted text does not require
numerical coercion here. Test what Python receives when the caller omits
the argument and when the caller explicitly sends a whole number.

## Follow-up checks

An isolated installation of this wheel with the revised Python worker,
checks and registry passed seven additional cases. Repeat on a clean
candidate before treating this as wheel evidence.

* [Registration conflicts](../tests/test_registration_conflicts.py).
  Duplicate HTTP registrations, overlapping routes and duplicate commands
  now point to both lines in text and JSON. The runtime check omits
  computed labels. A failure in an imported module stays an import error.
* [Integer defaults](../tests/test_float_defaults.py). Omitting the
  parameter retains the exact Python integer. Supplying the same number
  via a form, CLI or JSON produces a float. A boolean or an integer
  outside the signed 64-bit and exact float intersection is refused as
  a float default. Records, positional-only parameters, nullable values,
  CLI overrides and OpenAPI defaults are covered.

The next local trial used the protocol 23 candidate with SHA-256
`f6a556c8bea32dc4097fa23787c49f6ce05f6e81383a0391f99756be655647a9`
with a rebuilt CLI and revised worker and check modules.
Of 37 tests, 35 passed. The two platform and optional dependency skips
are described below. Neither trial verifies a final distribution.

* [CLI fixtures](../tests/test_fixtures.py). Repeating example 1 with
  `count` failed with status 1. Using `account` passed with status 0.
* [Decorator drift](../tests/test_signature_drift.py). In example 2
  the command, UI and JSON endpoint now report `input 1: float -> str`
  on stderr before accepting input. Static inspection stayed import-free.
  CLI help and server startup left both functions uncalled. This checks
  public inputs to temporary adapters only. It cannot prove changes in
  return values, choice members, defaults or behaviour. A warning for
  an oversized comparison leaves the runtime signature authoritative.

```sh
for suite in signature_drift registration_conflicts float_defaults fixtures runtime_checks signatures; do
    python -IB -m unittest discover -s tests -p "test_${suite}.py" || exit 1
done
```

## Positive controls and limits

* **303**. A dotted package initializer resolved. Adding the same function
  in a sibling module of the same name produced two explicit alternatives
  and exit 2. A malformed neighbour blocked bare resolution while the
  explicit `rates.py:quote` still worked. An explicitly named private
  helper worked with run and inspect, and was refused by docs and test.
  These probes found no reason to add another resolver.
* **304–306**. A timer registered on GET, UI and CLI showed the CLI override
  of 5 and the original 0 elsewhere. With two minutes the CLI returned 125.
  The extended shipping example returned 53.0 and rejected an unknown speed
  with both choices. Source docs worked with an unavailable interpreter
  and a missing dependency without writing an import marker.
* **318**. A literal duplicate table key produced `HUG-KEY-002` with both
  locations statically. The runtime check alone exited 0 because it does
  not construct the page. Run both stages. A generated negative flag
  collision produced `HUG-FLAG-001` at runtime.
* **320**. An HTTP-only fixture reported each omitted adapter as skipped.
  Selecting a browser without browser dependencies exited 2. Run the
  [catalog parity matrix](parity-matrix.md) and browser tests separately
  for corrected inputs, focus, JavaScript and schema evidence. This audit
  did not repeat browser, fault injection or multi-platform trials.

From the checkout, using the interpreter with the installed candidate:

```sh
for suite in static_cli checks runtime_checks signatures fixtures; do
    python -IB -m unittest discover -s tests -p "test_${suite}.py" || exit 1
done
```

The five suites ran 51 tests on the original wheel. 49 passed. The template
extra and Python 3.14 deferred-annotation cases were skipped. The fixture
suite initially timed out in a restricted sandbox and passed all nine
cases in a normal local process. These totals exclude the new regression
cases added after these findings.

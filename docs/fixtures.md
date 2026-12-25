# Test a function across interfaces

From `examples/shipping`, run the following command with the Hug 3
development wheel installed.

```sh
hug test calculate_shipping --interfaces
```

The function in `file.py` has a companion file named
`file.calculate_shipping.hug.json`. Hug looks beside the selected script
for `<file stem>.<function name>.hug.json`. The companion file supplies
each adapter's inputs and the answers you expect.

```json
{
  "version": 1,
  "docs": "Calculate the cost of shipping a package.",
  "cases": [
    {
      "python": {"weight": 10.0},
      "cli": ["10"],
      "http": {"weight": 10},
      "expect": 12.5
    },
    {
      "cli": ["bad"],
      "http": {"weight": "bad"},
      "error": {"field": "weight", "code": "invalid_float"}
    }
  ]
}
```

The full shipping fixture also checks international delivery and zero
weight. Try changing the first expected amount in a disposable copy. The
report identifies each failed adapter by case number and prints a command
to reproduce the failure. It leaves input and result values out of the
report.

## What runs

`hug test TARGET` continues to run only the selected function's authored
doctests. Adding `--interfaces` requires a valid fixture before Hug imports
the target. It runs the doctests in a disposable copy, then checks the
explicitly selected adapters.

- `python` supplies keyword arguments to the function. An empty object
  explicitly requests a call with no arguments.
- `cli` supplies individual argument strings to the installed `hug run`
  command. Hug checks the exit code and printed answer.
- `http` supplies a JSON object to the temporary POST route. The test runs
  the HTTP router inside the worker, checks the status, JSON content type
  and response, and never selects a running server or opens a listener.
- Optional top-level `docs` matches one exact line of `hug docs` output.

Use a scalar `expect` value for cases shared across adapters. Numbers such as 45
and 45.0 compare equally. A boolean does not equal a number. For invalid
external input, use `error` with a field and code instead. A matching CLI
diagnostic must exit 2 and a matching HTTP correction must return 400.
Python calls bypass adapter validation, so leave `python` out of error cases.

Every case needs at least one adapter. Omitted adapters and absent doctests
are reported as skipped. A fixture that requires an unavailable adapter
fails configuration.

## Check a JSON record

For a case that selects only `http`, `expect` can also be a JSON object
or array. Save this as `file.py` in an empty directory.

```python
from dataclasses import dataclass


@dataclass
class Parcel:
    weight: int


@dataclass
class Rate:
    cents: int
    express: bool
    _note: str = "internal rate"


@dataclass
class Quote:
    rates: list[Rate]


def quote(parcel: Parcel) -> Quote:
    base = parcel.weight * 125
    return Quote([Rate(base, False), Rate(base + 500, True)])
```

Save these cases as `file.quote.hug.json` beside it.

```json
{
  "version": 1,
  "cases": [
    {
      "http": {"parcel": {"weight": 2}},
      "expect": {"rates": [
        {"express": false, "cents": 250},
        {"express": true, "cents": 750}
      ]}
    },
    {
      "http": {"parcel": {"weight": "heavy"}},
      "error": {"field": "parcel.weight", "code": "invalid_integer"}
    }
  ]
}
```

Run `hug test quote --interfaces`. Both HTTP cases should pass. Rename
`_note` to `note` and run again. The first check fails because the response
now includes another public field. Review that disclosure before changing
the expectation.

The HTTP request body must be an object. Its values can include nested
objects and arrays. The response must match every key at every level.
Object key order is irrelevant. Array order and length matter. Numbers
compare by value, and booleans stay distinct even inside arrays. Duplicate
keys and nonfinite numbers invalidate the fixture before any example runs.
Use dots for nested field paths in HTTP-only error checks.

## Add a keyboard check

Install the [browser extra](installation.md) in the same environment
as the Hug wheel. Make sure Chromium is installed for Playwright.
Back in `examples/shipping`, append this case to the fixture's
`cases` array, with a comma after the preceding case.

```json
{
  "browser": {"weight": "10", "international": true},
  "expect": 45
}
```

Use text for input and select values, and booleans for checkboxes. Omitted
controls retain their rendered defaults. Hug checks accessible names, tabs
through the controls, submits with Enter and checks the result or focused
error summary.

For a required `float` or `int` control, try `"browser": {"weight": ""}`
with `"error": {"field": "weight", "code": "required"}`. Browsers may
discard nonnumeric keystrokes before submission. Use CLI or HTTP to test
specific malformed strings such as `"bad"`. For nullable inputs choose
null explicitly. Clearing a defaulted number never restores its default.

Chromium is the default. To use another engine, install it locally and set
`HUG_BROWSER` to `firefox` or `webkit` in the environment running the test.
For example, in a POSIX shell run the following commands.

```sh
python -m playwright install firefox webkit
HUG_BROWSER=firefox hug test calculate_shipping --interfaces
HUG_BROWSER=webkit hug test calculate_shipping --interfaces
```

The adapter disables JavaScript and service workers. Before creating the
page it intercepts every request. Only the fixture GET and POST go to
Hug's in-memory router, including its session cookie and CSRF check.
Unexpected requests are blocked and fail the case. Chromium and WebKit
also use Playwright's offline mode. Firefox rejects navigation before
interception in that mode, so it relies on interception alone. No fixture
needs a live server. Test asset loading and cookie policies separately.

| Exit code | Meaning |
| --- | --- |
| 0 | All requested checks passed |
| 1 | A check failed, including a failed doctest, process error or timeout |
| 2 | Missing or invalid fixture, including an empty case list |

## Use disposable resources

Use a trusted, self-contained script and fictional values. Each check
gets a fresh process and a temporary directory containing only a copy of
the selected script. Relative files and ordinary module state start fresh.
Sibling modules and project data files are unavailable. Dependencies must
already be installed in the selected environment. A check times out after
ten seconds, or 35 seconds for a browser case.

This isolation is not a sandbox. Code can still use absolute paths,
installed libraries and network services. Keep real credentials, live
databases and consequential operations out of fixtures. CLI arguments may
be visible to other local processes.

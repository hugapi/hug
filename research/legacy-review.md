# Reviewing older registration snapshots

Keep the strict warnings for registrations that use providers. In a temporary
copy of the [issues API](../examples/issues/issues.py), a one-line change
made both valid tokens resolve to Ada. An unauthenticated read still returned
403. Lin's authenticated read went from an empty list to Ada's issue.
The two current registration snapshots were equal. Each of the four routes
still raised `providers_unknown` with the actor declaration marked as retained.

**Review the response with a second account.** Checking only the presence of
a provider, a successful request and an anonymous denial missed this change.
No change to the comparator was needed for these cases.

## What the installed tools found

I exported the same examples at `c7c83527` using four isolated Hug 3 alpha
installations on Linux x86-64 with CPython 3.12. Each CLI used its matching
Python worker. All produced version 1 runtime JSON. The protocol numbers
below identify the workers in this trial. They do not version the snapshots.

The current CLI ran `hug diff --strict --json before after` offline. For
each older build and application I compared old to current, current to old
and old to itself. All 27 comparisons exited 1 and required review.

| Unchanged application | Older snapshot compared with current | Additional gap in the earliest export |
| --- | --- | --- |
| [Issues](../examples/issues/issues.py) | 4 unknown actor declarations, one per route | Asset registrations unknown |
| [Private tracker](../examples/issues/tracker.py) | 1 unknown actor declaration and unknown page output | Asset registrations unknown |
| [Public board](../examples/board/board.py) | Unknown page output only | Asset registrations unknown |

Zero providers on the board ruled out an actor binding even when the flag was
missing. An authored page still needs a separate check of rendered data.

Six more comparisons used each older installation to export a baseline
before two independent edits to the issues example. Each comparison flagged
all four unknown actor declarations and exited 1. The account mix-up above
showed no field changes. Renaming a test field from `_staff_note` to
`staff_note` showed three new public paths, despite the provider warnings.
Local HTTP responses confirmed `staff_note` on GET and POST `/issues` and
`issue.staff_note` on POST `/issues/status`. The private name, field value
and tokens stayed out of the current exports and diff reports.

## Repeating the checks

[The regression tests](../tests/test_legacy_review.py) need one current
installation and loopback access. For these examples, removing the actor
flag from each binding reproduced the parsed protocol 18 and 22 exports.
Removing the top-level assets list as well reproduced protocol 14.
The tests use those shapes so CI can run without any historical wheel.

```sh
python -IB -m unittest discover -s tests -p test_legacy_review.py
```

For a cross-build replay, install each local wheel in its own environment.
Set the two disposable tokens described in the [issues guide](../examples/issues/README.md).
From the example directory, use each environment's own Python and CLI to run
`hug inspect --runtime issues.py --json`. Repeat for `tracker.py` and the
board in its own directory. Keep the snapshots separate and compare them
with the current CLI as in the [review guide](../docs/runtime-diff.md).
Only inspect trusted sources because runtime inspection imports the application.

| Worker protocol | Local wheel SHA-256 |
| --- | --- |
| 14 | `a8a5a8fb099dae91ec4822b7416748dd9b766e70fcbb2ca440ee6f139e78851c` |
| 18 | `c8e125c8b4b92fe53b58050b786c8c651ab628b5b8be25955a5d4a1a18946194` |
| 22 | `ea53c05e321c8ea05b48d7934e9f9d8ee7075b24cd4c3fca3a6d57cc8f73efd6` |
| 23 | `0599590a69f5b6c82b717e5a0bc4f22c1d2bbe96991749b5ad1a192ca442a800` |

These checks cover saved registrations and selected local requests. They
leave other applications, platform behavior and deployed authorization
policies unverified.

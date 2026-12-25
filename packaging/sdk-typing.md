# Check SDK types from an installed wheel

Hug ships inline annotations, a `py.typed` marker and a stub for the
private native extension. A Python application needs no separate Hug
stub package. To repeat the consumer check, use a fresh environment with
the wheel and mypy installed, then run from the checkout root

```sh
python -IB -m unittest discover -s tests -p test_sdk_typing.py -v
```

The check reads the installed annotations. If mypy is available, it also
checks a temporary application in strict mode. The application uses a
keyword-only reader with literal choices and a writer returning `None`.
It checks the inferred types of the filter names, selected columns, file
settings and the lazy `hug.docs.build` result. Each expected error has a
specific ignore code. Strict mode fails if that ignore becomes unnecessary.

With CPython 3.12.16 and mypy 2.5.0 on Linux x86-64, the earlier
`3.0.0a2` wheel accepted bare strings for the three name collections and
treated a misspelled module member as `Any`. The rebuilt wheel passed
the consumer check and all 33 installed tests across SDK typing,
components, file input, table filters and packaging. The checked
wheel's SHA-256 was
`71626ad95936251b268440593412289576cd21cff7c65a7866bca72bc17a0e1f`.

## What still requires validation

Use a list or tuple of names for `filters`, `columns` and
`clear_on_success`. A single string satisfies Python's `Sequence[str]`
but Hug would have to guess whether to split it. The type checker can
catch that mistake. It cannot determine that a given string refers to a
public keyword-only parameter with an allowed default.

Mypy checks a direct call such as `hint = hug.File(max_bytes=24_000)`.
It can skip metadata expressions inside `Annotated[bytes, ...]`. It also
accepts `bool` as a subtype of `int`. Keep Hug's runtime checks for the
file size range, MIME hint and binding context. The browser's picker
hint does not establish the contents of a file.

This is a consumer test of selected public interfaces. It does not check
every internal implementation with strict mypy or exercise other type
checkers.

## Check complete example modules

The Linux 3.12 job also checks the board, expenses and issue tracker against
the installed package. Run this from the checkout after installing mypy
2.5.0 alongside the wheel.

```sh
python -IB -m mypy --check-untyped-defs --disallow-untyped-decorators --warn-return-any \
  examples/board/board.py examples/expenses/expenses.py examples/issues/issues.py examples/issues/tracker.py
```

The return type check highlighted the expense ledger's unchecked insert
result. The [expense tests](../tests/test_expenses.py) now simulate
SQLite ignoring both an insert and an approval. Type checking alone
cannot tell whether a database applied a change.

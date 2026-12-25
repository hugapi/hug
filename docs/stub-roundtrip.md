# From a choice field to a working tool loan form

Start with a tool selector for Bike pump, Fruit picker and Tile cutter.
Add a branch name, a required number of days, a reminder checkbox and
a nullable list of accessories. Select a text result. This example
summarizes a request without recording a loan.

## Generate the first draft

An editor can pass ordered [stub fields](stubs.md) and a map of public
text choices to `hug_author::stubs::generate_with_choices`. With the
five fields above in `fields`, a Rust caller can write the following
inside a function returning `Result<_, String>`.

```rust
use hug_author::stubs::{generate_with_choices, Kind};
use std::collections::BTreeMap;

let tools = vec!["Bike pump".into(), "Fruit picker".into(), "Tile cutter".into()];
let choices = BTreeMap::from([("tool".into(), tools)]);
let draft = generate_with_choices("lend", &fields, Some(Kind::Text), &choices)?;
```

Only existing text fields can have choices. Supply distinct, nonblank,
single-line strings in display order. A default must match a choice,
or be `None` if the input is nullable. Protected names cannot carry
choices or non-null defaults. Even though diagnostics omit the values,
every choice is visible in the generated file. Use public text only.

The editor shows this Python for review.

```python
from typing import Literal


def lend(
    *,
    tool: Literal["Bike pump", "Fruit picker", "Tile cutter"],
    branch: str = "Café 📚",
    days: int,
    remind: bool = False,
    extras: list[str] | None = None,
) -> str:
    raise NotImplementedError
```

With explicit approval to create a file, save this as `loans.py`.
Replace the placeholder using the returned UTF-8 byte range on that
exact revision. The emoji before the body takes four bytes. Counting
characters instead would edit the wrong part of the file.

```python
    note = "reminder" if remind else "standard"
    return f"{branch} | {tool} | {days} days | {note} | {len(extras or [])} extras"
```

Try `hug run lend --tool "Bike pump" --days 2`. The result should read
`Café 📚 | Bike pump | 2 days | standard | 0 extras`. Hug validates
the choice at its interfaces. Python itself does not enforce a
`Literal` annotation when you call `lend` directly.

## Make the second change in Python

The fixture also uses the [page proposal API](proposals.md) to draft
`app.py`. The page calls `hug.form(lend)` and takes the controls from
the function. Review access before running it. This local example has
no access provider.

In `loans.py`, add `"Soil rake"` to the choices. Rename `days` to
`loan_days` in the signature and the format expression. Keep the word
“days” in the displayed message. Leave `app.py` alone.

- `hug run lend --tool "Soil rake" --loan-days 2` now works.
- The JSON body for `POST /lend` under `hug serve lend` uses
  `{"tool":"Soil rake","loan_days":2}`. The old `days` input is rejected.
- `hug dev app.py` shows the new choice and the renamed field.

[Reconciliation](reconcile.md) reports one removed input, one added
required input and changed choices. The developer owns the edited
function. Regenerating the stub would replace the implementation with
a placeholder. The generator supports string literals. To use an enum
class, declare it directly in Python.

## Reproduce the checks

From the repository root with the Hug wheel installed in the active
environment, run the following in a POSIX shell.

```sh
cargo build -p hug-author --example stub_fixture
export HUG_STUB_FIXTURE="$PWD/target/debug/examples/stub_fixture"
python -m unittest discover -s tests -p test_generated_stubs.py -v
```

Use the actual executable path if you set `CARGO_TARGET_DIR`. The
generator prints proposals to stdout. The tests explicitly save them
in disposable directories and exercise Python, CLI, JSON and the form
through the installed runtime on loopback.

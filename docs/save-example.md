# Save a public example from the terminal

Put this standalone function in `parcel.py` in an empty directory.

```python
def quote(weight: float, international: bool = False):
    return weight * (4.50 if international else 1.25)
```

Run `hug example parcel.py:quote`. The keyboard prompts use the static
signature. Only enter fictional data suitable for public documentation.
The terminal echoes your input. Use JSON scalars such as `true`, `2.5`,
`"fragile"` and `null`. Leave an optional field blank for its Python default.

1. Name the case `Domestic`, enter `2` for weight and press Enter for the
   international default. Names double as IDs. Use up to 80 ASCII letters,
   digits, underscores or hyphens, starting with a letter or digit.
2. Enter `2.5` as the expected return, calculated independently from the rate.
3. Review the inputs. Press Enter to skip execution or type `RUN` to trust
   the script and show its public result. Hug runs the selected assertion
   in a temporary directory containing a copy of the script and draft
   companion. Sibling modules and project data are absent. This is **not a
   sandbox**. Imports and calls can still change real files or services.
4. Review the comparison if you ran it. Unexpected text and exception
   messages stay hidden. A mismatch leaves your expectation unchanged, so
   you can deliberately save a failing regression. Type `APPROVE` to accept
   your own expectation.
5. Read the exact edit to `parcel.quote.examples.json` and type `SAVE`.
   Ctrl+C or end of input cancels before save. Cancelling cannot undo
   effects of a run.

Inspect without importing, then replay only on trusted code.

```sh
hug inspect parcel.py:quote --examples
hug test parcel.py:quote --example Domestic
```

The command adds one return assertion for a public standalone function
with named scalar inputs and a clear static signature. It rejects sensitive
fields, duplicate cases and invalid companions. The source limit is 1 MiB
and the version 1 companion limit is 64 KiB. For existing files, the edit
shows only the inserted bytes and their zero-based offset. Earlier cases
keep their exact bytes. Hug rechecks the script, companion and adjacent stub before running
and saving. For an inline signature with an adjacent stub, skip **RUN**.
Direct Python assertions cannot verify adapter checks added by that stub.
Save the case, then use `hug test TARGET --interfaces` with a fixture
referencing its name. Authoring from stub-only input types is unsupported. Restart if either changes. Avoid simultaneous writers during the
final replacement. Use [fixtures](fixtures.md) for explicit adapter checks.

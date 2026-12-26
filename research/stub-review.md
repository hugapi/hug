# From a typed stub to a reviewed shipping price

The [installed regression](../tests/test_stub_review.py) follows one
companion example through four calls. The Python function needs no Hug
import. The test writes its own source and records each invocation in a
temporary directory. It checks that discovery and stale-case refusal
leave the import marker untouched.

I ran the following from the checkout with a fresh base installation of
the Linux x86-64 wheel built from `6258079f` on CPython 3.12.16. No
Studio, browser or desktop dependencies were installed. The wheel SHA-256
was `cf8d5027c1e8a9ba8b2e066313a1d3fcd57cae39dfb3e11a77d7c5696bb89ac1`.

```sh
python -IB -m unittest discover -s tests -p test_stub_review.py -v
```

## Try it without a checkout

In an empty directory save `file.py`.

```python
def quote(weight: float, international: bool = False):
    """Calculate shipping."""
    raise NotImplementedError
```

Save `file.quote.examples.json` alongside it.

```json
{
  "version": 1,
  "cases": [{
    "id": "overseas",
    "name": "International",
    "inputs": {"weight": 10, "international": true},
    "expectation": {"kind": "input"}
  }]
}
```

Read the draft with `hug inspect quote --examples`. Selecting it for
testing exits 2 before import and asks for an independent expectation.
Change only the expectation to `{"kind":"returns","value":45}`. Keep
this answer fixed while implementing the function.

```sh
hug docs quote
hug test quote --example overseas --json --show-result
```

The test imports the file and invokes the function once. Use this flag
only for results safe to display. Repeat that test command after each edit.

| Change | Observed result | Exit |
| --- | --- | --- |
| Leave the stub in place | `NotImplementedError` without its message | 1 |
| Replace the raise with `return weight * (5.00 if international else 1.25)` | 50.0 | 1 |
| Change 5.00 to 4.50 | 45.0 | 0 |
| Rename `weight` to `mass` in Python only | Stale case refused before import | 2 |
| Rename only the companion input key to `mass` | 45.0 | 0 |

While the price was wrong, `hug run quote --help` still showed the
independent expected amount of 45. That help command imports Python.
Use `hug inspect quote --examples` or `hug docs quote` for source-only
review. After repair, `hug docs . --examples --build site` exported the
updated call and expected 45 without importing or testing it.

## Where recovery needs help

The frozen kit's stale-case message points to `hug inspect TARGET --examples`.
Substitute `quote` for `TARGET`. Inspection identifies case 1 and shows
the current signature, but leaves the reader to compare the old input
key to the new parameter. The installed manual gives that exact repair.
Run `hug docs --manual --build manual` and open
`manual/docs/fixtures/index.html`. Preserve the case ID and expectation.

On this build, `hug check --strict file.py` passed the valid Python
signature even while the companion was stale. Use
`hug docs . --examples --explain` to check export eligibility. A stale
companion blocked that review and prevented creation of a new export.
Bare `hug test quote` directed me to the separate companion command and
exited 2 because there were no Python assertions. It cannot stand in
for the selected test.

## Follow-up in development

The next build prints `hug inspect quote --examples` and identifies
`weight` as unknown and `mass` as missing for this safe, repairable case.
It leaves the mapping to the developer. `hug check --examples file.py`
also catches the stale input without exporting documentation. The
[checker tests](../tests/test_checks.py) cover a private function and an
excluded function in the same module. The original kit predates these
additional diagnostics.

The updated regression now asserts the exact recovery advice, so use a
matching development wheel to rerun it. This experiment covers
source and CLI behavior, leaving visual stub creation and editor recovery
to separate Studio trials.

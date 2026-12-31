# CLI succinctness handoff

**Hold the full branch for integration.** The final grouped-option fix passed focused checks.
The universal Typer 0.34.0 goal remains unmet. Hug was shorter for 82 families,
tied for 91 and longer for two. These counts compare complete programs with an
ordinary import-safe main guard. The older zero-overage result used the removed
`hug.run_if_main` helper. The introductory hello now ties at 22 tokens.

## The two open budgets

The following are the measured standalone scripts. Counts use normalized Python
lexical tokens. No equally clear, behavior-preserving shorter form was verified
with the current APIs. Both examples print and return None on direct calls.
Returning a string changes that behavior.

### Sum repeated floats

`docs_src/multiple_values/multiple_options/tutorial002.py`

Typer 36 tokens, Hug 38 (+2). Hug rejects mutable scalar-list defaults. The tuple keeps the empty default immutable. Copying a list during CLI dispatch would leave shared state for direct callers. A variadic signature would change the direct call accepting a list.

```python
import typer

def main(number: list[float] = []):
    print("The sum is", sum(number))


if __name__ == "__main__":
    typer.run(main)
```

```python
import hug

def main(number: tuple[float, ...] = ()):
    print("The sum is", sum(number))


if __name__ == "__main__":
    hug.run(main)
```

### Choose groceries and display the default

`docs_src/parameter_types/enum/tutorial003.py`

Typer 64 tokens, Hug 65 (+1). Hug requires explicit permission to show the default in help. Dropping the docstring loses that information. The example retains the existing enum list default. Neither example needs another launcher.

```python
import typer
from enum import StrEnum

class Food(StrEnum):
    eggs = "Eggs"
    bacon = "Bacon"
    cheese = "Cheese"


def main(groceries: list[Food] = [Food.eggs, Food.cheese]):
    print("Buying groceries:", ", ".join(groceries))


if __name__ == "__main__":
    typer.run(main)
```

```python
import hug
from enum import StrEnum

class Food(StrEnum):
    eggs = "Eggs"
    bacon = "Bacon"
    cheese = "Cheese"


def main(groceries: list[Food] = [Food.eggs, Food.cheese]):
    """Args:
        groceries: {default}
    """
    print("Buying groceries:", ", ".join(groceries))


if __name__ == "__main__":
    hug.run(main)
```

## Design review

Opus and Neon reviewed `3801d67f`. Opus found the ordinary-function core intact
and flagged confusing callback registration, silent failures and CLI-only
validation on shared functions. Neon emphasized the growing launcher vocabulary,
divergent parsers and incomplete static discovery. These reviews predate the
follow-up fixes and do not constitute integration approval.

- Keep plain `hug.run`, direct runner tests, explicit options and arguments,
  typed usage errors, shared `hug.Range` constraints and import-free discovery.
- Reconsider separate `run_args`, `run_public_choices`, `run_rich` and
  `debug_with_context` entry points before stabilizing the API. Keep explicit
  consent for public data. Clarify that `hug.commands(greet)` registers setup
  and that standalone `hug.Command` supports a different option subset.
- Follow-ups repaired plain guide discovery, defaulted arguments and slash
  spellings, added a safe message for withheld exits, and explained CLI-only
  numeric rules on routes. Static guide generation succeeded for 104 of 168
  single-file examples. The remaining 64 include unsupported dynamic constructs.

## Verification

Product revision `43e0afac1a1ba58367e2e8dc8cd247936685060a` on
`research/hug3-typer-audit`. Clean installed Hug 3.0.0a3 Linux x86-64 wheels,
CPython 3.12.16, Typer 0.34.0, Click 8.5.1, Rich 15.0.0.
The other build combined this branch with local `hug3` at `301dc737` in scratch.

- Branch formatting, Ruff, Clippy, 841 Rust tests, 3,181 installed Python
  tests across 447 modules (409 skipped) and 90 isort checks passed.
- Both builds passed all 989 adapted tutorial cases on each framework.
  Both matched the previous 183-entry-point delivery report except for
  45 corrected stderr messages. The unknown option now gets an option
  diagnostic. Rejected attached values stay private. The focused test
  checks setup and handler effects as well as typo suggestions.
- Earlier full reconciliation of 1,786 cases recorded 1,657 passes, 113
  exclusions, 12 skips and four differences. Three concern type inference
  from mutable list defaults and one concerns automatic Rich markup. The
  adapted replay does not supersede those findings.
- Combined suite passed 513 focused tests with 23 skips and one failure.
  `test_both_guides_and_links_work_offline` fails at `docs/ui-composition.md:50`.
  The manual omits the linked `examples/family_board/README.md`. Earlier runs
  reproduced it on an untouched archive of `301dc737` with both binaries.
  It blocks a clean integration run and predates this delta. Resolve or
  explicitly disposition it before merge. Neither reviewer approved this
  final revision for integration.

With the wheel installed and `repo` pointing at this checkout, run from a
disposable directory outside the repository.

```sh
python -I "$repo/tools/check_wheel.py" --installed "$wheel"
python -I -m unittest discover -s "$repo/tests" -p test_command_diagnostics.py
```

The local research worktree retains the supplementary evidence outside Git.
Use `research/typer/brevity/progress.md` for the ledger and `personality.md`
for the reviews. In the pinned research environment, run the following in
`research/typer/brevity` to verify the recorded comparisons.

```sh
python3 -B check_progress.py
python -I delivery.py > "$scratch/delivery.json"
cmp delivery.json "$scratch/delivery.json"
```

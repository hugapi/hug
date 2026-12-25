# Give each page its own display text

Keep a desk notice in one place and choose the opening day on each page.
The helper and both calls live in the same Python module.

```python
import hug


def notice(*, title: str, day: str):
    """Show when the desk opens."""
    return hug.column(
        hug.heading(title, level=2),
        hug.text(day),
        hug.text("Bring your library card."),
    )


@hug.page("/")
def home():
    return hug.column(hug.heading("Library"), notice(title="Loans", day="Monday"))


@hug.page("/returns")
def returns():
    return hug.row(hug.heading("Returns"), notice(title="Desk", day="Friday"))
```

To move returns to Thursday, change only `day="Friday"` in `returns`.
To change the card reminder everywhere, edit the last string in `notice`.
Treat arguments as content visible to everyone admitted to that page.
Keep permissions, account data and actions outside display helpers.

## What the static editor can change

Use up to 32 required keyword-only `str` parameters with public ASCII names.
Use each in at least one heading or text component. Provide every argument
by name as a literal string of at most 64 KiB in UTF-8, without NUL. Keep
headings nonblank. Calls with computed values and unsupported definitions
stay in Python. Discovery and preview never execute the helper.

* `hug_author::insert_section_with_args` accepts a map of names to strings
  and emits a call in declaration order at a [child gap](section-insertion.md).
  Use `insert_section` for helpers without parameters.
* `hug_author::set_section_argument` takes a page name, a zero-based child
  path to the call, a parameter name and the replacement text. Here the
  Thursday change targets `returns`, path `[1]`, parameter `day`. Only
  the selected argument's string literal changes. For a protected page,
  supply its existing verified provider for either operation.
* [Shared text edits](section-text.md) target the helper's own literals.
  The reminder lives at path `[2]` inside `notice`. A parameter reference
  cannot be replaced through a shared text edit.

Each operation returns a proposal in memory. Review the exact source diff
before saving against the same workspace snapshot. Review summaries omit
argument values. The Python source and preview contain them.

## Turn fixed text into a per-page choice

Start with a section that says Monday everywhere.

```python
def pickup():
    return hug.column(hug.heading("Pickup"), hug.text("Monday"))
```

With two pages calling `pickup()`, a developer can select the text node
and name it `day`. The Rust planner takes the path relative to the
section's return value. Child 1 is the second item in the column.

```rust
let proposal = hug_author::parameterize_section(
    &files, "app.py", "pickup", &[1], "day",
)?;
```

Review the new definition and the call on **each** page.

```python
def pickup(*, day: str):
    return hug.column(hug.heading("Pickup"), hug.text(day))
```

Both calls now read `pickup(day="Monday")`. A later edit can change one
to `pickup(day="Tuesday")` without changing the other. The proposal
preserves each page's route and access provider. Check the new required
keyword against any consumers outside this workspace before saving.
The planner refuses ambiguous calls, dynamic uses and imports of the
section elsewhere in the supplied Python sources. It never calls Python
or writes files. Add [developer guidance](section-help.md) in the
docstring if the choice needs an explanation.

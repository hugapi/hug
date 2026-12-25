# Review a change to registered interfaces

When a record gains a public field, check which routes can return it. In a
trusted checkout, save the application's registrations before and after the
edit. Keep the same app and function selection for both exports.

```sh
hug inspect --runtime app.py --json > before.json
# Edit app.py, then export the revised registrations.
hug inspect --runtime app.py --json > after.json
hug diff before.json after.json
hug diff --strict --json before.json after.json
```

**Runtime inspection imports application code.** Import hooks, module
initialization and annotation evaluation can run code. The exporter does
not invoke the registered handlers. The comparison reads the saved files
offline and needs neither revision nor a Python interpreter. Keep the
snapshots with the same care as API documentation. They can contain
public names, choices, route paths and selected defaults.

## Example

```python
from dataclasses import dataclass
import hug

@dataclass
class User:
    name: str
    _email: str

@hug.get("/users")
@hug.get("/directory", include=["name"])
@hug.get("/empty", include=[])
def users() -> list[User]:
    return [User("Ada", "contact@example.org")]
```

Rename `_email` to `email` and export again. The report includes this line.

```text
GET /users email: new public output field
```

The declared field is now public by Python convention. The selections on
`/directory` and `/empty` still expose only the name and no fields,
respectively. The comparison cannot infer a rename from a field that never
appeared in the first snapshot. It reports the new public name alone.

## Read the result

The comparison matches registrations by kind and name. Moving a definition
or changing registration order has no effect. Changing a path or method
produces a removal and an addition. Public output paths use dots, such as
`owner.email`. An empty list means no public record fields were found.
A null output means the selection is unknown, including authored pages.
The top-level output kind distinguishes records, scalars, lists and optional
results. For declared records, `output_types` maps each selected path to its
type. A change from `int` to `optional[str]` on `owner.age` requires review
even when the names stay the same. Re-export older snapshots that lack
these types to resolve unknowns. Both text and JSON inspection hide numeric
defaults for key names such as `public_key` and `parcel.key`.

A JSON report has `version`, `evidence`, `scope`, `review` and `changes`.
Each change identifies its binding by `kind` and `name`, and carries its own
change kind, optional field, message and review flag. The comparison omits
raw defaults, choice values and private provider names.

| Exit status | Meaning |
| --- | --- |
| 0 | Comparison completed. Without `--strict`, check `review` even on success. |
| 1 | Strict review required. Inspect the changes and any gaps in evidence. |
| 2 | Invalid invocation, incompatible evidence, unreadable file or invalid snapshot. |

Strict review covers new registrations, changed handler names, new public
inputs or outputs, relaxed requiredness, input or result type changes,
expanded choices, fewer providers and unresolved comparisons. An optional
input with a hidden default requires review even when both snapshots hide
it. Re-exporting identical opaque evidence cannot establish equivalence.
A changed known default, reordered arguments, removals or narrower choices
can still affect clients even if strict review passes.

Provider counts cannot establish who has access. A provider might acquire
a database connection, check a permission or do both. Review authorization
and side effects in application code and test actual responses. Hug never
updates a baseline automatically.

For a single source function, save both snapshots with
`hug inspect FUNCTION --json` instead. Source inference and runtime
registration evidence cannot be mixed.

Nested record inputs appear as dotted public field paths. A change in
whether a caller may supply null is reported independently of omission.
Both adding and removing null support require review. A change to the
number of [worker lifespans](lifespan.md) also requires review. Older
snapshots without this count are treated as zero. Equal counts cannot
establish that setup and cleanup perform the same actions.

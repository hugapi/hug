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
expanded choices, provider registrations and unresolved comparisons. An optional
input with a hidden default requires review even when both snapshots hide
it. Re-exporting identical opaque evidence cannot establish equivalence.
A changed known default, reordered arguments, removals or narrower choices
can still affect clients even if strict review passes.

GET routes with `auto_head=True` also produce a HEAD binding in the
snapshot. Turning it off reports the HEAD removal. An explicit HEAD at
that path wins, even if you select only the GET function for inspection.
In that case the selected snapshot contains only GET.

For POST, PUT and PATCH, the snapshot includes `max_body_size` in bytes,
including the 65,536-byte default. Increasing or decreasing the limit
requires review. If only one snapshot records a limit, re-export both
revisions to compare their effective limits.

The `actor` flag records whether a registration requests an actor.
Replacing an account check with a resource provider can leave the count
at one. With the same provider count, look for `actor_removed` or
`actor_added`. A count change reports the actor change in its message.

An unchanged declaration with a positive count still reports
`providers_unknown` and strict mode exits 1. The same applies to older
snapshots that count providers without identifying an actor. Review the
provider and handler code and test real requests, including refusals.
Without providers, changes inside a handler can still alter access
without a difference in the report.

## Check what a shell script receives

Changing `@hug.cli()` to `@hug.cli(output="json")` on a function returning
the string `Published` adds quotes to the command's output. Both versions
still declare `-> str`. The runtime snapshot records `cli_output` on each
command so that `hug diff --strict` can flag the change.

```text
CLI summary: CLI output mode changed from auto to json
```

The modes are `auto`, `json` and `custom`. A mode change requires review.
Inspection never calls a custom formatter or saves its identity. Even
when both modes are `custom`, the comparison reports unknown behavior.
Test the actual command output before updating a script. Earlier command
snapshots without a mode also require review. Re-export both revisions
to compare their modes.

## Review an approval change

The expense review fixture in `research/review/baseline.py.txt` has a
manager limit of $500 and forbids self-approval. The regression tests in `tests/test_review_diff.py`
compare saved registrations offline and separately send requests to each
revision. These are three useful checks for a reviewer.

* **Check replaced providers.** A finance-only provider on `POST /approve`
  is replaced by an account lookup and a ledger provider. A manager can now
  approve a $500 expense that previously returned 403. The report says
  `provider count changed from 1 to 2` and strict mode exits 1. Read the
  provider and handler code to determine which checks still run. Replacing
  the finance check with the account lookup alone leaves both snapshots
  byte-for-byte identical. Hug flags the unresolved provider comparison.
  The POST test confirms that a manager's approval goes from 403 to 200.
* **Test the write directly.** If the handler drops the self-approval check
  while the action list keeps it, the submitter still sees no Approve action.
  A direct POST now succeeds. The same provider warning appears on both
  revisions. Only testing the action reveals the missing check.
* **Check the response.** Making `_internal_note` public as `internal_note`
  adds a field on `GET /expense`. Removing the return annotation in the
  same edit leaves the field visible in the response. Hug can only report
  that the after snapshot has unknown output. The message identifies which
  snapshot lacks evidence, including when both do. Check the response as
  each relevant actor before updating the baseline.

## Other snapshot details

For a single source function, save both snapshots with
`hug inspect FUNCTION --json` instead. Source inference and runtime
registration evidence cannot be mixed.

Nested record inputs appear as dotted public field paths. A change in
whether a caller may supply null is reported independently of omission.
Both adding and removing null support require review. A change to the
number of [worker lifespans](lifespan.md) also requires review. Older
snapshots without this count are treated as zero. Equal counts cannot
establish that setup and cleanup perform the same actions.

For a result declared as `hug.Page[Book]`, runtime inspection describes
the JSON fields `items` and `next_cursor`. Each public book field appears
under `items`. Renaming `title` to `label` reports the removal of
`items.title` and the addition of `items.label`. The last page includes
`next_cursor` with a null value. A page with an unresolved item type
still needs a response check.

## Review what visitors can discover

Whole-application snapshots include the ordered labels and paths from
[site navigation](site-authoring.md). A link can reveal a destination
even when that destination requires sign-in. Adding, removing, renaming
or reordering links triggers strict review. The report gives the old and
new counts. Check the saved JSON or the Python diff for the exact links.
Function-specific exports omit the menu. Compare two whole-app exports
to review a menu change. Styling stays outside the snapshot.

## Compare source without importing a module

Save `hug inspect file.py:quote --json` before and after an edit, then run
`hug diff --strict before.json after.json`. Adding `hug.post("/quotes")(quote)`
to a module with a direct `import hug` produces a `surface_added` change.
Removing the last detected POST declaration produces `surface_removed`.
Both call for review. A missing declaration could also mean the source
became too dynamic to resolve. A changed first line of the docstring
produces a `summary` change without quoting the text.

Source comparison checks the set of directly recognized registration
kinds. Two GET routes count as one kind. Adding a second GET, changing
its path or replacing its provider can leave this set unchanged. Older
snapshots can also lack this evidence. Re-export both sides with the
same Hug version and compare trusted runtime registrations for route
details. A decorator still triggers the separate warning about possible
changes to the Python signature.

## Check what a form accepts

For the board, export `hug inspect board.py:create_post --json` before
and after replacing `Annotated[str, hug.NonEmpty()]` with `str`. Both
versions accept Python strings. Only the second lets a blank message
reach the writer. A source diff reports a `validation` change and
`--strict` exits 1. The same review applies to adding or removing
`hug.Email()`. Re-export older snapshots that lack validation evidence.

For a standalone upload, compare `hug inspect app.py:upload_thumbnail --json`
before and after changing `hug.File(max_bytes=24_000, accept="image/png")`.
The report distinguishes the enforced byte bound (`file_limit`) from
the picker hint (`file_accept`). Both require review. The hint helps
someone choose a file. The application must still check its contents.
Use source snapshots for this comparison because standalone file inputs
cannot be registered as routes.

## Review public assets

Add `hug.assets("/static", directory="public/css")` to a registered app
with that folder beside the Python file. Export the whole application
before and after the edit. The runtime snapshot now contains
`"assets": [["/static", "public/css"]]`. Mounts are ordered by URL prefix.
Strict mode requests review for a new prefix, a removed prefix or a
different directory behind an existing prefix. The report names the
public URL. Check the saved snapshots for the relative directory.

An empty list means there were no mounts. Older snapshots with no mount
information leave the comparison unknown. An unrepresentable directory
also requires review and appears as `null`. Hug records only relative paths
under the declaring module with letters, numbers, spaces, hyphens, dots and
underscores. Keep directory names free of sensitive information.

Comparing two snapshots selected by the same function name excludes
application assets. Export both whole apps to check publication.
The comparison reads no asset directories or file contents. Adding
`report.png` or changing `site.css` in an existing folder does not change
the mount. Review the files and verify the served URLs separately.

## Catch a public field before running the board

In the board example, save a snapshot with
`hug inspect recent_posts --json > before.json`. In a disposable copy,
rename the field declaration `_email: str` to `email: str`. Save another
snapshot with `hug inspect recent_posts --json > after.json`. Then run
`hug diff --strict before.json after.json`. It names the new public
output field and exits 1. Inspection never opens the database.

The reader declares `hug.Page[Post]`. Its default Python-to-JSON projection
now includes email in each item. The board table still selects only
`created` and `text`. Check the actual registration and column choices
before approving the change. A storage rename also needs its own migration.

Source snapshots include `output_fields` for an earlier plain local
dataclass returned directly, in `list[Record]` or in `hug.Page[Record]`.
Use direct imports and fields without defaults. Each field can be a
str, bool, int, float, datetime or another earlier plain local dataclass.
A nested record has type `record` and a `fields` list. Names beginning
with `_` are omitted at every level. For example, renaming `_email` to
`email` on a returned person's contact adds `contact.email` to the
strict diff. Review who receives that value. Selecting a page's table
columns and granting access remain separate decisions.

An empty list means no public fields were found. A missing list means
the shape was not established. This includes forward references, cycles
and expansions beyond eight levels, 512 fields or the module size budget. Inspect
trusted registrations separately for narrowed outputs and use response
tests for dynamic results. An unannotated function can change its output
without changing its signature.

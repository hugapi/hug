# Can we edit the real board without owning its source?

**M2–M3 experiment, 25 December 2026.** Use Hug's own component
declarations. [HOPE 313](https://github.com/hugapi/HOPE/blob/12a90f755eeb979f22dc08f6e6345125364540d2/all/HOPE-313--Visual-Interface-Authoring.md)
now allows a developer to opt into literal layout edits on a selected
page with an inert preview and exact review. Keep `.hug.toml` for temporary
form presentation. Never rewrite the module, infer permissions, change
bindings, or edit behavior through layout controls. The
[maintenance rehearsal](layout-edits.md) records mechanical work, distinct
from the [observer protocol](../../research/usability/README.md#observer-only--repeated-layout-work-hope-313).

## One change with three representations

Use the ten-row change from maintenance card F2 as a syntax probe.
Page size affects the reader, so this example stays a code edit.
Keep the posting function,
email validation, storage, public columns, success connection and polling
identical. The [board](../../examples/board/board.py) already says
which action runs, what clears and which table refreshes. This change requires
only one line in the original application.

```diff
-            page_size=20,
+            page_size=10,
```

The [reproduction script](board_page.py) compares that page in place,
the same declaration in a module importing its actions, and a hypothetical
ordered TOML array of headings, form bindings and table bindings. The
Python measurements cover the decorator through the end of `home`, plus
imports and spacing for the separate module. All three exclude action
definitions and storage. Counts use UTF-8, LF and the trailing newline.

| Representation | Nonblank lines | Bytes | Additional responsibility |
| --- | ---: | ---: | --- |
| Existing Python page | 18 | 423 | Locate a safe editable expression inside application code. |
| Separate Python page module | 20 | 482 | Resolve imported actions, root, aliases and bindings. |
| Proposed TOML fragment | 15 | 305 | Define registration, binding, identity, validation, migrations and loading. |

The TOML example gives `form = "create_post"` a local name and uses
`refresh_on = "composer.success"`. Someone still has to bind both strings
to the intended objects and prevent a second instance from inheriting
the wrong connection. The example has no loader, no version marker and
no end-to-end parity evidence. Its 118-byte saving over the original
excludes the glue required to run it. In Python a reviewer can already
follow `composer` to `hug.form(create_post, …)` and find the write without
learning a lookup scheme.

## What the existing checker can see

Run from the repository root with the installed matching Hug wheel on
`PATH`. Use a trusted installation outside the example directory.

```sh
python3.12 -I designer/research/board_page.py "$(command -v hug)"
```

The harness reads only the checked-in board fixture, builds variants in
memory and runs the native `hug check --strict --stdin --json board.py`
in a fresh empty directory for each Python variant. It checks the source
evidence marker, JSON version and absence of new files. It never imports
the example, calls the page factory or starts a listener. The hypothetical
TOML is parsed by `tomllib` for syntax only.

Observed on Linux x86-64 with CPython 3.12, the board at
[5935a8c7](https://github.com/hugapi/hug/blob/5935a8c78b571789f0d8b7a9d6bfefdc3ce18347/examples/board/board.py)
and the matching Linux Hug 3.0.0a2 wheel (SHA-256
`3f39a5d6ab2ec88f074aad4a91d0ee472c0924b172a5248bc78df09913d54c9e`).
The installed executable had SHA-256
`9bfdb087edb25b4ec311d4569570486a1171af2636469ab03dc62e7137a66529`.

| Change from baseline | Same module | Separate page importing actions |
| --- | --- | --- |
| Original | Exit 0 | Two unresolved targets |
| Page size 10 | Exit 0 | Two unresolved targets |
| Reset nonexistent `message` | `HUG-FORM-001` | Two unresolved targets |
| Request private column `_email` | Exit 0 | Two unresolved targets |
| Reference `missing.success` | Exit 0 | Two unresolved targets |
| Page size 101 | Exit 0 | Two unresolved targets |
| Compute reset list with `fields()` | `HUG-FORM-002` | Two unresolved targets |

Every diagnostic case exited 1 in strict mode. The separate module
produced `HUG-FORM-002` for both reset and focus because the supplied
buffer has no definition for the imported action. All six literal TOML
cases parsed, including the three invalid table declarations and the stale
reset. A successful static check cannot establish runtime validity. Hug's
[component constructors and tree checks](../../python/_hug_dev/_components.py)
own restrictions on columns, size and connections. A validator in the
designer alone would drift from those rules. This experiment did not run
the changed applications or measure recognition by human reviewers.

## What survives hand edits

A CPython AST used **only as a test instrument** located the single numeric
literal on the fixture's `hug.table` call. In an in-memory variant with
a UTF-8 `café` key before the number, CRLF line endings, parentheses,
custom spacing and a trailing comment, the two-byte replacement preserved
everything outside the number. Unparsing the whole module lost the
comment. Replacing the value with `rows()` made the probe decline the edit.
The harness separately checks that a quoted TOML key containing a dot and
a dotted key can coexist and address distinct values. That is a manual
patch checked with a parser, with no evidence of automatic preservation.

The exercise says little about moving a subtree. Decide who owns a leading
comment, a trailing comma and blank lines before supporting drag or
duplicate on hand-formatted code. [LibCST's examples](https://libcst.readthedocs.io/en/latest/why_libcst.html)
demonstrate the information a semantic tree drops.
[Toml_edit](https://docs.rs/toml_edit/latest/toml_edit/) also documents a
dotted-key ordering limitation. Require byte-level checks on untouched
regions in both formats, including mixed quoting and unrelated functions.

## Next experiment with the Hug team

1. Ask Hug's existing Rust parser for source spans, enclosing page identity,
   component kind, field or event references, and which facts remain
   unresolved. Keep the original bytes. An expression's spelling alone
   cannot prove what a decorator, import or locally rebound `hug` means.
2. Try the heading or existing button caption first. Show the exact diff and
   inert preview together. Confine the change to the selected page. Leave
   business functions and unrelated code untouched. For a new project,
   offer a separate, ordinary page module with an explicit route and
   imports. Preserve existing files and expose the resolution limits above.
3. Show computed values as code with a source location. Keep ambiguous
   aliases, conditional layouts, splats, changed targets and unsupported
   expressions read-only until shared analysis can explain them. Never
   call a page factory to decide whether it is editable.
4. Reparse and compare the proposed change against the expected edited
   node. Verify unchanged surrounding bytes, rerun shared diagnostics and
   show the actual diff. If source changed during review, preserve the
   draft and require a fresh review. An event link or a new route affects
   behavior and must stay in code.
5. Repeat with two instances of the same form and different keys. Move one
   within the same unkeyed layout. Reject an identity change, a
   crossing of an authorization boundary or a dangling reference.
   Verify the installed application without the designer in a disposable
   test environment.
   Compare invalid submission, successful reset, read failure, paging,
   denial and concurrent drafts.

Reopen the data-document option if ordinary hand edits repeatedly prevent
safe composition. A fair second trial needs a Hug-owned loader, explicit
Python bindings, an inert preview and equivalent independent runtime tests.
Count changes across the application and loader together. Compare reviewer
accuracy and recovery on changes 2, 5 and 10 before settling the format.

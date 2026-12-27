# Reviewing a Flutter module or fixed page before Run

Studio and the Rust CLI share `hug_source::adaptive::review(root, module)`.
The private Run handoff uses the returned revision. A caller using the CLI
can inspect `hug library MODULE --project --root . --json` for the same
`module_review` and `module_capability`. Review the exact route, account
provider, source, presentation, effects and trust decision separately.
A revision detects changes. It grants no permission.

Run from the selected project root with the matching core and Flutter
renderer. Example internal handoffs for a module and an authored page are

```sh
hug ui --project-review "$module_revision" --focus-block title tools.py
hug web --no-open --project-review "$page_revision" --page /desk --sign-in --focus-node 0.1 app.py
```

For a reviewed page always pass the selected fixed path, including
`--page /` for the root. Include `--sign-in` for an actor-protected route.
Do not retry a failed approval without the review, route or sign-in flags.
A protected focus location is checked after identification, in the
member's actual layout. Focusing a table does not itself call a handler.
The frontend can still request the normal initial authorized read.
Visual blocks on an automatic module must belong to its effective layout.
A hidden or curated-out tool placement is refused before importing the
module, even if its block still exists for restoration in studio.

## What invalidates approval

Ordinary forms keep the existing `hug-project-v1` revision. It covers the
canonical root, dotted module name, presence and contents of ancestor
package initializers, selected Python file, adjacent `NAME.hug.toml` and
project-root `hug.layout.toml`. The settings files are each limited to
64 KiB. The launch rechecks the catalog before and after static inspection.

For an authored page, `hug-project-page-v2` also tracks **direct** local
Python candidates for top-level import and from-import statements, including
relative imports and aliases. This includes a provider imported from
`members.py`, the imported package initializers and newly appearing local
files. Python source files are limited to 2 MiB each and the additional
import candidates to 8 MiB in total, with at most 1024 candidate paths.
The resolver refuses linked candidates and excluded existing package
directories. A conservative candidate can change the review even when
Python would have selected a different file.

Both revisions are opaque freshness hints. Changing the page receipt
domain invalidates prior approvals without changing the 16-hex wire
shape. This check cannot cover transitive or dynamic imports, installed
packages, assets, credentials or storage. It does not freeze the filesystem
during import. Studio must continue to verify additional reviewed inputs
and maintain its pending-save and recovery checks. Launch only trusted code.

## Evidence

`flutter/test_reviewed_launch.py` exercises the real Rust catalog and
loopback request bridge in temporary projects. Nine cases passed there and
again through `hug web --no-open` in a disposable installation based on
the d8f4bcd6 wheels with the revised CLI and Python renderer. Checks include
appearance and imported provider edits, a transition in each direction
between plain tools and pages, nested block focus, permitted public route
selection, failed sign-in, member-specific reads, rejected cursor reuse,
rejected actor injection and revocation. No application UI, user data,
beta installation or other running session was used.

A second isolated installation at fc9638e8 supplied the old page revision.
Both directed pairings refused the other revision before importing the
project, with and without a protected route. The plain module revision
matched. The broader launch, picker, visual, nested and navigation suites
passed 33 tests. All 305 hug-source tests passed, including the relative
provider, namespace, linked directory and v1 compatibility checks.

# Choosing module names for generated pages

Suppose a project contains a file called `time.py` with a `seconds`
function. An editor can read that function directly from the file.
However, an entry point with `from time import seconds` can reach
Python's built-in `time` module. Rename the sibling to something specific
such as `kitchen_timer.py` and select the function there.

Hug loads a standalone entry file by path under a private module name.
Python resolves the entry's sibling imports separately. Some names are
already loaded before the project directory is added to the import path.
Importing the entry again by its filename can also run its top-level code
a second time.

## What the offline checks catch

Page planning, attachment and [batch proposals](proposals.md) check the
selected files before generating imports.

- Choose names distinct from Python startup modules and Hug worker
  dependencies. Examples include `sys`, `os`, `time`, `typing` and
  `inspect`. New entry names are checked too. An existing standalone
  entry can still reference its own functions without importing itself.
- Keep one source per import name. A case variant, a package initializer
  such as `cost/__init__.py`, or a compiled extension such as
  `cost.abi3.so` can conflict with `cost.py`. Name checks ignore case
  for portability. A directory containing only notes is fine.
- Keep package-relative imports in a package you manage directly.
  A generated sibling imports as a top-level module. If it already
  imports the planned entry name, choose another entry name.

[Reconciliation](reconcile.md) returns a manual review item when an
imported function could come from competing modules in either snapshot.
Supply the complete revision, including competing filenames when known.
No interpreter runs during these checks.

## What remains uncertain

These checks cover a small set of known startup names and files supplied
by the caller. They cannot establish the contents of an interpreter's
module cache or account for every installed package, import hook, dynamic
import, conditional dependency or omitted file. Review imports in the
actual project environment before relying on the generated page.

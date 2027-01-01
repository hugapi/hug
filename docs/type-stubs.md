# Add types without editing the implementation

Save this untyped function as `file.py` in an empty folder.

```python
def calculate_shipping(weight, international=False):
    return weight * (4.50 if international else 1.25)
```

Put the following declaration beside it in `file.pyi`.

```python
def calculate_shipping(weight: float, international: bool = False) -> float: ...
```

Run the following commands with the development wheel installed.

```sh
hug run calculate_shipping 10
hug run calculate_shipping 10 --international
hug run calculate_shipping oops
```

Expect `12.5`, then `45.0`, then an `invalid_float` diagnostic for `weight`.
Calling the original function directly in Python still uses Python's usual
argument handling. Hug does not rewrite the function or its annotations.

## Find a stub

Use the interpreter that will run the application. The resolver searches
files locally and never installs packages or imports the inspected target.
A separate trusted runtime step imports the application and inspects live
objects. Ordinary Python imports and live annotations can run code.

1. For a local override, set `HUG_STUB_PATH` to one or more directories
   separated by the platform path separator. Put `file.pyi` or
   `parcel/rates.pyi` beneath a root for `file` or `parcel.rates`.
   Use absolute paths when workers can change their working directory.
   The first matching file wins.
2. For standard-library modules, Hug ships a versioned Typeshed snapshot.
   A pinned local implementation such as a project's `math.py` does not
   inherit the standard-library `math` declarations.
3. For external libraries, install the stub distribution into the selected
   environment. The resolver looks for a directory named `parcel-stubs`
   on the interpreter search path, even when the distribution has a
   different project name. A `py.typed` file containing a line `partial`
   allows missing submodules to fall through to the runtime package.
   Namespace portions without an initializer can also fall through.
4. For a file-backed module, use its adjacent `.pyi`. Packages use
   `__init__.pyi`. A compiled module such as `rates.cpython-312-…so`
   uses `rates.pyi`. A PEP 561 package can supply inline annotations and
   adjacent stubs with its `py.typed` marker. Local stubs also work without
   a marker.

The resolver uses ordinary directories. It does not run import hooks,
open zip imports, search a different virtual environment or implement a
type checker's full import graph. A declaration alone cannot establish that
a module is installed, available on this platform or safe to run.

## Inspect the evidence

Try `hug inspect calculate_shipping --types` to compare the source signature
with the adjacent stub. Use `hug inspect math.sqrt --types` for a compiled
library or `hug review` for the public functions in this directory.
A source comparison can identify a binding mismatch without importing the file.

For example, replace the declaration in `file.pyi` with the following.

```python
from builtins import float as Mass
from typing import Optional as Maybe

def calculate_shipping(weight: Mass, international: Maybe[bool] = ...) -> Mass: ...
```

Run `hug inspect file.py:calculate_shipping --types`. The declaration
retains the aliases. The input descriptions show `float` and `bool | None`
from the adjacent stub. Python still supplies the default `False`.
A malformed stub leaves the source fields visible and reports where to
look. Check each field's `type_source` in the type review before relying
on a declaration. A type inferred from a default can survive a rejected
stub. Trusted help can report a different live binding.

Project and file listings (`hug inspect .` and `hug inspect file.py`)
use the same checked local declarations for example warnings and input
types as named inspection. A stub does not add functions to discovery or
enable automatic registration.

For local example checks, use one matching top-level declaration with
the same names, parameter kinds and default presence. The static reader
fills missing scalar annotations, one nullable scalar layer and
`list[str]`. It recognizes explicit builtin imports, `Optional`, and
direct assignments such as `Mass = float`. Keep the adjacent file regular,
UTF-8 and at most 1 MiB. The merge skips private inputs, overloads,
variadics and external overrides. For assertions that depend on a stub,
review `hug test TARGET --interfaces --examples all --plan` first.

An override can point to the adjacent file itself. For example, with
`HUG_STUB_PATH=.`, `file.pyi` is an override for `file.py`. Type review
can show that declaration, but local scalar example checks and numeric
single replay cannot borrow it. Disposable checks refuse it before copying
the script, even if another root contains an identical declaration. Unset
`HUG_STUB_PATH` to check the adjacent contract.

For a standalone script with a public ASCII module name, unrelated roots
are fine. Hug checks for both `file/__init__.pyi` and `file.pyi` under
each root. An invalid candidate blocks adjacent evidence too. With roots
configured, package scripts and other module names require a clean
environment for adjacent example checks because the runtime lookup name
can differ. Empty path entries are ignored. This restriction leaves
ordinary override lookup and direct Python argument handling unchanged.

For external declarations, try `hug inspect parcel.rates.quote --types`
with an installed stub package or a matching `HUG_STUB_PATH`. Hug lists
the alternatives and marks the implementation unverified. It does not
ask Python to import the package or its parents to prove availability.
A standard library name selects the interpreter catalog. Select a local
file explicitly with `file.py:quote` to review a project function.

This example reads only stub files. No import of the target is needed.

```python
from hug import _stubs

path = _stubs.find_stub("math")
tree = _stubs.parse_stub(path)
print(_stubs.provenance(path))
print(_stubs.alternatives(tree, "sqrt"))
print(_stubs.alternatives(tree, "ceil"))
```

For trusted live objects, the internal adapter API also reports which
annotations were applied.

```python
import math
from hug._signatures import resolve

signature, evidence = resolve(math.sqrt)
print(signature)                  # (x: float, /) -> float
print(evidence["annotations"])    # {'x': 'typeshed', 'return': 'typeshed'}
print(evidence["overloads"])      # ['(x: _SupportsFloatOrIndex, /) -> float']
```

The original numeric protocol remains visible. The adapter uses `float`
as a concrete input for `SupportsFloat` and its union with `SupportsIndex`,
and `int` for `SupportsIndex`. This choice does not describe every object
that CPython accepts.

- The live signature controls names, parameter kinds, required arguments
  and defaults. Explicit Python annotations take precedence over all stub
  sources, including overrides. A custom `__signature__` remains authoritative.
- The `source` field identifies the selected file category or `runtime`.
  Check `annotations` for each applied type, `diagnostics` for conflicts
  and `suggestions` for scalar types inferred from untyped defaults.
  Suggestions never change binding.
- Every alternative is retained, including a single declaration. Displayed
  defaults use ellipses. A shape mismatch keeps the runtime signature.
  Matching overloads can supply types only where all alternatives agree.
  No overload is selected implicitly. A missing runtime signature remains
  unavailable for this adapter even if static declarations exist.
- The parser handles common version, platform and type-checking guards.
  It leaves unknown conditions unresolved. The type reader handles scalar
  types, containers, local aliases, unions, optionals, literal choices and
  literal `Annotated` metadata. A direct named enum, dataclass or typed
  dictionary can use a matching class in the already loaded module.
  Imported user types, arbitrary protocols, generic type variables and
  executable metadata can remain unresolved. The original expressions are
  available in the alternatives. Individual adapters support subsets of
  these types. Static Rust source commands have their own analysis.

## Offline snapshot and evidence

The 742 files in `python/_hug_dev/_typeshed/` are the unmodified
`mypy/typeshed/stdlib/**/*.pyi` files from the mypy 1.18.2 distribution.
The full upstream license and `VERSIONS` manifest are embedded in
`python/_hug_dev/_typeshed_info.py`. Both ship with Hug. Refresh the files
and manifest together, review licensing and update the inventory check
in `tests/test_stubs.py`. Include the `venv` stub even when Git ignores
the directory name. The snapshot can lag newer interpreters.

On CPython 3.12.16 on Linux, a development-wheel sample counted public
routines defined by each module for which `inspect.signature` succeeded.
A routine counted as annotated if at least one input had an annotation.
Across 54 inspectable `math` routines, 0 had one before resolution and 47
afterwards. Across 18 in `calendar`, the counts were 0 and 15. This
measures input metadata only. It does not measure successful rendering
or execution. Reproduce the sample with the installed wheel.

```python
import calendar
import inspect
import math
from hug._signatures import signature

for module in (math, calendar):
    counts = [0, 0]
    total = 0
    for name, fn in vars(module).items():
        if name.startswith("_") or not inspect.isroutine(fn):
            continue
        if getattr(fn, "__module__", None) != module.__name__:
            continue
        try:
            original = inspect.signature(fn)
        except (TypeError, ValueError):
            continue
        total += 1
        for i, sig in enumerate((original, signature(fn))):
            counts[i] += any(p.annotation is not p.empty for p in sig.parameters.values())
    print(module.__name__, total, *counts)
```

## Check the return contract

A selected stub can add a return check to a previously untyped function.
For example, a strict float result check can reject an integer after the
handler has already run. A failed return check does not undo effects.
Check what happened before repeating a call that changes data.

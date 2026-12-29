# Installed class aliases

A package can give a class another public name without wrapping it.

```python
from typing import TypeAlias

class Distance:
    def __init__(self, value: float, unit: str = "m"):
        self.value = value
        self.unit = unit

class Measures:
    Length = Distance

Length: TypeAlias = Measures.Length
Span = Distance
__all__ = ["Length", "Span"]
```

Inspection shows the two exported names and identifies `Distance` as the
declaration behind each. The defining module can also supply the class or
holder through an explicit same-package `from` import. A literal export
list continues to filter the displayed names. Aliasing a constructor
doesn't export its methods. Existing restrictions on authored interfaces,
private inputs and sensitive defaults still apply.

The reader follows one assignment and at most one class attribute, within
the existing two-level, 64-target re-export traversal. It considers up to
128 alias candidates per module. It needs a unique runtime class declaration
in source. It doesn't execute factories, evaluate descriptors, follow alias
chains or use type-only imports to establish identity. An unresolved
assignment stays a value. Version and platform branches use the inspecting
interpreter.

A real class without an established constructor can supply a set of
`__new__` or `__init__` overloads under `TYPE_CHECKING`. These are labelled
as type evidence. A matching scalar input is preferred over an object
input of the same call shape. Other alternatives remain selectable.
When no signature is available, use a wrapper that states how to build
the object. The reader does not choose a constructor from a list of bases.

Only a trusted call imports the package. The worker checks the reviewed
files, defining module, public binding, original class and any holder
attribute before invoking the class. Python supplies omitted defaults.
A stale signature that sends a value into a private or sensitive parameter
is rejected. A successful call can still yield an opaque object in the
result viewer.

The revision covers the source and stub files read for the declaration.
An imported helper outside that set can change without changing the
revision. Review and pin the whole environment before granting trust.
Hug validates the supplied data before importing the selected package,
then checks the live binding before calling it.

## Supply the public signature explicitly

When a class inherits several implementations, a local declaration can
describe the constructor without editing the package. For example, with
Pint 0.26.2 on Python 3.12, save this as `types/pint/__init__.pyi` in a
fresh folder.

```python
class Unit:
    def __init__(self, units: str) -> None: ...
```

```sh
HUG_STUB_PATH="$PWD/types" hug inspect pint.Unit
HUG_STUB_PATH="$PWD/types" hug run pint.Unit --trust-library kilogram
```

The declaration describes the public alias. The runtime identity still
comes from the package's own source and is checked before construction.
A conflicting known call shape is diagnosed and ignored. A declaration
cannot make a protected constructor public. Consult the author of a
package before relying on a signature whose origin you cannot verify.

## Runtime choices

A package can import a name on every branch but choose its implementation
at import time. For example, `hug inspect msgpack.Packer` can show both
the compiled and fallback origins. Without a declaration, this entry is
read-only. Hug does not consult environment switches or run the package
to select a branch. Write a wrapper that imports the public name and
states which operation to perform on the resulting object.

If you specifically want the Python fallback, select that implementation
by name. With msgpack 1.2.4 installed, try this in an empty directory.

```sh
hug inspect msgpack.Packer
hug adapt msgpack.fallback.Packer.pack --construct --required-only --json-input obj --bytes hex --preview
hug adapt msgpack.fallback.Packer.pack --construct --required-only --json-input obj --bytes hex --output packet.py
hug inspect packet.py:pack
```

Read `packet.py` before running it. If you trust the package and wrapper,
`hug run packet.py:pack 1` constructs the Python encoder, packs the JSON
number 1 and displays `01` in hexadecimal. The explicit choice keeps using
the fallback even on a system where the public alias selects compiled code.

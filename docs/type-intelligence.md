# Read type evidence in the explorer

Consider a package with an implementation in `parcel/convert.py` and two
files in a separately installed stub distribution.

```python
# parcel-stubs/convert.pyi
from .formats import Mode

def encode(data: bytes, /, *, mode: "Mode") -> str: ...
```

```python
# parcel-stubs/formats.pyi
from typing import Literal, TypeAlias

Mode: TypeAlias = Literal["hex", "raw"]
```

Static inspection retains the quoted `Mode` annotation and keyword-only
binding. The parameter also carries the following optional evidence.

```json
{
  "resolved": "Literal['hex', 'raw']",
  "choices": ["hex", "raw"],
  "aliases": [{"name": "parcel.formats.Mode", "source": "stub-package"}]
}
```

The symbol's `source` identifies the selected declaration. An imported alias
can have a different origin. Each overload retains its own parameters and
return annotation. Additional return evidence appears under `return_type`.
An installed description's revision includes the files read for these
hints. Reinspect after changing a stub or its dependencies.

## What the reader can infer

- [Stub lookup](type-stubs.md) honors explicit override roots, the bundled
  Typeshed snapshot, installed stub packages and adjacent files. A namespace
  portion may supply `namespace/parcel-stubs`. A partial marker allows missing
  modules to fall through. Inline package annotations also work without a
  marker. A stub alone cannot establish a runtime origin.
- Version, platform, OS and type-checking guards can use renamed imports.
  Unknown branches stay unresolved. A type-only alias may explain an
  annotation without adding the guarded functions to runtime discovery.
- The reader parses quoted references and follows explicit imports in the
  installed catalog. It simplifies unions, optionals, basic type variable
  constraints and bounds. It strips `Annotated` metadata from the suggested
  type and leaves the original annotation intact. It never runs metadata,
  constructors, defaults or target import hooks.
- A string-only `Literal`, optionally nullable, can supply choices. Null is
  separate from the strings. A union with unrestricted text has no finite
  choice list. Display control characters with escaping and preserve the
  original values when selected.
- `structures` maps qualified names to a kind and declared public field
  annotations for recognizable typed dictionaries, named tuples, dataclasses
  and model classes, or member names for enums. These sketches omit inherited
  fields, private fields, sensitive field annotations and generated values.
  They do not instantiate, validate or authorize any object.

## When declarations disagree

Check module diagnostics. The static catalog ignores a non-Typeshed stub
whose selected call shape differs from the implementation. It flags other
overload shapes and differing primitive annotations on comparable single
signatures. A matching static stub still supplies the displayed declaration.
The [trusted runtime adapter](type-stubs.md) checks live binding separately.

If no expansion is available, use the original annotation and review a
concrete example. Dynamic imports, arbitrary conditions, generic substitution,
complex inheritance and generated signatures may require an explicit wrapper.
Expansion stops at 16 nested steps, 128 visited expressions per hint, 2,048
characters of input or output and 32 imported type modules per installed
description. Lists of choices and field or member sketches are bounded at
64 entries. The standard-library catalog expands local aliases and typing
imports without traversing external type modules.

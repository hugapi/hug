# Browse Python functions from an application

Use `browse` to build a function picker without loading the selected package.
This example shows the signature and suggested inputs for a leap year check.

```python
from hug.library import browse

catalog = browse("calendar.isleap")
for function in catalog["callables"]:
    if function["name"] == catalog["function"]:
        print(function["origin"], function["signature"])
        for hint in function["suggestions"]:
            print(hint["name"], hint["annotation"], hint["reason"])
```

The remainder calculation suggests an integer for `year`. The declared field
stays untyped. A suggestion can conflict with an annotation, default, stub or
other evidence. Show the reason and let the developer decide.

## Choose the search directory

`browse("calendar")` looks in the current directory and the ordinary library
directories of the running Python interpreter. If two roots provide a
matching target, pick one explicitly. For a package at
`src/parcels/__init__.py`, use `browse("parcels", root="src")`.
Keep that root when opening a child such as
`browse("parcels.prices", root="src")`. An explicit root limits the lookup
to that directory.

Each call runs the installed Hug executable from the same installation as
the SDK. It ignores other executables on PATH, shell activation settings and
`HUG_PYTHON`. The catalog reader never imports the target, interprets
`.pth` files or loads compiled modules. A source tree alone cannot establish
which functions will exist at runtime.

## Read the result

The returned dictionary is the version 1 output of `hug library TARGET --json`.

- `kind` distinguishes project, standard library and installed origins.
- `module` names the selected module. `modules` lists its immediate children.
- `function` is the selected public name or `None`. `callables` can include
  siblings even when the request selects one function. A re-export keeps
  the public `name` and the defining `origin`.
- `warnings` explains incomplete results. An `unverified` member of a compiled
  module may be missing. The spelling alone proves nothing.
- `revisions` tracks sizes and modification times, including parent package
  initializers and re-exported definitions. For readable Python and stub files
  it also includes a change fingerprint of the decoded text. Refresh after
  edits. Matching hints cannot establish identical content or grant access.

A missing, ambiguous or invalid selection raises `ValueError`. A missing
executable raises `FileNotFoundError`, an incompatible response raises
`RuntimeError` and inspection exceeding 15 seconds raises `TimeoutError`.

For a user-facing picker, choose acceptable roots and modules in application
code. Keep the reviewed catalog on the server and use session-local selection
IDs. Render names and documentation as text. This API only returns metadata.
It grants no authority to import, invoke, register or publish a function.

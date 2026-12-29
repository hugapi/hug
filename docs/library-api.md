# Browse Python functions from an application

## Read the same forms as the explorer

Use `hug library statistics` to list declarations, or select one
with `hug library statistics.mean --only --json`. Try
`hug library stdlib --forms` for the interpreter inventory.
An installed package works the same way. Use `--forms` to explicitly
require this format even when local source shadows the selected name.
A collision then fails with instructions for choosing an origin. The command starts an isolated
interpreter and reads declarations without importing the selected target.

```python
from hug.library import forms

catalog = forms("statistics.mean")
mean, = catalog["symbols"]
print(catalog["origin"], mean["signature"])
for field in mean["parameters"]:
    print(field["name"], field["control"], field["required"])
if mean["reason"]:
    print(mean["reason"])
```

The Python API uses the current interpreter. A declaration can have
overload variants, a defining module and a line in the selected source
or stub. A nonempty reason explains a restriction. An empty reason
confers no trust or exposure grant. The catalog includes local paths,
so review it before sharing. To handle a project file use the file
catalog below. A shadowing local module blocks the interpreter form.

## Choose the catalog version

Check `version` before reading JSON. The default command now returns
version 2 for interpreter forms and version 1 for project source.
Scripts expecting the original file catalog can specify `--source-only`
or call `browse`. Use `--forms` or call `forms` to require version 2.
A version 2 package listing includes `children`, the visible immediate
submodule names. For a distribution lookup, `hug library --installed
Pillow --json` returns a version 2 `distributions` list with a name
and import roots for each match. Check the origin again on selection.

## Browse source without launching a target

Use `browse` to build a function picker without loading the selected package.
This example shows the signature and suggested inputs for a leap year check.
To try it from the terminal first, run `hug library calendar.isleap --source-only --only --json`.

```python
from hug.library import browse

catalog = browse("calendar.isleap", only=True)
for function in catalog["callables"]:
    if function["name"] == catalog["function"]:
        print(function["origin"], function["signature"])
        for hint in function["suggestions"]:
            print(hint["name"], hint["annotation"], hint["reason"])
```

The remainder calculation suggests an integer for `year`. The declared field
stays untyped. A suggestion can conflict with an annotation, default, stub or
other evidence. Show the reason and let the developer decide.

Use `only=True` when you already know the qualified name. This returns
one entry and skips unrelated re-exports. It omits launch review identifiers.
Use a fresh full catalog for a launch review.

## Search a source tree

When you remember a parameter or a phrase from the documentation, try
`hug library --search weight --root src`. From Python, call
`hug.library.search("weight", root="src")`. Each entry in
`report["matches"]` contains a dotted module path, function name, public
signature and summary. Browse the selected module again before opening it.

Search checks public Python definitions in the chosen directory, including
package initializers and exported local aliases such as `shipping = quote`.
It skips re-exports from other modules, type stubs and compiled
extensions. Browse a package directly to see its exports. Queries match
case-insensitively against qualified names, relative file paths, public
signatures and the first line of documentation. Use 1 to 128 printable
characters.

Check `report["truncated"]` before treating the list as complete. Search
returns up to 100 matches. `report["skipped"]` counts problems encountered
along the way, such as ambiguous module names and unreadable sources.
The default root is the current directory. No project Python runs.

To follow a search hit in the terminal, browse the module with the same
project scope as the native and web browsers. For example, run
`hug library parcels.prices --project --root src --json` for a function in
`src/parcels/prices.py`. Use `hug library "" --project --root src --json`
to list the top level. Both search and project browsing skip `build`,
`dist`, `node_modules` and environments marked by `pyvenv.cfg`. Project
browsing also applies these exclusions when following re-exports.
`--project` requires a root and reads module metadata only. It cannot
be combined with trusted inspection or a focused function lookup.

### Review a module before launching it

When the project root is the current directory, `--project --json` can
include `module_sections`. Each entry has a nullable `label` and ordered
function `names`. These are the tools the generated module view will
show. The source catalog can also list hidden or unsupported functions.
`layout_reason` explains the layout in plain language. Avoid parsing that
text to determine eligibility.

On a direct public definition, `authored_surfaces` lists the interfaces
recognized in source, such as `["get", "cli"]`. A function alias or
re-export never inherits registration labels. Missing labels are
inconclusive. A dynamic registration may still exist, and a declaration
grants no permission to execute. The list contains no decorator arguments,
route values or provider details.

The native picker offers individual launch for local aliases marked
`alias_form`. This requires explicit scalar annotations, concrete package
initializers, an unregistered module and an individual review. Catalogs
over 128 functions omit individual reviews. The picker uses
`--project-alias-review` with the selected review ID to repeat the same
project lookup before import. A review ID checks freshness. Only grant
trust if you are comfortable running the module and its imports.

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

The returned dictionary is the version 1 output of `hug library TARGET --source-only --json`.

- `kind` distinguishes project, standard library and installed origins.
- `module` names the selected module. `modules` lists its immediate children.
- `function` is the selected public name or `None`. `callables` can include
  siblings even when the request selects one function. A re-export keeps
  the public `name` and the defining `origin`.
- `warnings` explains incomplete results. An `unverified` member of a compiled
  module may be missing. [Inspect a trusted signature](library-inspection.md)
  to check the parameters before choosing types.
- `revisions` tracks sizes and modification times, including parent package
  initializers and re-exported definitions. For readable Python and stub files
  it also includes a change fingerprint of the decoded text. Refresh after
  edits. Matching hints cannot establish identical content or grant access.

A missing, ambiguous or invalid selection raises `ValueError`. A missing
executable raises `FileNotFoundError`, an incompatible response raises
`RuntimeError` and a catalog lookup exceeding 15 seconds raises `TimeoutError`.

For a user-facing picker, choose acceptable roots and modules in application
code. Keep the reviewed catalog on the server and use session-local selection
IDs. Render names and documentation as text. `browse` only returns metadata.
It grants no authority to import, invoke, register or publish a function.

## Add suggestions to an untyped library

Suppose an installed package defines `parcel.quote(weight, international=False)`
in `parcel/__init__.py`. You can leave its implementation alone. Install a
stub distribution containing `parcel-stubs/__init__.pyi` in the same Python
environment as Hug. For a package you maintain, you can also put
`__init__.pyi` next to `__init__.py`, or pair `rates.py` with `rates.pyi`.

```python
def quote(weight: float, international: bool = ...) -> float: ...
```

Open `hug ui parcel.quote` or `hug web parcel.quote`. The Flutter library
picker shows the stub signature and suggests `float` for weight and `bool`
for international. Choose both types and review the import before opening
the form. You can choose `int` for weight instead. The live function must
still accept the chosen types and defaults. Only submitting calls it.

The picker reads files without importing the target. It checks the public
name and then the defining function for re-exports. A partial stub package
can fall back to an adjacent file for a missing module. Parameter names,
order, positional and keyword binding, required inputs and async status
must match. When overloads disagree on a type, the picker shows the
alternatives and leaves that stub suggestion out. Source annotations take
precedence. A changed stub requires a fresh review.

These extra suggestions belong to the reviewed Flutter picker. The
`browse()` catalog and explicit `bind()` arguments keep their existing
contracts. A stub cannot grant permission to import or call a function.

## Use a reviewed function in a page

After checking the library and trusting its code, import one function in
your application. Python runs the module at import time. Save this as `app.py`.

```python
from calendar import isleap

import hug

leap = hug.library.bind(isleap, year=int)


@hug.page("/")
def home():
    return hug.form(leap, button="Check leap year")
```

Run `hug ui app.py` with the Flutter app extra and a desktop, or
`hug web --no-open app.py` and follow the printed local URL. Enter `2024` and submit for a
positive result. Try `1900` for a negative one. Only the page has a route.
The page is public here. For a restricted page, keep its provider and
permission checks on the page.

Bind once at module scope so the form has the same identity when a user
submits. Hug checks the live signature and leaves the original function
unchanged. The form calls it only on submission. Use `str`, `int`, `float`
or `bool` for every parameter, including annotated and optional ones.
Adding a parameter to the dependency stops the application until you review
it. For example, if a new version adds `*, rate=2`, decide whether users
should edit the rate. Add `rate=int` to expose it or write an ordinary
function that fixes the rate. Declared types and defaults must agree.
For example, an imported `sqrt` uses `hug.library.bind(sqrt, x=float)` even
though Python accepts `x` only by position.

Keep the import explicit. Never choose it from a request. Check the module
that Python will load in each environment, especially if a project file can
shadow a dependency. The application uses ordinary Python imports and
doesn't pin a catalog revision. Only public, unregistered functions with
ordinary scalar inputs qualify. Keep registered actions on their original
interfaces so their access rules stay in force.

A binding keeps the imported Python function object. When you call
`bind`, Hug checks the public name in the defining module, including its
`__all__` if present. A later change to a package alias won't redirect an
existing form. Removing an export doesn't revoke access to that object,
and changing its code in place can change its behavior. Enforce access
with a page provider. Restart the application after changing its libraries.

Static layout metadata records the import spelling and the input types written in
`bind`. It cannot confirm the installed signature, discover omitted
defaults or detect every change to a dependency. For a trusted
application, run `hug check app.py --runtime` in the intended Python
environment. It imports the application. If `HUG-LIBRARY-001` appears,
compare the function’s current parameters and defaults with the names
and types in `hug.library.bind`. Update the binding and any reset or focus
settings that refer to a renamed input, then run the check again.

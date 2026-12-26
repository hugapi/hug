# Inspect one trusted library function

Start with [static browsing](library-api.md). For a compiled function with
no matching stub, the catalog may show an unverified name and no inputs.
To ask Python for its live signature, first check the interpreter, library
and project you are about to trust.

```sh
hug library math.sqrt --inspect --trust-library --json
```

**Importing can run code with your permissions.** This step starts a
separate interpreter and inspects one function. Hug makes no call to that
function. The library's initialization and signature machinery can still
read or change data. Only inspect code you trust.

For a file-backed CPython math extension, the result looks like this.

```json
{
  "version": 1,
  "status": "inspected",
  "target": "math.sqrt",
  "origin": "math.sqrt",
  "kind": "stdlib",
  "fields": [
    {"name": "x", "binding": "positional_only", "required": true, "annotation": null}
  ]
}
```

Without `--json`, Hug prints a short description. Here `x` is a required
positional argument. The signature gives no type. After deciding to accept
floating-point inputs, open a form and submit a value such as 81.

```sh
hug web math.sqrt --trust-library --type x=float
```

## When math is built into the interpreter

Some Python builds have no separate math file. If `"math" in
sys.builtin_module_names` is true in the selected interpreter, explicitly
request the built-in origin.

```sh
hug library math.sqrt --builtin --inspect --trust-library --json
hug web math.sqrt --builtin --trust-library --type x=float
```

This option currently supports only `math.sqrt`. Hug verifies the built-in
loader and module identity. It refuses a file-backed substitute. The result
has `kind` set to `builtin`. Use `hug ui` in place of `hug web` to open the
native form when the desktop extra is installed.

## Read the result

- `target` preserves the chosen public name. `origin` identifies the defining
  function, which can differ for an alias or re-export.
- Fields follow signature order. Bindings are `positional_only`,
  `positional_or_keyword` or `keyword_only`. An optional field has a default.
  The receipt omits default values, docstrings and return annotations.
- A recognized scalar annotation is `str`, `int`, `float` or `bool`. A missing
  or unsupported annotation appears as `null`. A later binding can still
  fail if your type choice conflicts with a declaration or default.
- The worker suppresses ordinary import output and exception details.
  Unavailable signatures, private or sensitive parameters, variadic inputs,
  registrations and more than 32 parameters can prevent inspection. A
  failed inspection exits with status 2 and no JSON result.

Inspect and launch are separate decisions. Each starts a fresh worker.
An inspection receipt describes what that worker observed. It grants no
permission to launch, save or publish a function.

The CLI stops waiting after ten seconds and accepts at most 64 KiB of
inspection output. If inspection times out, check module initialization
and interpreter shutdown before trying again. Stopping the worker cannot
undo effects of an import.

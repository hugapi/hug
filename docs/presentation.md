# Change the shipping form without editing Python

A temporary `hug ui` form can read display settings from a sibling TOML
file. This is a hand-edited experiment for [HOPE 313](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-313--Visual-Interface-Authoring.md).
The format may change.

From `examples/shipping`, run `hug inspect calculate_shipping` to see the
inferred input names and types. Create `file.hug.toml` beside `file.py`.

```toml
[calculate_shipping]
button = "Get quote"
order = ["international", "weight"]

[calculate_shipping.fields.weight]
label = "Weight (kg)"
hint = "Include packaging."
```

Run `hug ui calculate_shipping`. Tab through the form. International comes
first, then Weight (kg) with its hint, then Get quote. Opening the form
imports the trusted module. It does not call the shipping function.
Submitting the form **does** call it. A weight of 10 with International
unchecked still returns 12.5. Labelling the unit never converts a number.

## Keep changes easy to review

- Use the source filename with `.py` replaced by `.hug.toml`. Save a regular
  UTF-8 file up to 64 KiB. Put each function's settings under its own name.
- Save only the differences. Omit `order` to use signature order. If present,
  it must list every public input exactly once. A private input cannot be
  added. A renamed field needs a matching edit to its table and any order list.
- Use nonempty, printable single-line text for button, label and hint.
  Hug escapes the text as HTML. All copy is visible to users. Keep secrets
  out of it. Settings for handlers, credentials, permissions, field types,
  defaults and validation are rejected.
- Restart `hug ui` to read changes. Delete the file and restart to restore
  inferred settings. Hug never writes the TOML or Python file.

This experiment applies only to temporary forms. Authored pages and routes,
Python calls, command options and the HTTP schema keep their own definitions.
Static inspection shows the inferred controls and does not yet report the
winning source for each display setting. There is no visual editor or
isolated synthetic preview. Use a harmless local example when trying forms.

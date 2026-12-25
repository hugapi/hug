# Design principles

A developer opening a function should immediately recognize the fields,
understand where their values came from and know what a save will change.
A reviewer should be able to follow a submission from the visible control
to the Python that enforces permissions, validates data and writes it.
A maintainer should be able to uninstall hug designer and continue working.

## Decisions the product must make visible

- Who owns this value? Show the source, inferred default, saved override
  or unsaved change. Describe unknown behavior as unknown.
- What will happen on submit? Show the callable, data selection, reset and
  focus targets and dependent readers that hug can resolve. Leave policy,
  access, storage and effects in ordinary Python.
- What will run? Use synthetic data in the editor and require deliberate
  launch of trusted code outside the design session.
- What will change? Show the exact diff before saving, make edits
  reversible while drafting and preserve unrelated hand edits.
- Can someone use it without a mouse? Provide visible focus, keyboard
  movement and inspection, clear errors and an accessible alternative to
  every drag operation.

## Visual direction

Use the [classic website's blues and slab-serif headings](https://github.com/hugapi/website/blob/2a086b72c9a17bb424b389dc6764603b5f646f03/hug_website/static/stylesheets/screen.css)
as references. The small koala and blue toolbar identify the editor.
Application pages begin with their own content and use their own tab
titles. Keep safety notices below inert previews. Use system fonts,
high-contrast text, restrained blue selection states and a visible focus
outline. A narrow display should retain every editing operation.

Measure this against real tasks. Check time to first edit and first
working submission separately. Count failed attempts, concepts learned
and decisions a reviewer must recover. Repeat the study after hand edits,
refactors, failures and changes in access rules.

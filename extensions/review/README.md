# Optional review rehearsal

Install this wheel in a disposable Hug environment. Inspect with
`hug extensions inspect hug-review`. Enable only after reviewing the code.

```toml
[tool.hug.extensions]
enabled = ["hug-review"]
[tool.hug.authoring.review]
provider = "fake"
```

Pipe `hug check . --readability --json | hug ai_review`. Review the
deduplicated rule IDs and repeat with `hug ai_review --confirm DIGEST`.
The built-in extension --preview flag shows dispatch metadata only.
No model, code, filenames, sample values or line numbers are sent.
Even IDs may reveal concerns. The digest binds context, never authority.
Only a deterministic fake ships. For a separately audited integration,
call dispatch(preview(report), confirmation, provider) with a trusted
callable that accepts one JSON string. Treat its answer as untrusted.
Do not enable third-party code in an untrusted project. Remove the
enabled entry and uninstall the optional wheel to opt out.

To integrate a model, register a public `function` hook in a reviewed
provider wheel. Enable its distribution alongside hug-review and set
`provider = "distribution:hook_name"`. The CLI resolves its manifest,
shows the destination and binds that destination and payload to the digest.
Only a matching confirmation loads the selected function. It receives
one JSON string and returns a JSON-compatible result. Pick a provider
with explicit cost, timeout and retention controls. Providers run as
trusted installed Python with process access, outside the static boundary.

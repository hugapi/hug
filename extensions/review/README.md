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
deduplicated rule IDs, bundled explanations and destination. Repeat with `hug ai_review --confirm DIGEST`.
The built-in extension --preview flag shows dispatch metadata only.
Only the IDs originate in the report. The public `hug.authoring.explain`
lookup supplies the rationale and fix. No code, filenames, sample values
or line numbers are sent.
Even IDs may reveal concerns. The digest binds context, never authority.
A deterministic fake is the default. For a separately audited integration,
call `dispatch(preview(report), confirmation, provider, destination)`.
Use a unique, stable destination for each trusted callable that accepts one JSON string. Treat its answer as untrusted.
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

## Use a trusted offline model

Set `provider = "local"` in the same review table for a local server
that supports chat completions over a Unix socket. Keep its private socket
outside the repository. Start the model yourself with networking disabled.
Choose the model and socket explicitly on the command line. Hug never
installs, starts or discovers a server.

```sh
hug check . --readability --json | hug ai_review --local-socket "$SOCKET" --model "$MODEL"
hug check . --readability --json | hug ai_review --local-socket "$SOCKET" --model "$MODEL" --confirm "$DIGEST"
```

The first call only checks socket metadata and prints the request body
and destination. Review them before substituting the digest in the second
call. Changing the model, rule set or socket identity invalidates it.
Confirmation sends one request. No redirects, proxy lookup, retry, file
edits or response execution. The local server controls its own logging
and connectivity. Keep the fake provider unless you trust that server.

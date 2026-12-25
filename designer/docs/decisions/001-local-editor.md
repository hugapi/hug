# 001 · A separate distribution in the hug checkout

Accepted for development on 25 December 2026. Revisit with installation,
browser accessibility and interoperability results.

A form editor needs the exact field metadata and rendering decisions used
by the installed framework. A second renderer or independent source parser
would give a misleading preview when binding or publication rules change.

Keep the Rust crate, lockfile, tests, distribution and frontend under
`designer/`. Link the hug crates from the same checkout and install the
editor through a separate wheel. Serve embedded assets on loopback. Use
ordinary DOM controls and a sandboxed document for the actual preview.
Store sparse form choices in hug TOML and limit Python writes to an
explicitly selected supported page, with a diff and a second validation.

A separate repository would need versioned source and renderer artifacts
for each coordinated change. Revisit that boundary once the contracts are
stable. A native or packaged webview could improve window integration but
would add platform testing and distribution work. The local browser gives
us the browser's own form controls, responsive layout and accessibility
tree. It introduces a session boundary that needs origin checks and
private URLs. See the [research comparison](../../RESEARCH.md).

The build requires a complete checkout. Separate installations must use
aligned wheels. A standalone source archive needs staged framework
sources. There is no application-side JavaScript build or dependency on
the editor. Unsupported Python is a reason to inspect or return to code.

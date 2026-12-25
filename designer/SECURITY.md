# Local editor trust boundaries

Use a trusted installation and a working directory whose writers you
trust. Inspecting an unfamiliar project is different from running it.
Use a disposable copy and a separate environment if the project is
unfamiliar. Review the code before executing Python, build hooks or
runtime examples. Do not serve the editor through a public proxy.

- **Browser.** The service binds to loopback. The private URL fragment
  becomes a per-tab session token and is removed from the address bar.
  Requests to the API require the exact host, origin and token. Anyone
  with the link may be able to read or edit the selected project. Stop
  the session when finished. Do not paste the link into reports or logs.
- **Discovery.** hug reads public symbols statically. Source metadata,
  labels and documentation may still contain information the developer
  considers sensitive. Keep credentials out of all display properties.
  A public name establishes no access rules.
- **Preview.** Only the trusted renderer supplies HTML. The iframe has
  no script or form-submission permission. It can be inspected by the
  parent for selection. No user code, handlers or live data belong in
  this path. The editor needs no third-party CDN, account or telemetry.
- **Save.** Review property names and every changed line. A diff can
  include other content from the same line. The server accepts a
  discovered target and structured operations. It checks revisions
  and the candidate again before writing. A digest binds review to
  bytes. It cannot establish that a human read the diff.
- **Run.** Launching a trusted application can import code, register
  routes, read records and perform writes. Inspect dependencies,
  permissions and public data first. Use fictional data in demos.

The [source adapter](docs/jump.md) can launch a configured editor.
Check workspace trust before opening unfamiliar projects. The [run
controller](docs/run.md) can start a separate process with local access.
Review each capability before sharing a machine. A private session URL
is sensitive even when no Python source is editable. Stop independent
servers before a grouped save. An unrelated reader may observe part of
a change. [Restart history](docs/history.md) is optional plain text and
can contain project names, routes and display strings.

## Recovery and review

Review [storage guarantees and limits](docs/storage.md) before editing
a shared directory. Maintain version-controlled backups. An interrupted
session can lose unsaved drafts. Stop concurrent writers, inspect the
working tree and preserve any displaced copy before retrying. Do not
assume a failed response proves that no bytes were saved.

Report security issues privately through the [framework process](../SECURITY.md).
Include versions, platform and a minimal fictional reproduction. Remove
private URLs, absolute local paths, credentials and project data. A
release needs independent review of local browser isolation, malicious
project inputs, link and directory races, publication boundaries, build
provenance and every supported platform.

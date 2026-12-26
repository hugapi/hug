# Rehearse a report, a conflicting update and a role change

A visitor has reported a broken lobby display. Can a second reporter
see the issue? Can two reviewers overwrite one another? Does a reviewer
who loses access still have a working form?

Use [the two-page application](triage.py) and [its issue desk](desk.py)
in a disposable local directory. This example has separate reporter
and reviewer views. The [Hug issue list](../../../examples/issues/README.md)
is a different application. Its authenticated HTTP routes keep each
account's issues separate. The [earlier study](sites.md#private-issue-lists)
checks that behavior without changing its export list.

## Inspect without running

With the [paired installation](../../tools/README.md), run these
commands in a POSIX shell from the checkout root.

```sh
DEMO=$(mktemp -d)
cp designer/research/acceptance/desk.py designer/research/acceptance/triage.py "$DEMO/"
cd "$DEMO"
hug design --web triage.py
```

1. Open `reports` at `/`. Check the `reporter` provider in `desk.py`.
   The form calls `submit`. Its success event updates `mine`. Read how
   that function selects only issues owned by the current reporter.
2. Choose **Edit display text** and change **My reports** to **Your reports**.
   Review the Python diff and save the one-line edit.
3. Open `triage` at `/triage`. Check the `reviewer` provider, `queue`
   reader and `update` action. This table includes all reports. Both
   tables display only number, title, status and revision. Neither
   returns the contact address or internal owner field.
4. Inspect the two guards and both readers in Python. The selected entry
   only exports `reports` and `triage`. Its ordinary functions live in
   a separate module. Export choices control discovery. The providers
   and checks in each operation enforce the access rules.

No issue records are needed to edit the heading. The automated check
adds a marker to a disposable copy of `desk.py` during inspection.
Importing that file would create an unexpected file. After saving, it
checks the complete source and restores the original function module
before starting a Hug-only worker.

## Exercise the running application

Use [two installed environments](../../docs/runtime.md) with
[Playwright and Chromium](../../benchmarks/browser.md) in the combined
environment. From the checkout root, run the following.

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
"$CHECK/both/bin/python" -IB designer/research/acceptance/test_triage.py -v
```

The [scripted exercise](test_triage.py) creates three synthetic accounts
and four isolated browser sessions. Each run uses fresh random tokens
passed only to the test worker and requests to its loopback address.
The application in **Run locally** has no test tokens and should deny
access. Never put tokens in a page, a URL or a source file.

| Actor and step | Expected result |
| --- | --- |
| Lin opens **Lobby display does not wake** with a fictional contact address | Issue 1 opens at revision 1. Both fields clear and the title regains focus. |
| Sam reloads the reporter page | Lin’s title is absent. |
| Ada opens the queue in two sessions | Both sessions see revision 1. Neither sees Lin’s address. |
| First session chooses **investigating** | Revision advances to 2. |
| Second session submits **resolved** against revision 1 | The update is refused. The refreshed table shows **investigating** at revision 2. |
| First session chooses **resolved** against revision 2 | The queue and Lin’s reloaded table show revision 3. |
| A local test operator withdraws Ada’s role | Reloading the queue returns HTTP 403. Lin retains access to the reporter view. |

A second case uses HTTP requests with real session cookies and form
tokens. It checks malformed email, forged actor and status inputs,
invalid status choices, access to the wrong page and rejection of an
already open form after role withdrawal. The final read confirms that
the attempted changes did not apply.

## Limits and evidence

This is a scripted rehearsal with test identities. It supplies no
evidence about unaided completion time or production authentication.
The fixture keeps records in memory, with a single worker and a
test-only `review-paused` file. Restarting the worker clears reports.
The private address remains in the worker's memory. The checks cover
the tested responses and browser content, without auditing logs or
external infrastructure.

On 25 December 2026 both cases passed on Linux x86-64 with CPython
3.12.16, Playwright 1.66.1 and Chromium 161.0.8219.4. Five earlier
blog and HTTP tracker checks also passed on this pair with Jinja
3.1.6 in a separate Hug environment.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `8a729bb7` | `0729b5edc6a47d522826e0997459218c8b49ebd8319e1e3fa065cc7377078d21` |
| hug-studio 0.1.0a1, py3-none | `8bcb00347658db88529308143f3497e9e3dbeff858a50fda7cc542d66ad5bdb0` |

# Run the issue desk on desktop and web

Start with [the issue desk](issue-desk.md). A reporter should see only
their own tickets at `/`. A reviewer should see the queue at `/triage`
without contact details. The two pages have different account providers.
Choosing a desktop page selects which provider checks the sign-in.

The installed exercise (`7d29a570:designer/research/acceptance/native_issue.py`) takes the actual `app.py` and
`desk.py` bytes saved and exercised by the [browser case](test_issue_desk.py).
It opens both pages in separate native launches, then uses the native editor
to change the queue address. The app's Python functions handle access,
projection and stale revisions throughout.

## Reproduce the exercise

Use the [paired installation](../../docs/native.md) with a matching
[separate runtime](../../docs/runtime.md). Install PySide6 in both.
The runtime must have hug alone, without hug studio. The test uses
[Playwright and local browser binaries](../../benchmarks/browser.md).
If Playwright uses another interpreter, set `HUG_STUDIO_BROWSER_PYTHON`
to its absolute path. That interpreter also needs both matching wheels.

Run from the repository root with the paired environment active. Set
`GUIBUILDER_HUG_ONLY_PYTHON` to the absolute path of the separate runtime's
Python. This uses local listeners, disposable projects and random test
accounts. No personal credentials are needed.

```sh
export QT_QPA_PLATFORM=offscreen
for browser in chromium firefox webkit; do
    GUIBUILDER_BROWSER="$browser" python -IB \
        designer/research/acceptance/native_issue.py -v || break
done
```

For a trusted copy with test accounts already configured, the desktop
commands before the address change are `hug ui --native --sign-in app.py`
and `hug ui --native --page /triage --sign-in app.py`. Enter the account's
full Authorization value in the sign-in window only. The example accepts
a bearer value assigned to one fictional account. By default it denies
everyone. Launching each command creates a fresh in-memory issue store.

## What to check

| Action | Observed result |
| --- | --- |
| Create both pages in the web editor and exercise them with two reporters and two reviewer sessions | Each reporter saw their own issue. One reviewer lost a race, found the new revision, retried and lost access after role withdrawal. |
| Open the original desktop reporter page | Cancel closed the prompt. Ada was denied. Lin saw an empty list despite Sam's earlier issue. After filing, only Lin's issue appeared. The fields cleared and focus returned to the title. |
| Select the original desktop `/triage` page | Lin was denied. Ada saw number, title, status and revision. Applying **all** to the table preserved the unfinished status update in the form. |
| Advance the issue to investigating while the form still has revision 1 | The desktop submission reported “No change.” The table showed investigating at revision 2. Retrying with revision 2 resolved it at revision 3. |
| Withdraw reviewer access with another edit pending | The next submission hid the form, cleared the rows and changed the window title to **Access required**. The reporter still saw resolved at revision 3. |
| In the native editor review a move of `reports` to `/reports`, then edit a comment beside the provider before saving | The save was refused. The proposed route remained in the dialog and both files retained the current disk bytes. Canceling left the original reporter route at `/`. |
| Open `triage`, choose **Page → Change route**, enter `/review`, review and save | The review identified `reviewer` in `desk.py`. Approval was required. Applying the reviewed diff independently reproduced the saved file. Only the route literal changed. No import marker appeared during discovery or preview. |
| Reopen in the web editor and run both versions of the changed app | The web editor still reported both providers. The local web worker returned 403 to anonymous and wrong-role requests, 200 to the appropriate role and 404 for the retired route. The desktop refused the old route and required sign-in at the new one. The reviewer workflow passed again with `--page /review --sign-in`. |

## Evidence and limits

On 25 December 2026 the browser exercise and three desktop checks passed
together on Linux x86-64 with Chromium, Firefox and WebKit on both
protocols 25 and 26. Chromium also passed a repeat run on protocol 25.
The web editor used CPython 3.12.16 and Playwright 1.66.1. The desktop
editor and separate runtime used CPython 3.15.2 and Qt with PySide6 6.11.2.
The test responds to the masked sign-in dialog first. It waits for the
visible application window before looking for the table and form.

| Protocol | Installed wheel | SHA-256 |
| --- | --- | --- |
| 26 | hug 3.0.0a2 | `a2cf83e9b31c50d49034edef9245b4c8263ae427b0a4ae473d5ae8e8c2c47369` |
| 26 | hug-studio 0.1.0a1 | `c3ba08150a364679aead5dbf449d2c0462abc9ef927cec535292817430ab839c` |
| 25 | hug 3.0.0a2 | `906714e5b040b23720854271581c7eb88f58be48de3ee560ab7270e78c382a42` |
| 25 | hug-studio 0.1.0a1 | `7690abcd0240791e58dc007d821f9e85c1c7c387e438dd03db7508e20c43924d` |

The [web driver](native_issue_web.py) returns the two files only after
the browser test passes. The Qt observer (`7d29a570:designer/research/acceptance/native_issue_window.py`) runs
as a temporary package initializer beside the unmodified page module.
It supplies synthetic accounts through the real sign-in dialog. To model
a second user in the same desktop process, it calls the original Python
providers and actions to seed records and advance a revision. The stale
submission, retry and final refusal go through the Qt form. The browser
check uses two distinct reviewer sessions against one web worker.

The desktop launches use the CLI. This exercise does not test selecting a
non-root route via Studio's **Run app** command, sharing state across
processes, production authentication or a person's experience on a
physical desktop. The address change adds no redirect.

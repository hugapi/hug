# Build an issue desk with separate reporting and review pages

A visitor reports a broken lobby display. A second visitor reports a broken lift.
A reviewer starts work on the display while another session tries to mark the
same revision complete. The stale session needs to find the current row again.

Start with the Python actions in [desk.py](desk.py). The [earlier
exercise](triage.md) uses hand-written pages. This time make both pages in
hug studio, including a visitor filter that shares its name with an action
field. Neither visitor should have access to the review queue.

## Add a reader

Use the [paired installation](../../tools/README.md). From the checkout root
in a POSIX shell, copy just the functions into a temporary directory.

```sh
DEMO=$(mktemp -d)
cp designer/research/acceptance/desk.py "$DEMO/"
cd "$DEMO"
```

Append this to the copy of `desk.py`. The module already imports `Literal`.
The existing `queue` checks the reviewer's access and omits contact details
before the filter runs. The filter choices and selection can appear in URLs.

```python
def worklist(
    *,
    _actor: str,
    status: Literal["open", "investigating", "resolved", "all"] = "open",
):
    return [
        row
        for row in queue(_actor=_actor)
        if status == "all" or row["status"] == status
    ]
```

## Design both pages

Run `hug design --web .` in that folder. Choose **New page**. Keep `app.py` and
make the first page below. After its review and save choose **Manage page**,
then **Add page to this file**, and make the second one. Choose the correct
**Page access** provider each time.

| | Reporter | Reviewer |
| --- | --- | --- |
| Page function and route | `reports` at `/` | `triage` at `/triage` |
| Page heading | My reports | Review queue |
| Page access from `desk.py` | `reporter` | `reviewer` |
| Form | `submit` with **Open report** | `update` with **Update status** |
| On success | Clear `title` and `contact`. Focus `title`. | Keep defaults. |
| Table | `mine` | `worklist` |
| Refresh after | `submit_form.success` | `update_form.success` |
| Visitor filters | None | Check `status`. |

1. Choose **Create draft**. For the reviewer page, add **Text** before
   the form. Enter “Missing a row? Choose all, apply and check its revision.”
2. Search for the form, add it, then set its caption and success behavior.
   Add the table with **Public columns** `number, title, status, revision`.
   Set **Refresh after** and the visitor filter as shown.
3. Press Ctrl+S. Check the provider in `provide={"_actor": ...}`, form
   action and linked reader. The reviewer page should include
   `filters=["status"]`. The reporter page should have no such filter.
   Check that contact stays out of both tables. Acknowledge and save.
4. Compare the saved Python to `PAGES` in the [installed browser
   check](test_issue_desk.py). The editor needs no ticket data. Opening
   either page in a worker without a configured test account should give
   HTTP 403.

## Rehearse the conflict

The script creates a fresh project per run. It uses random credentials
for three fictional accounts and sends them only to the local Hug worker.
It supplies them through request headers. Keep real credentials out of
source files, links and screenshots. The demo uses ephemeral records,
a single worker and a local file for role changes. It has no sign-in page.

Use matching [Hug and paired environments](../../docs/runtime.md) with
[Playwright](../../benchmarks/browser.md) and the named browsers available
in the paired installation. Run from the checkout root.

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
for browser in chromium firefox webkit; do
    GUIBUILDER_BROWSER=$browser "$CHECK/both/bin/python" -IB \
        designer/research/acceptance/test_issue_desk.py -v || break
done
```

| Step | Observed result |
| --- | --- |
| Design with an import marker in the action module | No marker appeared. The only project change was the expected `app.py`. The test removed the marker code before launching Hug alone. |
| Lin reports the display and Sam reports the lift | Each reporter sees only their own row. Both review sessions see the two titles without either address. |
| Select **investigating** in the update form. Apply **open** to the table. | The unfinished update still has its number, revision and new status. The URL contains only the reader choice. |
| Submit the update, then try **resolved** against revision 1 from the other session | The second session reports no change. The display is no longer in the open queue. |
| Follow the hint and apply **all** | The display appears at revision 2. Resolving that revision succeeds. A refresh clears the investigating list. A browser with scripts disabled finds the display under **resolved** at revision 3. |
| Withdraw reviewer access with a form still open | Submission, a filtered table request and a full reload return 403. The submitting session removes its rows and focuses the warning. The reporters still see their own data and the display remains at revision 3. |

Invalid and duplicate status selections, and an attempted actor filter,
returned HTTP 400. The two older triage checks also passed on this pair.
This is scripted evidence for the tested views and responses. It does
not evaluate production authentication or unaided human completion.

The three-engine run passed on Linux x86-64 on 25 December 2026 with
CPython 3.12.16, Playwright 1.66.1, Chromium 161.0.8219.4, Firefox 162.0.1
and WebKit 27.2.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `659740ae` | `5c491f3af57414ffbc924875eccab70a636b12f6b2869b4672b4e0fcf07979c5` |
| hug-studio 0.1.0a1 | `0a253dffd771db9131f40df7bd7dbf2acd283e8b3d787a1861bf977326ba4d56` |

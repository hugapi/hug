# Let the reader choose when to update

A small count can update immediately after a save. Someone reading older
entries may prefer to keep their place until they ask for new data.

```python
@hug.page("/")
def home():
    entry = hug.form(add_note)
    return hug.column(
        entry,
        hug.table(count, columns=["total"], refresh_on=entry.success),
        hug.table(history, columns=["date", "note"], invalidate_on=entry.success),
    )
```

Each table takes one response to a successful submission. Use
`invalidate_on` with one form's success event. Use `refresh_on` for an
automatic read linked to one or several writers. See [table checks](../docs/table-checks.md)
for the declaration rules.

In Flutter, invalidation keeps the last visible rows and announces
**New data available. Refresh to update.** A rejected submission or
cancelled confirmation leaves the table alone. An old response arriving
after the save cannot clear that notice. A denied session still ends
access. Existing edit drafts stay independent, and Edit on stale rows
waits until the rows are current.

Choose **Refresh** to read the current page with the last applied filters.
An unapplied filter choice stays in the control. Applying filters or
paging also requests a new read. If a read fails, retry just that read.
Polling and refresh on return stay paused until a successful explicit read.
No operation here retries a write.

A tab reads on its first visit. A visited table can receive an invalidation
while hidden. Opening it again shows the notice without an implicit read.
The semantic HTML enhancement also marks the table and pauses polling.
A full website navigation can render a fresh document.

## Verify locally

Run the Flutter widget tests in `test/invalidate_test.dart` for paging,
filters, a late poll, failed refresh, denial and hidden tab behavior.
With a Playwright Python and installed development wheels, run

```sh
python flutter/test_invalidation_live.py --venv "$VENV" --chromium "$CHROMIUM"
```

The disposable page marks **Remove sample** as destructive. Escape and
default Enter cancel. Tab then Enter confirms once. The client and Python
call logs must both show an initial read, one write and no additional
read until **Refresh**.

## Two signed-in profiles

For [opt-in peer notices](../docs/table-checks.md#let-other-signed-in-tabs-know-a-table-may-be-stale),
a successful read subscribes that signed-in table to a single dirty flag.
The web host matches the declared audience, table key, writer key,
handler identities and bound resources within its one page. The private
keys do not leave the host. A check revalidates the provider and page
bindings. It cannot clear the flag or extend idle expiry. A successful
read clears it. A denied reader ends access. Closing the server drops
all flags. This adds no listener, external service or general publication.
Desktop and semantic HTML retain their existing local success behavior.

Run `test_peer_notices.py` with matching installed core, the
`test/peer_notices_test.dart` widget test and the paired browser trial.

```sh
python flutter/test_workshop_team_live.py --peer-notices --venv "$VENV" --chromium "$CHROMIUM"
```

The browser trial opts a disposable workshop into peer notices. It verifies
checks on tab return and explicit request, no implicit table read, intact
correction drafts, manual refresh, refusal of stale edits, sign-out,
reconnect without write replay and revocation.

## Waiting for peer changes

A successful web sign-in advertises `wait_changes` only on a page with
opted-in tables. The client may request a wait for unique placement IDs
after a successful read of each. A response names only requested tables
whose dirty flag is set. It contains no row, member, audience or count.
A failed refresh keeps an existing subscription and any pending notice.
Permission denial ends the session and wakes its wait without revealing
the flags. The existing one-shot `check_changes` remains available.

The server parks at most one request per session and eight in total.
A second concurrent wait gets a busy reply. The wait releases the shared
lock for other actions. It sleeps up to twenty seconds, bounded further by
idle and absolute session expiry. This is a wait budget. Time spent acquiring
the lock and checking access can add latency. Both before and after waiting,
the server checks the current identity and page bindings. A wait neither
reads a table nor extends the idle lifetime.

Run `python -IB flutter/test_wait_changes.py` with the matching installed
core. Eight backend tests passed in twenty consecutive runs, including
a write while all eight sessions waited, audience changes, failed refresh,
reader denial, expiry, sign-out and shutdown. In a separate loopback
HTTP rehearsal, a closed tab reproduced a broken pipe during reply delivery.
The server now discards disconnected replies without dispatching again.
Ctrl+C woke both remaining waits with denials and the process exited
without a traceback. These checks cover one local server process only.

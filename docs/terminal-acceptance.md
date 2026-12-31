# HOPE 336 · joint acceptance

Use fresh copies of examples/household_clock/app.py. Record package
revisions, renderer, dimensions and the interaction trace. No production
accounts, network deployment or family data are needed.

| Gate | Rehearsal | Remaining work |
| --- | --- | --- |
| Discovery and trust | Named untyped greeting, file, project picker, changed source and layout refused before import | Wider installed library and remote execution targets |
| Packaging | Linux x86-64 core wheel, no graphical client or display | Other operating systems, multiplexers, network SSH and locale matrix |
| Controls | Site tabs, pointer and keyboard, jump, prompts, list and reference editing, reviewed bounded local file | Full grapheme editing, cross-terminal clipboard and unbracketed paste safety |
| Journal | Installed SQLite fixture, activity ID, one write and refresh, correction, per-period totals and local chart | Complete custom home actions, arbitrary historical browsing, offline outbox and idempotent retry across transports |
| Safety | Workshop denial, valid sign-in and revocation, explicit correction replacement, failed read recovery | Two-user guarded Household Clock, revocation during modal input, opt-in platform vault |
| Presentation | Cell-aware stacking, compact grid, chart, projected columns, terminal accent, emphasis and narrow breakpoint | Calendar, placement-level cascade across hosts and accessibility matrix |
| Studio | Both hosts must inspect the fixture without opening SQLite or importing Python. Save an appearance rule and undo it. Launch only after approval, reject changed files. | Verify each supported context and target on paired installed clients. Record separate evidence for each. |
| Independent clients | Same Python page and SQLite file must reopen after Studio closes | Full Flutter desktop, browser and real phone comparison, background alarm evidence |

Run the installed interpreter with `-IB tests/test_tui.py` and
`-IB tests/test_tui_application.py` from the checkout. The latter tests
the actual shared application session in an isolated process with a
simulated terminal surface. Also exercise a real terminal with the
[manual steps](terminal.md). Never count bespoke application code as
general framework support.

## Component session and terminal trial · 31 December 2026

Implementation 7ebadf9ef on CLI 47d444644 with Flutter 0cc0db739 and
canonical hug3 6c13659f8. Final integration also includes hug3 5fa0bc890
and Flutter e20c06a55. The measured Linux core wheel b19f96868292 ran in a
fresh CPython 3.14.10 environment outside the checkout without graphics,
Textual, Rich or a display. See the [launch guide](terminal-composition.md)
and the measured tradeoffs in `research/terminal/README.md`.

| Scope | Evidence | Boundary |
| --- | --- | --- |
| Real PTY | `research/terminal/pty_trial.py` sent 12+3= → 15, ignored a bracketed command paste, +1= → 16, cleared, clicked 7 and resized from 40×16 to 80×24 and 120×32. Frames in `research/terminal/frames`. | xterm-256color, C.UTF-8, NO_COLOR. Pyte decoded the output. This is not physical display latency. |
| Responsiveness | First visible footer 222.69 ms. 60 clear/7 updates at 120×32 gave 3.707 ms median and 7.015 ms p95 to decoded cells. No output over an idle second. Original termios restored. | Single loaded Linux workstation. No remote network or energy measurement. |
| Live inspection | tmux calculator and ASCII high-contrast dial. Read reached 00:00:01, Home and Enter finished. Local OpenSSH 10.6p1 used a pipe to a disposable stdio server, no listener. It showed 15 for 12+3=. | Local transport only. No remote account, phone or external SSH host. |
| Lab | tmux showed the load log filter, j then Enter selected map.py, a accepted a synthetic patch, + moved the meter from 64 to 69 and explicit Distance submission returned 6.21 miles for 10 km. | Fictional files and decisions. Meter wheel and sdist checked after building from a copy. Load is local aggregate telemetry. |
| Protocol | Textual Pilot and the Flutter session pool matched calculator revisions 1, 12, + 12, 3, 15 and dial Read, Finish. 32 simultaneous equal-revision requests accepted one. | Projection comparison, not a newly driven Flutter desktop or web session. No automatic retry. |
| Journal and safety | Installed SQLite scenario exercised four 120 ml writes, 480 ml per selected period, correction without a write on selection, stale rejection, overdue timer and zero. Separate workshop denial, sign-in and revocation. Real PTY verified masked paste, F4 newline, resize and interrupt recovery. | The journal scenario uses a simulated screen. Two-user journal, exact DST/paging matrix, idempotent transport replay and device alarms remain open. |
| Studio | 323 Rust tests including stale label edits and opaque bindings. 489 Flutter tests including synthetic 40×16 and 80×24 selection, fallback, overflow and inherited appearance. Web build and 12 Flutter component/clock tests passed. | Computed Python trees stay opaque. Grid preview shows reading order. Studio cannot edit Python widget factories or arbitrary Python override maps. Paired live editor launch was not repeated. |

Core workspace passed 820 Rust tests. The installed combined suite ran
315 tests with 13 skips. Ten focused tests passed with optional adapters.
The independent review of 85b4beecb found lost pasted text, idle expiry,
input precedence, focus trapping, overlapping writes, timer and preview
issues. A re-check of 7a09f04cf found that a shortcut stole Enter, ignored
widget keys could exit, and multi-line pastes could lose data. Revision
7ebadf9ef distinguishes navigation from shortcuts, bubbles ignored keys,
preserves tabs and line breaks and explicitly rejects unsafe paste.
The last fixes were tested locally without another independent sign-off.
Full Unicode grapheme clusters,
suspend/resume across all terminal families, accessibility hardware and
platform vaults remain unqualified. The proposed clarification in
`docs/terminal-interop.patch` targets HOPE revision 30f647bc0. No proposal
status or release state changed.

## Reconciled with hug3 7a791034e · 31 December 2026

Component views can now contain version 2 forms and checkboxes. The
installed wheel passed 847 workspace and 324 Studio Rust tests with
formatting and clippy clean. Each of 462 Python test files ran in its own
process with the optional MCP, template, Textual, Rich and Pillow packages.
Five files failed: constructor evidence, generic evidence, type
intelligence, HTTP interop and composition interfaces. An unmodified hug3
wheel fails the same named tests on this workstation, so they are open
there too. A tmux session on the core-only wheel added two family board
chores, pasted two lines as text, checked an item and resized from 40×20
to 80×24. Studio sources are unchanged from the revision whose Flutter
tests passed. No Flutter window was driven for this merge.

An independent review of 4907be49e reproduced a double-click that skipped
the approval of a destructive form in Textual, cursor damage from leading
combining marks, a null toggle that invented an empty value, paste into a
hidden editor and color under NO_COLOR on ordinary pages. Each has a fix.
Form and pointer cases have regression tests. A pointer approval now needs
a selecting click and a later confirming click.

## Linux development rehearsal · 28 December 2026

The core wheel (SHA-256 prefix `c6eb69ff`) ran the journal without a display
or graphical client. In tmux the Amount chart showed 480 ml from four logs.
The installed session tests also cover a stale draft, rename with stable
references, starting a backdated countdown, repeat due from start, refusing
an empty amount and accepting zero. Access denial and revocation use the
separate workshop fixture.

Studio revision `0194a8cd` (wheel prefix `19b2fb7a`) launched and stopped
Konsole under private KWin from Linux and Chromium. Chromium exercised
page previews, terminal emphasis, undo, redo and stale refusal. The first
sample used a name that prevented static verification of Activities.
The revised sample uses `manage` and checks all four destinations in
the source test. Both installed editors then showed all four labels and
repeated their real Konsole launches and stops.

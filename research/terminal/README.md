# Terminal renderer decision · Linux x86-64 · 31 December 2026

Keep curses as the thin tty owner. Put measurement, layout, inputs and
the widget contract behind an embeddable Python view. The existing form,
journal and command explorer already have approved file reads, masked
authorization, typed drafts and correction semantics. Replacing that host
would require requalifying those paths. Use Textual for applications that
already own its loop and Rich for a styled renderable. Neither belongs in
the core install. Keep the pipe client experimental.

## Capability and cost ledger

| Candidate and reference | Redraw, layout, input | Extensibility, portability and maintenance |
| --- | --- | --- |
| [CPython 3.14.10 curses](https://docs.python.org/3.14/library/curses.html), ncurses 6.5 | Recompose spans on event, let curses diff virtual and physical screens. Mouse, keypad, resize, color pairs. No idle frame for a static view. | No extra wheel on tested Linux. Hug owns width, clipping, shortcut and editor semantics. Requires curses and terminfo. Windows unqualified. |
| [Textual 6.11.0](https://textual.textualize.io/guide/testing/) | Widget focus, timers, CSS and event loop. Our embed participates in Tab traversal and bubbles unclaimed keys. | 2,726,976 bytes of distribution records before dependencies. Strong choice for a foreign shell. Additional dependencies and loop ownership make transparent nesting unsafe. Pilot tests are headless. |
| [Rich 14.2.0](https://rich.readthedocs.io/en/stable/live.html) | Renderable text and styled runs. Live can refresh automatically but needs a separate input policy. Here the host decides when to print. | 954,420 bytes before dependencies. Good output adapter. We own composition, overlap and interaction. Do not parse application text as markup. |
| [prompt_toolkit 3.0.52](https://python-prompt-toolkit.readthedocs.io/en/stable/pages/full_screen_apps.html) | FormattedTextControl projection, keyboard bindings, buffers and full-screen layout available. Prototype exercises the control alone. | 1,380,539 bytes before dependencies. Worth evaluating for advanced editing. Integrating its input loop would replace our modal and auth handling. |
| [Ratatui 0.29.0](https://docs.rs/ratatui/0.29.0/ratatui/struct.Terminal.html) | Diffed TestBackend with Paragraph. Separate process parses a v1 root and resolves a shortcut into a revision-bound event. No tty or real backend in this probe. | 753,416-byte combined release probe. Rust widgets and backends could support a native shell. Shipping another binary and maintaining protocol lifecycle, Unicode and focus parity is unjustified by this trace. |
| Rust 1.100.1 raw cells | Same pipe and event protocol, fixed 80×24 scalar buffer, full overwrite. No wide cells, input decoder, diffing, palette or restoration. | Lower bound on a custom solution. Every missing feature becomes renderer maintenance. No production binary. |

The package sizes sum RECORD entries in this environment. They do not
measure compressed downloads or dependency trees. Linux is the only
measured platform.

## Reproduce

From the checkout with a disposable installed Hug wheel and Python 3.14,
install the exact optional versions above and pyte 0.8.2. Supply a second
clean, core-only interpreter to the PTY trial. Run the Rust build from
the repository root. The nested workspace is excluded from the core build.

```sh
cargo build --locked --release --manifest-path research/terminal/Cargo.toml
python -I research/terminal/probe.py
python -I research/terminal/compare.py
python -I research/terminal/pty_trial.py "$CORE/bin/python" frames
```

One loaded-host sample, 60 alternating 7 and clear events after the first
frame. Times are milliseconds. Start includes Python imports after entering
the benchmark, opening the example and first projection. RSS is Linux
process high water in KiB. Child RSS includes the inherited launch peak,
so do not add it to parent RSS as a unique memory estimate.

| Probe | Start | Python RSS | Child RSS | p50 | p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cells | 121.67 | 27752 | — | 0.660 | 1.052 |
| Rich | 213.09 | 30032 | — | 8.044 | 14.498 |
| Textual | 484.93 | 44852 | — | 22.280 | 31.277 |
| prompt_toolkit | 201.35 | 44496 | — | 5.579 | 16.529 |
| Raw pipe | 53.01 | 27132 | 26876 | 0.643 | 2.157 |
| Ratatui pipe | 52.91 | 27304 | 27304 | 0.671 | 1.230 |

These stages differ. Cells stops at spans, Rich prints to memory,
Textual requests refresh and yields to Pilot, prompt_toolkit constructs
content, and Rust stacks labels vertically and returns an event over
stdio. The pipe never logs a session envelope. Neither Rust run is a
complete keypad. Startup varies under concurrent builds and cache warmth.
Only the separate installed PTY measurement includes terminal output
decoded to visible cells. It also verifies no output over an idle second.

## Reconciled wheel · d513fedcf

The final wheel SHA-256 is
`e84f12b066a3d28825ba7762ed9e1db1cda971fc80352c675be8e8140c157a99`.
It includes canonical 5fa0bc890, the e20c06a55 window pool changes and
the embedded guides. The isolated offline checker verified the source
archive, wheel contents, clean install, protocol 28, 148-file offline
manual, reinstall and uninstall. The earlier session and renderer trials
are recorded in `docs/terminal-acceptance.md`.

* Clean core interpreter, outside the checkout, ran 327 combined TUI,
  command, bundle, Level Zero and shared UI tests with 13 optional skips.
  The expanded environment ran all 76 terminal tests with Textual, Rich,
  Pillow 13.0.0, idna 3.22 and the locally built tasks wheel. The PTY
  frame files at all three sizes matched. A fresh 60-key run measured
  305.06 ms to the initial footer, 5.076 ms median and 10.732 ms p95.
* The installed HOPE 336 verifier checked 38 requirements in core and
  checked 336-approval and 336-postcards separately with idna and Pillow.
  The HOPE harness suite ran 42 tests with 3 skips. No full manual
  certification is claimed. The proposed HOPE 336 clarification applies
  with git apply --check at 30f647bc0.
* A fresh keyboard-only tmux trial used a disposable copy of Household
  Clock with DISPLAY and WAYLAND_DISPLAY unset. At 100×40, press 4,
  create Paint with unit ml, press 1 and select Paint. Enter 120, move
  to Record and submit. Repeat three times using Ctrl+P to find Quantity.
  Press 3 and inspect the Day row in `frames/journal.txt`. Select Chart
  this page and Amount for `frames/amount.txt`. Return with q, press 2,
  select entry 5, jump to Note, type checked and confirm Correct with
  yes. Quit and reopen with `hug tui --page /journal app.py` at 80×24.
  Entry 5 showed revision 2, checked and 120 ml.
* Rust workspace formatting, clippy with warnings denied, 820 workspace
  tests, 323 Studio Rust tests, 489 Studio Flutter tests, Studio web
  build and 12 Flutter component and clock tests passed. Static preview
  tests include an inert module that raises on import and synthetic
  control kinds without private action arguments. The extension boundary
  scan covered the source tree and both copied widget archives.
* The implementation stack keeps 47d444644 as first-parent foundation.
  The separate CLI startup branch changes launcher installation and the
  standalone experiment exports a different command packaging path.
  Neither is required to render v1. The merged CLI branch already supplies
  lazy public exports, typed forms, diagnostics and command registration.
  Reconcile later CLI work separately with its owner before integration.

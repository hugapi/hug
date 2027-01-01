# Start work on hug 3

For [interactive terminal applications](docs/terminal.md), run the
[Household Clock checklist](docs/terminal-acceptance.md). Keep activation
of the existing beta and private clients separate from development trials.

For [portable persistence](docs/portable-persistence.md) and the
[linked journal](docs/linked-journal.md),
keep the development wheel separate from the installed responsive trial.

The [personal application trial](PERSONAL_PLATFORM.md#responsive-linux-update)
uses core eee5a44b, renderer eb76f079 and studio 84c2656f.
Core d5181998 and studio 59d9bef1 remain available for rollback.
The previous [Flutter-first checkpoint](FLUTTER_FIRST.md) uses core be2eac09 and
studio 81f678de. New beta terminals use Flutter for apps and studio.
Desktop apps and Studio now use Flutter. The Qt adapters and native dependency extras have been removed.

Use **hug3** as the canonical base in an isolated task worktree. Run `git log -1 --oneline` for the checkout and
`~/Projects/hug-beta/start status` for the installed pair. The foundation
runtime is **5d325709**, with optional studio built at **b7a20553**.
The intervening studio changes are regression tests. Merge 065d979b
incorporated execution 6d378cae including overnight d97e8a18.
Merge b7a20553 incorporated studio 1ed246b0. Branches remain intact.
Same package versions and protocol can hide different static readers.

Read [the four small programs](docs/offline-trial.md) before designing a
new abstraction. See [ROADMAP](ROADMAP.md) for accepted HOPEs and gates.
Search [status](IMPLEMENTATION_STATUS.md) by feature for past evidence.

## Change map

| Need | Start here |
| --- | --- |
| Understand a file without importing | Rust `crates/hug-source` parses symbols, layout, examples and public fields. `hug-author` plans reviewed changes. |
| Add a scalar rule | `hug-core/src/bounds.rs` compares values. `hug-source` recognizes literal declarations. `python/_hug_dev/_invariants.py` binds trusted live annotations through the native extension. Test both paths. |
| Run trusted code | `hug-cli` selects the target and host. `python/_hug_dev/_worker.py` owns Python execution. Keep separate workers and optional AWS dependencies isolated. See [execution](MORNING.md). |
| Change a page | `python/_hug_dev/_components.py` describes controls and events. `store.py` handles explicit persistence. Keep updates conditional on the observed revision. `Page.map` projects loaded rows without duplicating continuation logic. |
| Change presentation | `hug-render` supplies semantic HTML. The default Flutter clients use `flutter/runtime.py` with separate native and local web transports. |
| Edit visually | `designer/` has a separate Cargo workspace and wheel. Keep previews inert and saves reviewable. Test reopen and stale edits in both hosts. |

Never infer permissions from visibility. Keep hints distinct from validation.
Selecting a bare parameter by name can use text. Automatic discovery
still needs stronger evidence. Direct Python calls bypass adapter rules.
A saved action followed by a failed read needs a refresh, never a replay.

## Short verification loop

Use a clean checkout, Rust and a disposable Python environment with
[build dependencies](packaging/README.md). Use a fresh output path per wheel.

```bash
cargo test --locked -p hug-core
cargo test --locked --manifest-path designer/Cargo.toml
python tools/build_hug.py target/foundation-dist
python -IB tools/check_wheel.py target/foundation-dist --receipt target/foundation.json
python -m pip install --force-reinstall target/foundation-dist/*.whl
(cd tests && python -m unittest test_foundation test_invariants)
```

For desktop tests install the matching hug-flutter wheel and use an isolated display.
The Flutter pipe tests use a disposable peer without a running display. Build studio against
the same source using [its own checks](designer/tools/README.md).
Run formatting, lint and the affected renderer tests per [contributing](CONTRIBUTING.md).

## Switch safely

Follow [the paired rehearsal](PRIVATE_BETA.md#maintainer-handoff).
Use the checked wheel receipt, full source revisions and an older protocol
for the [candidate check](packaging/candidate.md). Keep the SDK wheel set.
Recreate the active pair in scratch, then stage the candidate and bind
its verified Flutter bundle to the pending receipt. Test update, rollback,
a second switch and an untouched project marker. Verify the live receipt
hasn't changed before repeating there. Keep old slots and sessions.
Use `start rollback` and reopen a shell to return to the previous pair.
Create lessons once with `python tools/beta/foundation.py NEW_DIRECTORY`.

## Next work

1. Compare static and runtime rule descriptions with one fixture across
   studio and apps. Fields render today. Explain bound provenance and
   support differences without adding more validators in Dart.
2. Extend the [workshop correction](docs/workshop-team.md) to more result
   shapes while retaining revision checks and explicit writer authority.
3. Verify access and reconnect on physical phones. Mobile browser trials,
   isolated emulators and device installation have distinct evidence.

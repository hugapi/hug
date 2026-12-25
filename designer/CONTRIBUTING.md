# Work on hug designer

Read the [hug guide](../CONTRIBUTING.md), [roadmap](ROADMAP.md),
[status](IMPLEMENTATION_STATUS.md) and [compatibility log](INTEGRATION.md).
Use a separate checkout, Rust target and disposable environments. Keep the
editor optional. Changes to the shared CLI, Python API, components and
rendering need a coordinated framework review.

## Local checks

Start with the [build and install rehearsal](tools/README.md) from the
repository root. Use a fresh wheel directory on each build. Keep separate
installed environments for the designer and the hug-only runtime as
described in [the test guide](docs/runtime.md). In the combined environment
install the development check tools shown in
[the workflow](../.github/workflows/hug-designer.yml). From this directory
run the following.

```sh
cargo fmt --all -- --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
ruff check .
ruff format --check .
npm ci --ignore-scripts --no-audit --no-fund
npm run check
python -m playwright install chromium --only-shell
python -IB -m unittest discover -s tests -v
python -IB -m unittest discover -s research -p test_board_edits.py -v
python -IB -m unittest discover -s research/acceptance -p test_library.py -v
```

Browser tests need Playwright and a current editor wheel because the
binary embeds the static files at compile time. Set `HUG_AXE_JS` to the
absolute path of the local axe-core script for automated checks. Repeat
with `GUIBUILDER_BROWSER=firefox` and `webkit` after installing their
browsers and dependencies. Verify keyboard, narrow display, forced
colors, and assistive technology manually. Exercise both a valid and a
rejected change, inspect the actual diff and verify behavior after removal.

Keep test projects disposable, never point a writer at a shared project.
Do not commit generated wheels, build directories, session links or
machine-specific paths. Update evidence, unresolved problems, and the
decision record with substantive changes. Report untested claims.

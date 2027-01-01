# Contributing to Hug 3

Follow [HOPE 11](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-11-Code-of-Conduct.md).
Use a current stable Rust toolchain with rustfmt and clippy and a CPython
3.12 development environment for initial testing. Use a clean virtual environment.
Read [the architecture](ARCHITECTURE.md) before changing a boundary.

```sh
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --locked --workspace
python tools/build_hug.py wheelhouse
```

Check the installed wheel from outside this checkout. Do not test against
an unrelated published package. Keep behavior visible in examples, follow
PEP 8 and rustfmt, add regression tests and explain the decision in plain
language. Include relevant [measurements](BENCHMARKS.md). Update
[status](IMPLEMENTATION_STATUS.md) with actual evidence and remaining gaps.

For a local installation on Linux or macOS, start from the repository root.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install ./packages/core ./packages/cli ./packages/http ./packages/mcp ./packages/storage ./packages/tui .
python -I -m unittest discover -s tests
python benchmarks/startup.py > startup.json
```

See [browser testing](browser_tests/README.md) for the optional Playwright
flow. The tests use temporary projects and listen on loopback.

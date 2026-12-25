# Dependency checks for Hug 3.0.0a1

Use the exact candidate lockfile and wheel. Recheck both after dependency
changes and again before a release. An advisory database can change even
when the build inputs stay the same.

## Rust lockfile

The updated lockfile **passed** on 2026-12-25 UTC after upgrading PyO3
to 0.29.3. With the same database and settings described below, the second
run checked 177 entries, found zero advisories and zero warnings, and
exited with status 0. The lockfile contains six workspace packages and
171 checksummed registry entries (163 distinct crate names). Its SHA-256 was
`12ceb9db998b17d2aaed1b26ee1996004a2937b8430ca678708a02bf3d197a82`.

The first check on the same day **failed**. The earlier lockfile SHA-256 was
`34dc538a133f36a8c23cfa6c29b973a4042ef10ac951846becca41cd6f79696f`.
Cargo reported six workspace packages and 175 registry entries with checksums
(167 distinct crate names). The 25 direct external dependencies include
platform-specific and development dependencies. A lockfile spans more
configurations than any individual wheel.

[Cargo audit](https://rustsec.org/) 0.23.0 compared all 181 entries locally
with the [RustSec snapshot](https://github.com/RustSec/advisory-db/tree/bc59f0e1a3b483937cc168f612e1fee83e0216ec)
dated 2026-12-24, containing 1,691 advisories. No target filters, severity
threshold or ignored advisories were used. It reported two findings for
PyO3 0.27.2 and no other warnings.

- [RUSTSEC-2026-0176](https://rustsec.org/advisories/RUSTSEC-2026-0176.html)
  concerns list and tuple iteration.
- [RUSTSEC-2026-0177](https://rustsec.org/advisories/RUSTSEC-2026-0177.html)
  concerns thread safety of callable closures.

Both advisories list PyO3 0.29.0 as the first patched release. Discard
release candidates built from the earlier lockfile. Rebuild and test
the native wheels with the updated lockfile. Updating a Python environment
leaves the compiled extension unchanged.

### Repeat the check

Run from the repository root. This uses a disposable Cargo home and a copy
of the lockfile. Network access is needed for the tool, registry index and
public advisory database. No project files need to be uploaded.

```sh
set -eu
work=$(mktemp -d)
cp Cargo.lock "$work/"
cd "$work"
export CARGO_HOME="$work"
export PATH="$work/bin:$PATH"
cargo install --version 0.23.0 --locked --no-default-features --debug cargo-audit
sha256sum Cargo.lock
cargo audit --db "$work/advisory-db" --file Cargo.lock --deny warnings --json > report.json
```

Inspect `report.json` even when the command fails. Record the database
revision and date, findings and process exit status. A failed download or
missing report leaves the check incomplete. Keep the audit tool's own
dependencies separate from the Hug candidate.

## Python distribution

On 2026-12-25 UTC the installed development wheel's
[distribution metadata](https://packaging.python.org/en/latest/specifications/core-metadata/)
matched `pyproject.toml`. Hug requires Python 3.11 or newer. The core wheel
declares **zero mandatory third-party Python packages**. It contains both
the native CLI and the PyO3 extension.

| Optional use | Direct requirement | Local versions observed, including transitive dependencies |
| --- | --- | --- |
| Check inline script requirements | `packaging>=24.2` | packaging 26.4 |
| Render templates | `Jinja2>=3.1.6` | Jinja2 3.1.6, MarkupSafe 3.0.4 |
| Exercise browser fixtures | `playwright>=1.49` | playwright 1.56.0, greenlet 3.5.6, pyee 13.0.1, typing_extensions 4.16.0 |

Two Linux x86-64 CPython 3.12.16 environments covered these extras in
different combinations. Both passed `pip check`. Versions above describe
those environments only. Chromium is installed separately for browser
fixtures. Pillow is a requirement of the image example. Source builds
declare `setuptools>=77` and `setuptools-rust>=1.12` and require Rust.

Repeat in each candidate environment with the wheel installed.

```sh
python -I -c 'from importlib.metadata import metadata; m = metadata("hug"); print(m["Version"], m["Requires-Python"], m.get_all("Requires-Dist"))'
python -I -m pip list --format=freeze
python -I -m pip check
```

Compare the installed metadata with the project requirements and verify
that every requested extra is actually installed. A successful `pip check`
alone cannot establish that. This inventory does not check Python or
browser advisories. Review the resolved versions and browser distribution
separately before release.

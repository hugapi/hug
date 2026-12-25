# Rust dependency notices

Hug's [license](../LICENSE) identifies the project. The existing
[acknowledgements](../ACKNOWLEDGEMENTS.md) credit contributors. The
[third-party notices](../THIRD_PARTY_NOTICES.txt) collect license and
attribution texts for dependencies of the Rust CLI and Python extension.
This inventory is evidence for release review. It cannot establish which
pieces of a dependency survived linking or decide legal obligations.

## Repeat from the checkout

Use the candidate manifests, lockfile and a trusted Cargo installation.
Prepare the Cargo cache with `cargo fetch --locked` on a connected build
machine. Keep the crates.io index and compressed `.crate` files under
the same Cargo home for the offline check. A build of the local target
alone may leave other platforms' archives missing.

```sh
python -IB tools/check_notices.py
python -IB -m unittest discover -s tests -p test_notices.py
```

To review changes before replacing the file, generate a separate copy.

```sh
mkdir -p target
python -IB tools/check_notices.py --write target/THIRD_PARTY_NOTICES.txt
git diff --no-index THIRD_PARTY_NOTICES.txt target/THIRD_PARTY_NOTICES.txt
```

After reviewing the differences, use `python -IB tools/check_notices.py --write`
to update the tracked copy. Repeat the check whenever the lockfile, target
list, enabled features, build configuration or dependency declarations
change. Consumers need only the static text in the wheel.

## Scope and reproducibility

The [checker](../tools/check_notices.py) runs
[Cargo tree](https://doc.rust-lang.org/cargo/commands/cargo-tree.html)
with `--offline --locked --edges normal,no-proc-macro` separately for
`hug-cli` and `hug-python` on each target. This avoids combining their
feature selections. The review includes normal registry dependencies.
Workspace crates, build-only dependencies, procedural macros and test-only
dependencies are outside this selection. All counts below are distinct
crate name and version pairs from the selected graphs.

| Target | CLI | Python extension | Combined |
| --- | ---: | ---: | ---: |
| `aarch64-apple-darwin` | 125 | 62 | 131 |
| `x86_64-apple-darwin` | 126 | 63 | 132 |
| `x86_64-pc-windows-msvc` | 126 | 62 | 132 |
| `x86_64-unknown-linux-gnu` | 127 | 64 | 133 |
| Union | 131 | 67 | 136 |

On 2026-12-25 the Linux host resolved all eight graphs using Cargo 1.100.0.
The 174 registry entries in the lockfile yielded 136 selected versions
and 242 file references to 105 distinct texts. The resulting UTF-8 file
is 360,435 bytes with LF endings.

| Input or output | SHA-256 |
| --- | --- |
| Cargo.lock | `ee7d8c030547a73e9d096759763d9c4af166dd986584d3fabe1824ac2b54f17d` |
| THIRD_PARTY_NOTICES.txt | `faf52fc1b10a071b1079558bc4a289eea5d38cfb4bb0402308af396e1bb6c55c` |

The checker verifies each compressed archive against the exact lockfile
checksum before reading it in memory. It matches the package identity,
includes [manifest license declarations](https://doc.rust-lang.org/cargo/reference/manifest.html#the-license-and-license-file-fields),
reads any explicit license file, and searches for notice, copyright,
license, author and related filenames at all depths. Identical source
texts share a reference. The output normalizes line endings and strips
trailing spaces and tabs. The check tolerates CRLF checkouts. A missing
archive, unknown source, ambiguous identity or missing notice stops the
check. The current cache convention expects crates.io registry archives.

The five Ruff 0.0.25 crates `ruff_python_ast`, `ruff_python_parser`,
`ruff_python_trivia`, `ruff_source_file` and `ruff_text_size` declare MIT
and omit a license file. Their `.cargo_vcs_info.json` records identify
the same [upstream license at the recorded revision](https://github.com/astral-sh/ruff/blob/9c57bfb5156c57d704518ceee4fbbc39545a5ace/LICENSE).
The [reviewed copy](notices/ruff-LICENSE) preserves the upstream
attributions, including Charles Marsh, Astral Software Inc. and OpenAI.
The raw file matched the GitHub contents response, Git blob
`427ef947ba1c43f50828d4421f6a84c565c8402a` and SHA-256
`f8cefa12192e013795946d1156753043cf70aeaf21995c2e0679e6abb7bed54e`.
The fallback checks the package, version, repository, declaration, commit,
crate path and digest. Revisit it on every Ruff upgrade.

## Source availability review

`version-ranges 0.1.3` declares MPL-2.0. It occurs in the CLI graphs
through `pep440_rs` and `pep508_rs`. The generated notice names the
[exact source archive](https://static.crates.io/crates/version-ranges/version-ranges-0.1.3.crate).
On 2026-12-25 that public URL returned 24,691 bytes matching the local
archive and the locked SHA-256
`31e9bd4e9c9ff6a2a9b5969462ba26216af3e010df0377dad8320ab515262ef8`.
The archive includes the manifest, license and Rust source.

Before distributing a candidate, review [MPL 2.0, especially sections 3.1
and 3.2](https://www.mozilla.org/en-US/MPL/2.0/#distribution-of-executable-form)
with the release owner. Keep the exact source archive with the release
evidence, confirm whether the build used patches, and make a durable
source location visible to recipients. If the release used modified
source, retain the actual source and changes and review the source link
again. Test retrieval and checksum from a clean environment. A working
third-party URL today is no guarantee of continued access.

## Before publishing

1. Compare the target and feature lists with actual builds. Review source
   headers and generated code separately. The filename scan cannot identify
   every embedded attribution. Check nested notices such as Unicode data,
   WHATWG material, and the spin code in `tracing-core`.
2. Review compound license expressions directly. Examples include
   `encoding_rs`, `matchit` and `ruff_unicode_names2`. The checker
   preserves the declared alternatives without making a license election.
3. Check separately for Rust standard library and compiler runtime
   content, other native libraries, any injected by wheel repair, bundled
   documentation assets and the optional Studio distribution. Add review
   coverage for additional target triples before shipping them.
4. Run the offline checker before the source build. Verify the source
   archive contains the reviewed notice file and regeneration inputs.
   Compare the final wheel's `.dist-info/licenses` files and metadata
   against the checkout after any repair or repacking. Confirm the
   installed distribution exposes both the Hug license and dependency
   notices without Cargo, network access or optional Python packages.

# Offline Hug and Studio owner kit

The private Linux x86-64 walkthrough uses protocol 25 and CPython
3.12.16. The two distributions carry their own licenses and third-party
notices. This kit contains no Qt wheels. Qt redistribution and notices
have no recorded approval in this trial. The optional native exercise
uses separately supplied wheels.

| Distribution | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 built through the source archive at `c36c5871` | `04df2dd4abf6f52b911f4b22c7c1095388c0092145f3e4e4e122e03d069b1f33` |
| hug-studio 0.1.0a1 | `2b05a0643bdbf0b0c7464fe8216cfac26b64a530529036e1789696fe99115658` |

Local output paths are relative to the core checkout. The ZIP and
environments are untracked. Use `target/paired25/hug-owner-linux-x86_64.zip`
for a fresh extraction. Its SHA-256 is
`04d062bd9e2ba131fe722e67d9c83ccc7825d4cb7169b73fcbfe7d048d54d0b6`. The extracted test copy is under
`target/paired25/extracted/`. No package was uploaded.

## Inside the archive

<!-- owner-guide -->
# Try Hug and hug studio

This is a private Linux x86-64 development build for CPython 3.12.
Use a trusted copy and fictional data. Start in a fresh extraction.
You need Python with venv and pip, a local browser and a POSIX shell.
The two wheels already contain the compiled programs. Verify the archive
digest separately before trusting its contents.

```sh
sha256sum -c SHA256SUMS
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse 'hug[studio]==3.0.0a2'
python -m pip check
hug --protocol
cd shipping
hug ui --web calculate_shipping
```

Expect protocol 25. Enter 10 and submit. Check International and submit
again. Look for 12.5 and 45.0. Stop the server with Ctrl+C. Now open
the visual editor. If automatic opening fails, use the printed local
address. Keep editor links private because they permit project changes.

```sh
hug design --web calculate_shipping
```

Change the Weight label to “Weight (kg)”. Review the proposed change,
save and stop the editor. Run `hug ui --web calculate_shipping` again.
Check that the new label appears and that Python is unchanged. Stop the
server and confirm `hug run calculate_shipping 10 --international`
still prints 45.0.

From shipping, open the composed board.

```sh
cd ../board
hug design --web board.py:home
```

Before running the page, predict which fields clear after a successful
post and which columns a visitor sees. Stop the editor. Run
`hug dev board.py` and open the printed URL. The board stores plaintext
email in the local `board.sqlite3` database. Use a fictional address.
The leading underscore keeps `_email` out of public records. It does
not encrypt the stored address.

Stop the server. From board try the two-account library.

```sh
cd ../library
hug ui --web --no-open books.py
```

This example accepts fictional identities from anyone. Keep it on
loopback. Set `BASE` in another terminal to the printed URL without the
trailing slash. Use curl to send the demo header. An ordinary browser
without the header gets 403.

```sh
curl -i -H 'Authorization: Demo Ada' "$BASE/"
curl -i -H 'Authorization: Demo Ada' "$BASE/books/8"
curl -i -H 'Authorization: Demo Lin' "$BASE/books/8"
```

Look for two book links on Ada's home page and Modern Gardens in the
title history for Book 8. Lin receives 403 on the same book. Check
`books.py` for the reader and writer that both use the typed book ID.
Stop the server with Ctrl+C. The catalog resets on every launch.

From library use `cd ../blank` and `hug design --web .`
to start your own project. The manual is available offline with
`hug docs --manual`. For the framework alone, install `hug==3.0.0a2`
from the same wheelhouse in another environment.

## Optional native windows

This step needs separately supplied, trusted PySide6 Essentials and
Shiboken6 wheels. The Linux trial used version 6.12.1 of each for
x86-64 with glibc 2.34 or newer. Put only these two wheels in a new
`qt-wheels` directory in the extraction root. You also need compatible
system graphics libraries and a working desktop. Run these commands
from the extraction root with the environment active.

```sh
python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse --find-links=qt-wheels 'hug[studio,native]==3.0.0a2' 'hug-studio[native]==0.1.0a1'
python -m pip check
cd shipping
hug design --native calculate_shipping
hug ui --native calculate_shipping
```

Close the editor before testing the application window. Compare the
weight label and the two shipping results with the browser exercise.
Close the window. From shipping, open the library.

```sh
cd ../library
hug ui --native --sign-in books.py
```

Enter `Demo Ada` in the masked dialog. Open Book 8 and save
`Greenhouses`. The table should show that title above Modern Gardens.
Choose Library, then Book 7. Its title should still be Local History.
Close the window, repeat the command and enter `Demo Lin`. Check that
only Book 7 is available. Save `Atlas` and check the editor column for
Lin. Never enter a real credential in this demo.
<!-- owner-guide -->

## Recreate and check

Use the two trusted wheel bytes identified above. Place them alone in
`target/paired25/wheelhouse/`. The original core came from
`target/trial-c36c5871/dist/`. The Studio artifact came from
`designer/artifacts/desktop25.r6q8Ue24/` in the separate Studio checkout.
Compare both hashes with this record before building. Use the matching
core examples with LF line endings and the current version of this guide.
The following script creates a new archive without overwriting an old one.

```sh
python3.12 -IB - <<'PY'
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo

root = Path("target/paired25")
guide = Path("research/studio-pair.md").read_bytes().split(b"<!-- owner-guide -->")[1]
files = {"README.md": guide.strip() + b"\n", "blank/": b""}
for name in ("shipping/file.py", "board/board.py", "library/books.py"):
    files[name] = (Path("examples") / name).read_bytes()
for kind in ("hug-", "hug_studio-"):
    wheel, = (root / "wheelhouse").glob(kind + "*.whl")
    files["wheelhouse/" + wheel.name] = wheel.read_bytes()
files["SHA256SUMS"] = "".join(
    f"{sha256(data).hexdigest()}  {name}\n"
    for name, data in files.items() if not name.endswith("/")
).encode()
with ZipFile(root / "hug-owner-linux-x86_64.zip", "x") as out:
    for name, data in files.items():
        item = ZipInfo(name)
        item.create_system = 3
        item.external_attr = (0o40700 << 16) | 0x10 if item.is_dir() else 0o100600 << 16
        out.writestr(item, data)
PY
sha256sum target/paired25/hug-owner-linux-x86_64.zip
python3.12 -m zipfile -e target/paired25/hug-owner-linux-x86_64.zip target/paired25/extracted
```

Use a driver Python with pip supporting `--python`. The
[pair verifier](../tools/verify_pair.py) checks the digests reported by
pip, opens the real Studio preview over loopback and checks that the
disposable source was neither imported nor edited. Supply `QT_WHEELS`
as the absolute path of the external dependency folder for the second run.

```sh
wheels=target/paired25/extracted/wheelhouse
python3.12 -IB tools/verify_pair.py "$wheels"/hug-*.whl "$wheels"/hug_studio-*.whl
python3.12 -IB tools/verify_pair.py "$wheels"/hug-*.whl "$wheels"/hug_studio-*.whl --qt "$QT_WHEELS"/pyside6_essentials-*.whl "$QT_WHEELS"/shiboken6-*.whl
```

## Verification of the extracted kit

The ZIP was 10,456,715 bytes. Repeating the recipe with the same
inputs produced a byte-identical archive. The core and partner wheel
license directories both contained licenses and third-party notices. The extracted kit passed
all six file checksums and pip's dependency check. The shipping CLI
returned 12.5 and 45.0. Strict source checks passed on the board and library and
the embedded manual exported 76 files.

After the first installation above, stop the server and run the
following from the core checkout. Set `STUDIO_TESTS` to the absolute
path to `designer/tests` in the matching Studio checkout. Use a new
directory for `core` on a repeat run.

```sh
kit="$PWD/target/paired25"
python3.12 -m venv "$kit/core"
"$kit/core/bin/python" -m pip install --no-index --only-binary=:all: --find-links="$kit/extracted/wheelhouse" 'hug==3.0.0a2'
GUIBUILDER_HUG_ONLY_PYTHON="$kit/core/bin/python" "$kit/extracted/.venv/bin/python" -IB -m unittest discover -s "$STUDIO_TESTS" -p test_runtime.py -v
```

All 12 [partner runtime tests](https://github.com/hugapi/hug/blob/60406956/designer/tests/test_runtime.py)
passed with the same core bytes in both environments. Checks included
inert preview through review, save and reopen, conflict rejection and
operation without the editor installed. Raw local results are
`target/paired25/runtime.log`, `target/paired25/web.json` and
`target/paired25/native.json`.

The pair verifier passed with just the two included wheels. Supplying
the external [Qt wheels](native-install.md) also produced a visible
offscreen Studio window with disabled weight and international fields.
The optional installation command passed on a second extraction. No
physical desktop, screen reader or owner usability result is implied.
The library command in the extracted web guide returned 200 for Ada on
the root and Book 8, and 403 for Lin on Book 8. The installed Qt
walkthrough (`7d29a570:tests/test_desktop_library.py`) saved titles as both
fictional users in separate launches using identical application source.
Other operating systems, minimum glibc, installation on an unprepared
host and public distribution remain unverified.

## Earlier protocol 24 kit

Keep the previous walkthrough separate at
`target/paired24/hug-owner-linux-x86_64.zip` (SHA-256
`31b393556ba7d3196e754ccadfa30f8abd76a78af969d1977e6f219f73a82cf3`).
It used core `06c5737c` and Studio `fb39a49d` and lacked the library
exercise. See the [migration checks](protocol25.md) for the exact wheel
hashes and stale editor diagnostics. Reinstall both packages together in
a new environment.

## Earlier protocol 23 baseline

The earlier pair passed 11 Studio runtime checks on Linux. Its core
SHA-256 was `59aa84b6978eb5810191cdbce23e96854e75f23a638fdea37955fd8902d30dfe`
and Studio was `80399cda73d928dcf1f20d79cad1e0e641c396851d9406c045cf70839096e3f9`.
That Studio wheel still satisfies the version requirement of this newer
core. The incompatible launch correctly refused to start. Matching
package versions alone cannot establish compatibility or build identity.

## Names that stay stable

- `hug design` opens the separately installed `hug_studio` module.
- `Designer:` and `Designer.field:` remain the opt-in Python documentation
  keys. Existing recovery files keep their names.
- The sibling directory remains `designer/`. The core editor handoff tests
  use an isolated stub and do not require the optional distribution.

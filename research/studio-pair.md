# Open the same shipping function with and without hug studio

On 25 December 2026, a Linux x86-64 CPython 3.12 environment resolved
the following two trusted development wheels from one offline directory.
The CLI advertised protocol 23. These are local trials, not public releases.

| Distribution | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `59aa84b6978eb5810191cdbce23e96854e75f23a638fdea37955fd8902d30dfe` |
| hug-studio 0.1.0a1 | `80399cda73d928dcf1f20d79cad1e0e641c396851d9406c045cf70839096e3f9` |

Use the matching development checkout with the separate studio source
tree. Run the command from a new directory containing a wheelhouse and
set `STUDIO_TESTS` to the absolute path to that checkout's `designer/tests`.

```sh
python3 -m venv paired
paired/bin/python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse 'hug[studio]==3.0.0a2'
paired/bin/python -m pip check
paired/bin/hug --protocol
python3 -m venv core
core/bin/python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse 'hug==3.0.0a2'
GUIBUILDER_HUG_ONLY_PYTHON="$PWD/core/bin/python" paired/bin/python -IB -m unittest discover -s "$STUDIO_TESTS" -p test_runtime.py -v
```

The independent run used the two wheels above for the editor and a
separately compiled protocol 23 core wheel for the worker. All 11 runtime
checks passed. They include launching from a disposable project, leaving
a writer inert through review and reopen, rejecting conflicting source
edits and comparing a saved form's actual behavior with its other interfaces.
The extracted offline kit passed both wheel checksums, pip check, CLI
quotes of 12.5 and 45.0 and a source-only check of the board.

The first wheel built here from the same core revision had a different
digest. Record each pair separately. A successful protocol handshake
does not establish build identity. Repeat with the selected release
artifacts and review the licensing and dependency inventory separately.

## Names that stay stable

- `hug design` opens the separately installed `hug_studio` module.
- `Designer:` and `Designer.field:` remain the opt-in Python documentation
  keys. Existing recovery files keep their names.
- The sibling directory remains `designer/`. The core editor handoff tests
  use an isolated stub and do not require the optional distribution.

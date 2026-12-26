# Replace hug and hug studio together

These private builds share package versions across incompatible protocols.
Stop the application and editor, preserve your project and keep both
trusted wheels for each installation. Check `HUG_PYTHON`. To replace an
installed pair, explicitly supply both files in the intended environment.

```sh
python -I -m pip install --no-index --only-binary=:all: --force-reinstall \
    "$HUG_WHEEL" "$EDITOR_WHEEL"
python -I -m pip check
hug --protocol
hug-studio --protocol
```

For the current pair both commands should print
`3.0.0-alpha.2+protocol.28`. For rollback, reinstall both earlier wheels
and check for protocol 27. A mixed pair can pass `pip check` while the
launcher refuses to open the editor.

## Protocols 26 and 27

Use separate wheel directories. The new pair uses `hug web` for browser apps
and accepts a reviewed non-root starting page with `hug web --page /review app.py`.
Both pairs default to native apps and native studio.

```sh
python -IB designer/tools/paired_upgrade.py "$PAIR26" "$PAIR27" --protocols 26-27
```

The rehearsal checks mixed workers before import, including the new page
command, and mixed editor versions before opening either host. It also
reopens saved work after upgrade, reinstall, rollback and recovery.

## Protocols 25 and 26

Run the [installed rehearsal](paired_upgrade.py) from a trusted checkout
with the [check dependencies](README.md). Set `PAIR25` and `PAIR26` to
separate directories containing the respective hug and hug-studio wheels.
Use the available interpreters, or omit `--python` to test just the
driver's interpreter.

```sh
python -IB designer/tools/paired_upgrade.py "$PAIR25" "$PAIR26" --protocols 25-26 \
    --python python3.11 --python python3.12 --python python3.13 \
    --python python3.14 --python python3.15
```

The driver creates temporary projects and offline virtual environments
without PySide6. It verifies wheel RECORD entries, compares installed
executables with their wheel bytes and checks the worker protocol. No
desktop or browser window is needed. The web checks use local listeners.

| Stage | Verified behavior |
| --- | --- |
| Start at 25 | Save the shipping form and board heading. Refuse repeated saves using the old revisions. |
| Replace both wheels with 26 | Reopen the same Python and TOML, edit both again and add a table filter in a separate project. |
| Force the same pair onto the 26 installation | The latest bytes and editable filter survive reinstallation. |
| Roll back to 25, then restore 26 | The latest form, board and filter reopen at both stages without rewriting the project. |
| Remove hug-studio | The editor command disappears. Hug still inspects the saved button and returns `45.0` for international shipping. |

Protocol 26 defaults to desktop for both `hug design` and `hug ui`. With
Qt absent, the default and explicit `--native` commands stopped with
install guidance and a `--web` alternative. Protocol 25 checked explicit
`--native` only. At each matched stage `hug design --web --no-open`
reopened the saved form and `hug ui --web --no-open` accepted a real
submission for weight 10 with international shipping. The result was
`45.0`. The editor's existing `--no-open` path also worked.

The exercise checks both directions of each mismatch. The CLI probes
use explicit native and web modes and the new default on protocol 26.
Each refusal must explain reinstallation, emit no session URL and leave
the probe's import and call markers absent.

| Incompatible launch | Refusals per interpreter |
| --- | ---: |
| Cross `HUG_PYTHON` for `hug run` | 2 |
| Cross `HUG_PYTHON` for `hug design` and `hug ui` | 10 |
| Pass no protocol tag to the web binary or the opposite tag to its native pipe | 4 |
| Replace only one package, then run `hug design` | 5 |

### Recorded installation

On 25 December 2026 the rehearsal passed on Linux x86-64 with CPython
3.11.15, 3.12.16, 3.13.18, 3.14.10 and 3.15.2. All 105 incompatible
launches were refused. The driver used CPython 3.12.16 and pip 26.1.2.
Reversed directories, `--rename` and `--compare` were separately rejected
for this protocol pair.

| Protocol | hug 3.0.0a2 SHA-256 | hug-studio 0.1.0a1 SHA-256 |
| --- | --- | --- |
| 25 | `04df2dd4abf6f52b911f4b22c7c1095388c0092145f3e4e4e122e03d069b1f33` | `26c5dd03708652f62fadcef509cb9ba6e7b5d9aa8bd65f201cb99888c3929e37` |
| 26 | `d6255f74b53e1d2331bfe5ff63a629a94848001b584e0264b9784ba0e0d4e91b` | `c3ba08150a364679aead5dbf449d2c0462abc9ef927cec535292817430ab839c` |

A second Linux run on the same five Python versions used the archive
wheel from [the staged source workflow](source.md#hosted-installation-path).
Each passed the mismatch checks, same-version reinstall, rollback,
restoration and removal. This pair includes the saved-page insertion
refresh at `fe151837`. It precedes the browser draft refresh change.

| Protocol | hug 3.0.0a2 SHA-256 | hug-studio 0.1.0a1 SHA-256 |
| --- | --- | --- |
| 25 | `04df2dd4abf6f52b911f4b22c7c1095388c0092145f3e4e4e122e03d069b1f33` | `2b05a0643bdbf0b0c7464fe8216cfac26b64a530529036e1789696fe99115658` |
| 26 | `5236e85740cdcb0b8da481fe0c7b6412b3c29f1eb738e4d67d4fe0b536b9c727` | `add8dc6fed353994166de155c8abd41d02580ccb9a912f65235e243377bd5341` |

These are same-version development replacements using common project
features. Published-version migrations, other platforms, installed Qt
behavior and migration of external application data or optional history
are outside this rehearsal. See the [desktop tests](../docs/native.md)
for the separate Qt workflows.

## Historical hug designer pairs

The older protocols below used the hug-designer package and command.
For those builds use the corresponding editor wheel and `hug --protocol`
where supported.

For the two checked launchers in this exercise, expect
`3.0.0-alpha.2+protocol.19` or `3.0.0-alpha.2+protocol.20`. Both check
that the launcher, Python worker and editor agree. A successful
`pip check` alone cannot tell these builds apart. Start the editor
with `hug design` so the launcher can check the worker and supply the
editor with the protocol tag.

To fall back, reinstall both earlier wheels. Keep newer project features
with their matching pair. For example, protocol 14 opens a filtered table
read-only. Protocol 16 restores editing. Replacing wheels does not convert
Python, TOML or data files.

## Repeat the installed checks

Use the [build environment](README.md), a trusted checkout, cached Rust
dependencies and a private output directory. From the repository root,
build each pair in a separate directory. The checks use the current
checkout's helpers and fixtures.

- To test two launchers with compatibility checks, use `--protocols 19-20`
  and build only `f1876b1c` and `62149a29`.
- The default remains `14-16`. Use `51b57cf6` and `6121c27b`. Include
  `974fe203` and `--compare` to reproduce the protocol 16 behavior before
  the launch check. That option applies only to this earlier rehearsal.
- The commands below run both cases. Omit unused builds and checks as
  needed.

```sh
(
    set -eu
    work=$(mktemp -d)
    echo "Private output in $work"
    export CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=2
    for rev in f1876b1c 62149a29 51b57cf6 974fe203 6121c27b
    do
        src="$work/$rev/source"
        mkdir -p "$src" "$work/$rev/wheels"
        git archive "$rev" | tar -xf - -C "$src"
        export CARGO_TARGET_DIR="$work/$rev/target"
        python -Im pip wheel --no-index --no-deps --no-cache-dir \
            --no-build-isolation --wheel-dir "$work/$rev/wheels" "$src" "$src/designer"
    done
    python -IB designer/tools/paired_upgrade.py --protocols 19-20 \
        "$work/f1876b1c/wheels" "$work/62149a29/wheels" \
        --python python3.11 --python python3.12 --python python3.13 \
        --python python3.14 --python python3.15
    python -IB designer/tools/paired_upgrade.py \
        "$work/51b57cf6/wheels" "$work/6121c27b/wheels" \
        --compare "$work/974fe203/wheels" \
        --python python3.11 --python python3.12 --python python3.13 \
        --python python3.14 --python python3.15
)
```

Choose available interpreters with `--python`, or omit it to use the
driver's interpreter. The [check](paired_upgrade.py) verifies RECORD
checksums before installation, compares both installed commands against
their wheels and uses only disposable environments and project copies.
It reads static projections over loopback. For execution it explicitly
tests the shipping fixture and a separate mismatch probe with markers
for importing and calling the module.

## Linux x86-64 results on 25 December 2026

The driver used CPython 3.12.16 with pip 26.1.2. Each rehearsal
ran on CPython 3.11.15, 3.12.16, 3.13.18, 3.14.10 and 3.15.2. All pairs
used hug `3.0.0a2` and hug designer `0.1.0a1`. Each SHA-256 identifies
one local development wheel. A rebuild can differ.

### Two launchers with compatibility checks

| Protocol and hug revision | hug SHA-256 | hug designer SHA-256 |
| --- | --- | --- |
| 19 · `0898ef1b` | `ef14ea6f1b58ffbf4db4944a9ac1740be115bc41fa503e2454482e770c974b64` | `860d9eafe06128b9e72580b8731b9c77407607ad8a0bd5430e6f8f8c8d620ed8` |
| 20 · `5efa9dfe` | `ba1efd76966a074c1a62084220049939435d2425fd771924e1471242bd364179` | `89c61eb0e78b9357dd7ba50142337d3977c4bfa54d647c67756094540502ceaa` |

On each interpreter the check saved a shipping form and board with
protocol 19, reopened and edited them with 20, fell back to 19 and
restored 20. The expected Python and TOML bytes survived the replacements.
Stale saves failed. A category filter added at 20 remained editable at
19 and after restoring 20. Uninstalling the editor left hug able to
inspect the saved button and calculate the international rate of `45.0`.

All **30 incompatible editor launches** failed with reinstall guidance
and no session URL. The independent import and handler markers remained
absent. On each interpreter the check tried both directions for each
of these cases.

| Change | Expected refusal |
| --- | --- |
| Set `HUG_PYTHON` to the other intact environment | `hug design` exited 2 and reported both protocol numbers and the interpreter setting. |
| Keep the CLI and worker together but install the other editor | Both partial installations passed `pip check`. The editor exited 1 on the incompatible tag. |
| Pass the project and CLI directly to the editor without a tag, as an old launcher would | Each editor exited 1 on the missing tag. |

Ten separate `hug run` attempts with crossed workers also failed before
import. The driver rejected reversed wheel directories and refused
`--compare` for this pair. These checks exercise common saved features.
They do not establish compatibility for every feature introduced at 20.

### Earlier launcher comparison

Both comparisons started at protocol 14, upgraded both packages to 16,
fell back to 14, restored 16 and removed the editor. The protocol 14 CLI
lacks `--protocol`. The guarded protocol 16 CLI prints
`3.0.0-alpha.2+protocol.16`.

| Stage | hug SHA-256 | hug designer SHA-256 |
| --- | --- | --- |
| Earlier `51b57cf6` | `0c32d7d4982c48dc5191ff81763791e644a53921659c2183a4f7c8a428f00d7c` | `6882e24ab8c4721ffa008b076bc9ea3a1dcc53411b25053944b9359e3db5f419` |
| Before launch check `974fe203` | `5c491f3af57414ffbc924875eccab70a636b12f6b2869b4672b4e0fcf07979c5` | `f09fb5460a18f045b79bef2ff007c548b0fc6a9297562321c3b953932ce99754` |
| Guarded `6121c27b` | `d828daefcdd76eeecc449010d6df757f40aed70bb32a2ac319c9e0bfd5fddd24` | `b668976b35246103a7b51dafd174bc7ef392d099d02f407690425ba3f7397f0e` |

- **Before the launch check**, all four incompatible combinations opened
  an editor on each interpreter. This covered pointing `HUG_PYTHON` at
  the opposite installation in either direction and swapping just one
  package in either direction. Both partial installations passed `pip check`.
- **With the launch check**, all 20 incompatible launches failed before
  printing a session link and explained how to reinstall. The newer CLI
  detected the older adapter or the missing editor handshake. The newer
  editor detected the missing protocol tag. In both comparisons the
  separate `hug run` check rejected crossed workers before project import.
- **With matched pairs**, the title changed to **hug designer** and the
  project API stayed at version 1. Form and board edits reopened byte
  for byte, repeated saves with stale revisions failed, and fallback
  preserved the new table filter while refusing edits to that page.
  Recovery restored editing. After removal, hug still read the saved
  button and returned `45.0` for the international shipping example.

Two extra checks on CPython 3.12.16 found that `pip install --upgrade`
alone kept both earlier commands byte for byte and that changing a
launcher file without updating RECORD stopped the check before installation.
These are development replacements on one Linux host. Release-version
migrations, other platforms, optional history and application data
migrations require separate evidence.

## Protocols 22 and 23

The same exercise with `--protocols 22-23` passed on Linux x86-64 with
CPython 3.11.15, 3.12.16, 3.14.10 and 3.15.2. Each interpreter rejected
six incompatible or untagged launches and passed replacement, fallback,
recovery and removal. These development wheels have identical package
versions. Keep both files from each pair together.

| Protocol | hug SHA-256 | hug designer SHA-256 |
| --- | --- | --- |
| 22 | `80b1c43ae7d13c1c8c23aa5d74cb34c2a73bbe4796ec34a7201e1d227bcd6fb1` | `e829bddfbd3a43bdbc33eec5215dd92be2571b3ed9d7a99eb592d015bc8d31d1` |
| 23 | `7d4c588718022bc100152fbc260e23b1d0d551ace907e82c02f74198ddb78a49` | `06361cf81b496ed6b43ea9b8bb1d96f80b17bdb44c331f1d7b8ec83a86355dd2` |

## Replacing hug-designer with hug-studio

Run this check with trusted protocol 23 wheel directories containing
only the corresponding hug and editor wheels. Use a disposable build
environment with the [check dependencies](README.md).

```sh
python -IB designer/tools/paired_upgrade.py "$OLD" "$NEW" --rename --python python3.12
```

The check edits a function and a page, removes the old distribution,
installs the replacement using `hug[studio]` offline, compares both
installed commands to their wheel bytes and verifies the worker protocol.
It reopens the same project, makes further edits, removes hug-studio and
runs the shipping fixture with hug alone. Finally it restores the earlier
pair and checks the latest edits again. See the [migration instructions](README.md#moving-from-the-earlier-editor-name).

On Linux x86-64 this passed with CPython 3.11.15, 3.12.16, 3.14.10 and
3.15.2. This covers a development rename within the same protocol.
It gives no evidence of migration between released versions.

| Pair | hug SHA-256 | Editor SHA-256 |
| --- | --- | --- |
| Earlier | `651fe43de5c456830c2f7528424257b08854ef5062d68b6939e6a48f696f4193` | `7b16ce9e464860134abf641df95c874db1de6fec662b754b9d38a0721b64a6d3` |
| Replacement | `59aa84b6978eb5810191cdbce23e96854e75f23a638fdea37955fd8902d30dfe` | `68799e0d1a40a701c9d97b478914c1eed4eefc79e9a64286c031b1ab61215e4d` |

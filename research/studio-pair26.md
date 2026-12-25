# Protocol 26 owner kit

This private Linux x86-64 kit supersedes the [browser-default kit](studio-pair.md)
for trial runs. It contains development wheels and three examples.
No distribution was published. The matching CPython 3.12 installation
uses separately provided Qt Essentials and shiboken6 6.12.1.

| Artifact | SHA-256 |
| --- | --- |
| Core built through the source archive at `a9ac8a21` | `d6255f74b53e1d2331bfe5ff63a629a94848001b584e0264b9784ba0e0d4e91b` |
| hug studio 0.1.0a1 | `c3ba08150a364679aead5dbf449d2c0462abc9ef927cec535292817430ab839c` |
| `target/paired26/hug-owner-linux-x86_64.zip` | `abd029863219a2af70569b99b70499163d991318a48ac3e909f6fe7f534573d0` |

Use the [assembly recipe](studio-pair.md#recreate-and-check) with
`paired26` and this guide, `research/studio-pair26.md`. Use the wheels
above with the examples at `a9ac8a21`. The [pair verifier](../tools/verify_pair.py)
confirmed the default native and explicit browser previews on this pair.
The disposable source stayed unchanged and its import marker stayed absent.
After fresh extraction, the checksums, both install steps, `pip check`,
both quotes and `hug check --strict board.py` passed. The installed
desktop suite ran 118 cases with 113 passing and five skips. Qt ran
offscreen. No physical display or owner feedback is implied.

### Frozen core checks

The same core wheel on CPython 3.12.16 passed 844 installed tests
with 137 skips in the non-Qt environment. Proxy interruption before
and after commit preserved acknowledged posts and refused stale forms.
Each browser suite discovered 105 tests. Chromium skipped four,
Firefox seven and WebKit six. WebKit also reproduced the expected
[script-free caret issue](webkit-fragments.md). The three separate
full Chromium 200% zoom checks passed.

The archive predates two follow-up changes. For apps with a page
hidden by `__all__`, use `hug ui --native app.py` in this kit. Use the
arrow keys followed by Return when choosing a dropdown option. The
later [page selection fix](https://github.com/hugapi/hug/commit/2d523f1d)
and [accessible choice fix](https://github.com/hugapi/hug/commit/91c95c69)
need a new paired build before those workarounds can be retired here.

## Inside the archive

<!-- owner-guide -->
# Try Hug and hug studio offline

Use a trusted copy of this Linux x86-64 kit with CPython 3.12, pip and
venv. Verify the archive digest separately. Extract to a new disposable
directory and open a terminal there. Use only fictional data. The editor
can write files and the apps run Python.

## Install the two local wheels

Check the files and create a clean environment. If you already have a
disposable environment with compatible PySide6 Essentials, activate it
and skip the last two lines.

```sh
sha256sum -c SHA256SUMS
python3.12 -m venv .venv
. .venv/bin/activate
```

Install Hug and Studio together.

```sh
python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse 'hug[studio]==3.0.0a2'
python -m pip check
hug --protocol
```

Expect `3.0.0-alpha.2+protocol.26`. You can use the browser commands
below immediately. The default desktop windows need a graphical session
and Qt.

The kit contains no Qt wheels. To add desktop support offline, put
trusted Linux wheels for PySide6 Essentials and matching Shiboken6 in
`qt-wheels/` beside `wheelhouse/`. Run the following in the activated
environment. If Qt is already installed there, omit
`--find-links=qt-wheels`.

```sh
python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse --find-links=qt-wheels 'hug[native,studio]==3.0.0a2'
python -m pip check
```

## Quote a shipment and edit its label

```sh
cd shipping
hug run calculate_shipping 10
```

Expect `12.5`. Pick one column below. Run one command at a time.
Close each desktop window or stop each web server with Ctrl+C before
continuing. If a browser stays closed, open the printed local address.
Keep editor links private because they allow project changes.

| Try | Desktop | Browser |
| --- | --- | --- |
| Open the calculator | `hug ui calculate_shipping` | `hug ui --web calculate_shipping` |
| Open hug studio | `hug design calculate_shipping` | `hug design --web calculate_shipping` |

Enter 10 and submit. Select International and submit again. Look for
12.5 and 45.0. Close the calculator. In Studio, change the Weight label
to **Weight (kg)**. Review the proposed change to `file.hug.toml` and
save. Close Studio and reopen the calculator to check the label. Close
it and confirm `hug run calculate_shipping 10 --international` prints
45.0. The shipping function in `file.py` should be unchanged.

## Post a message

From `shipping`, run `cd ../board`. Inspect the page in Studio, then
close the editor and open the app.

| Try | Desktop | Browser |
| --- | --- | --- |
| Inspect the board | `hug design board.py:home` | `hug design --web board.py:home` |
| Run the board | `hug ui board.py` | `hug ui --web board.py` |

Use `reader@example.org` and a short message. Submit once. Look for
the new row, the retained email and the empty, focused message field.
The table shows the time and text. The local `board.sqlite3` database
also stores the email in plaintext. Close and reopen the board to check
that the message remains.

Close the app before discarding this copy. For a clean start, extract
the original kit again. Run `hug docs --manual` for the offline guide.
<!-- owner-guide -->

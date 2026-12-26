# Try Hug and hug studio offline

Use a trusted copy of this Linux x86-64 kit with CPython 3.12, pip and
venv. Verify the archive digest separately. Extract to a new disposable
directory and open a terminal there. Use only fictional data. The editor
can write files and the apps run Python.

## Install the two local wheels

Check the files. Stop if any check fails. Always use a new environment
inside a fresh extraction. Pip can silently keep an older trial build
with the same version. Clear any interpreter override in this terminal
so Hug uses this environment.

```sh
sha256sum -c SHA256SUMS
unset HUG_PYTHON
python3.12 -m venv .venv
. .venv/bin/activate
```

Install Hug and Studio together.

```sh
python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse 'hug[studio]==3.0.0a2'
python -m pip check
hug --protocol
```

Expect `3.0.0-alpha.2+protocol.27`. You can use the browser commands
below immediately. The default desktop windows need a graphical session
and Qt.

The kit contains no Qt wheels. To add desktop support offline, put
trusted Linux wheels for PySide6 Essentials and matching Shiboken6 in
`qt-wheels/` beside `wheelhouse/`. Choose versions compatible
with your Python and operating system. Run the
following in the activated environment.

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
| Open the calculator | `hug ui calculate_shipping` | `hug web calculate_shipping` |
| Open hug studio | `hug design calculate_shipping` | `hug design --web calculate_shipping` |

Enter 10 and submit. Select International and submit again. Look for
12.5 and 45.0. Close the calculator. In Studio, change the Weight label
to **Weight (kg)**. Review the proposed change to `file.hug.toml` and
save. Close Studio and reopen the calculator to check the label. Close
it and confirm `hug run calculate_shipping 10 --international` prints
45.0. The shipping function in `file.py` should be unchanged.

## Check the change without opening a window

Read `file.calculate_shipping.hug.json`, then run
`hug test calculate_shipping --interfaces`. The four cases exercise
local Python, CLI and HTTP behavior, including a bad weight. The test
runs trusted code in disposable directories.

With desktop support installed, add this line immediately above
`"expect": 45` in the second case and rerun the command.

```text
"native": {"weight": "10", "international": true},
```

Look for a passing native check. It submits the offscreen form with
your saved label. The expected price stays the same. The Python
function works without the test file.

## Post a message

From `shipping`, run `cd ../board`. Inspect the page in Studio, then
close the editor and open the app.

| Try | Desktop | Browser |
| --- | --- | --- |
| Inspect the board | `hug design board.py:home` | `hug design --web board.py:home` |
| Run the board | `hug ui board.py` | `hug web board.py` |

Use `reader@example.org` and a short message. Submit once. Look for
the new row, the retained email and the empty, focused message field.
The table shows the time and text. The local `board.sqlite3` database
also stores the email in plaintext. Close and reopen the board to check
that the message remains.

## Explore the other projects

Close the board. For a desktop sign-in example, run `cd ../library` and
`hug ui --native --sign-in books.py`. Enter `Demo Ada` to see books 7 and
8. Close and reopen with `Demo Lin` to see only book 7. Anyone can use
these fictional identities. Changes last only until the window closes.

From either `board` or `library`, run `cd ../blank` to start a project
with `hug design .` or `hug design --web .`.

Close the app before discarding this copy. For a clean start, extract
the original kit again. Run `hug docs --manual` for the offline guide.

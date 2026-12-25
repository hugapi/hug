# Replaying the board without a source checkout

This is an automated rehearsal of the [owner kit](owner.md) using the
worked example in the installed manual. Keep it separate from unaided
trials, the [transfer exercise](transfer.md) and human timing. It gives
no estimate for the five-minute or fifteen-minute targets in HOPE 316.

## From a blank project

I built the kit with `solo.py` and a local CPython 3.12 Linux x86_64 wheel
for Hug 3.0.0a2, SHA-256
`e431a641b28d311390ef21f4c1630d61078415ed7a6fdb406131ad4bb18bd299`.
After extracting, I followed its README in a new environment using
`python -m pip install --no-index --find-links ../wheelhouse --only-binary=:all: --pre hug`
from `project`. No hug studio, Rust tools or example files are needed there.

The [quickstart](quickstart.md) introduces `hug dev` and local help using
a clock. For the board, use an empty directory of its own. From
`hug --help`, follow `hug docs --help` to `hug docs --manual`. To read the
same guide as files, run `hug docs --manual --build ../guide` with a new
destination. Open `../guide/index.html`, choose **Message board**
and follow **Board source**. Copy just the Python block into `board.py`.
Review it before running it. Use fictional addresses.

```sh
hug check --strict board.py
hug dev board.py
```

In a second terminal with the same environment and working directory,
compare the declared fields, reader help and actual public JSON.

```sh
hug inspect recent_posts --json
hug run recent_posts --help
hug run recent_posts
hug run recent_posts --limit 1
```

The tutorial uses a one-row table so two messages suffice to test Older.
The separate [change card](cards.md#f--return-to-the-board) starts again
with the original reader and table. The table passes its own limit to
the reader. Changing `page_size` does not change the CLI. Conversely,
changing the reader's Python default changes the CLI unless overridden.

## What the installed replay verified

The first run rejected invalid input without creating the database. A
valid post survived restart and the edit to five rows and one message
per page. A whitespace-only message failed. After adding two lines,
the response retained the address and marked the message for focus.
Older reached the first post. The CLI returned just the multiline post
with `--limit 1` and both posts by default. Only text and creation time
appeared on the serialized items and in the inspected output fields.

The second run seeded 21 posts through the form. It applied all ten edits
cumulatively and checked each source revision with `hug check --strict`.
At these checkpoints the actual table and CLI returned the following.

| Change | Table rows | First column | Default CLI rows | CLI with `--limit 12` | Poll setting |
| --- | ---: | --- | ---: | ---: | --- |
| 2 | 10 | Created | 20 | 12 | 30 seconds |
| 5 | 10 | Text | 20 | 12 | 30 seconds |
| 9 | 10 | Text | 5 | 12 | 15 seconds |
| 10 | 10 | Text | 5 | 12 | Off |

Reader help agreed with the actual default each time. At change 10 the
enhanced response to a successful submission still included the linked
table with the new message first. The command also saw that write once.
These checks exercise server responses, including polling attributes
and autofocus. Browser focus, timers, other tabs and reload behavior
need their own browser tests.

## Protocol 25 follow-up

The [owner kit replay](shipping-recovery.md#protocol-25-owner-kit-replay)
also exercised D and F. The installed walkthrough now starts the board
and reads the actual page, table and CLI after **every** edit. This caught
the distinction between the table's page size and the reader's default
immediately. After the first edit the table still showed 20 messages.
After the second it showed 10 while the command continued to return 20.
On later edits the browser title, submit label and position of the
fictional-data note were checked alongside the existing checkpoints.

The six separate [Chromium checks](../../browser_tests/test_board.py)
passed against the same installed wheel. They include two sessions,
draft retention, manual updates without scripts and retrying a failed
read after a save without sending the write again. Those fixtures use
one row per page and faster polling. The installed walkthrough uses 21
posts to check the real page sizes. Neither run measures human task time.

## Repeating the checks

Copy [test_board_walkthrough.py](../../tests/test_board_walkthrough.py)
and [test_runtime.py](../../tests/test_runtime.py) to a separate empty
directory. With the trusted wheel installed, run the following from that
directory. The second file supplies the loopback server helpers. No
checkout or project files are read. The tests execute the Python example
from the wheel in temporary projects and discard their databases.

```sh
python -IB -m unittest discover -s . -p test_board_walkthrough.py
```

## What changed in Python help

In the original rehearsal, `import hug` left `hug.store` unbound. The
table help mentioned refresh options without showing how to connect a
form or page through records. The follow-up Linux wheel with SHA-256
`0ab182a7515d3cd89f82361bf5e7c8a6778a4e49602ee8f9ae791fefbbfb78a4`
supports these steps in a Python prompt.

```python
import hug

help(hug.store.sqlite)
help(hug.table)
```

The [installed test](../../tests/test_store_help.py) verifies that
`dir(hug)` lists both store and docs before either is loaded. Accessing
`hug.store` and binding a collection opens no file. The table example
shows `refresh_on=composer.success` and the reader's cursor and limit.
The [typing check](../../tests/test_sdk_typing.py) verifies the record
type flows through to the page of results.

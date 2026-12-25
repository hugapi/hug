# Create an entry point from existing functions

The [installed editor exercise](test_creation.py) starts with a working
function or a pair of functions and **no page**. The editor can create a
standalone `app.py` beside them. A second environment with Hug alone runs
the saved page. Both exercises use disposable directories and loopback.

## Repeat the checks

Follow [the two-environment setup](../../docs/runtime.md) through the wheel
installation. Keep `ROOT` and `CHECK` from that shell. The driver uses
Python 3.11 or newer and the standard library.

```sh
unset GUIBUILDER_BIN
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
"$CHECK/both/bin/python" -IB "$ROOT/designer/research/acceptance/test_creation.py" -v
```

The driver checks for an identical Hug executable in both environments
and for the absence of `hug_designer` in the worker. It starts
`hug design . --no-open` in each scratch project. The [HTTP helper](../../tests/test_runtime.py)
uses the editor's private session and local origin. Keep the launch URL
private.

## What to examine

1. In the test, compare `QUOTE` and `BOARD` with `QUOTE_PAGE` and `BOARD_PAGE`.
   These are two [authoring proposals](../../../docs/application-authoring.md)
   and the exact Python expected on disk.
2. The `create` request in `preview` mode returns an inert page. In `review`
   mode it adds the Python diff, review notes and digest. Check the imports,
   route, public inputs, write effects and data exposed by any reader.
   **The new page has no access provider.** Running it executes module
   imports. Stop here for untrusted projects.
3. The `save` request requires the reviewed digest and explicit
   acknowledgement. The test compares every byte of the saved module,
   checks that sibling files stayed intact and reopens the returned target.
   A guarded fixture that would write a marker on import stays untouched.
   A save leaves the application stopped.
4. Only the known fixtures with the expected Python go on to
   `hug dev app.py` in the Hug-only environment. The guarded fixture never
   enters the running application.

### Shipping

Start with [calculate_shipping](../../../examples/shipping/file.py) in
`shipping.py`. Give `/shipping` a heading and a **Get quote** button. A
weight of 10 returns 12.5 domestically and 45.0 internationally. Swap in
[the express version](../../../examples/express/file.py) by hand. Break
the parameter syntax and reopen the page. The affected layout becomes
read-only. Repair it and reopen to find `speed` alongside `weight` and
`international`. The same `app.py` now gives 53.0 for international express.

A separate probe with the syntactically valid annotation `UnknownType`
still produced a structural sketch. The preview cannot establish whether
a type will resolve at runtime.

### Message board

Copy the declarations before the first `@hug.page` in
[the board](../../../examples/board/board.py) into `posts.py`. At `/`,
connect a **Share** form to `create_post`. Use `recent_posts` for a table
showing `created` and `text`, two rows at a time. Link the table to
`composer.success` and set a 30-second refresh interval.

Submitting without the session cookie returns HTTP 403. A bad address and
blank message return HTTP 400 with both validation errors. Neither creates
the database. After three successful posts, the sender's form retains
the address, clears the text and marks it for focus. A second session
requests a table fragment and follows the older-page link. It sees the
messages without the address. Restarting the worker preserves the posts.

### Refusals and recovery

The editor rejects a private input fixture, a request for `_email` as a
column, an unknown refresh source and an unacknowledged save. Changing
the route, source, presentation companion or destination after review
prevents a stale save. Each refusal leaves the files as found.

Review undo and redo separately in the same session. Undo removes only
`app.py`. Redo restores the exact file. A hand edit between undo review
and confirmation survives. In the measured build, a separate `project`
request after undo still listed the removed target. Opening it returned
HTTP 409 until redo. The test checks the file and open behavior. It makes
no promise of history surviving a restart.

## Installed result on 25 December 2026

All six checks passed on Linux x86-64 with CPython 3.12.16. The Hug
framework revision was `df46f06c`. The exact local builds were as follows.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 | `d08ee650bbbdb60876d6cc51164236c070ea7b4b6f593d15e08b70bec73b1a64` |
| hug-designer 0.1.0a1 | `785d890096de351126e88b021c77c5870c7b112c8afd79a3f47af7db6bd488f6` |

This is an HTTP protocol study. It checks the rendered focus and refresh
attributes and explicitly requests a fresh table fragment. Browser
focus, timed polling, visual authoring, human task times and deployment
require separate evidence.

# A board draft and its saved state

[post.json](post.json) supplies one fictional draft and a separately written
expectation. The two renderers receive only the draft. The test reads the
expectation after a deliberate keyboard submission. This file belongs to
the experiment. Hug does not discover it or interpret it as fixture syntax.

## Reproduce

Review [the board](../../examples/board/board.py) and
[the exercise](test_board_example.py) first. Running the tests imports
trusted Python, starts loopback servers and writes SQLite rows. Each test
copies only the board source into a fresh temporary directory. Do not
substitute a real database, user data or an application with external
effects. Temporary directories cannot undo external writes.

From the checkout root with Hug installed in an isolated environment,
install the optional native and browser dependencies and the Playwright
engine you intend to run. The default is Chromium.

```sh
python -IB -m unittest discover -s research/board-example -v
```

To repeat just the web tests with additional installed engines in Bash, run

```sh
for engine in firefox webkit; do
  HUG_BROWSER="$engine" python -IB -m unittest discover -s research/board-example -k test_web -v
done
```

The native test calls the installed page builder directly and sends Qt
keystrokes offscreen. The web tests use the installed
`hug web --no-open board.py` in a headless browser with scripts enabled
and disabled. Import and discovery costs are outside the experiment.

## What the exercise checks

- After entering the draft, a separate `hug run board.py:recent_posts`
  read finds no rows. No browser submission has occurred.
- Space on the native button or Enter on the web button submits the draft.
  The browser sends one POST and receives a 303 redirect.
- The input retains the email. The text field clears, receives focus and
  shows no new required-field error. Both renderers show the same message
  and the two intended columns. The email stays out of the public table.
- A fresh CLI read sees one committed row with just `created` and `text`.
  The generated timestamp is deliberately excluded from value comparison.

Qt waits for the initial empty read before submission and allows five
seconds for the updated row. This exercises the board’s success connection
ahead of its 30-second poll. The browser follows a redirect and renders the
page again. Its final state alone cannot prove a particular refresh edge.

## Local evidence and limits

On Linux x86-64, CPython 3.12.16, Hug 3.0.0a2, PySide6 Essentials 6.12.1
and Playwright 1.66.1, the native check and all six web combinations
passed. The wheel SHA-256 was
`70c8539d3937193c9d440247f4c2b9ab33cef48b3d61f9b849b426194c01d78d`.
The unmodified source was the board last changed at `b9d2e44d`.

As negative controls, removing only `clear_on_success` from disposable
copies caused failures in Qt and Chromium in both script modes. Removing
only `refresh_on` caused the Qt check to time out. The committed exercise
always copies the original source unchanged.

For HOPE 327, the reusable part is the common comparison of a draft,
visible state and committed public rows. Loading the draft, submitting it
and reading storage remain separate actions. A future page fixture could
reuse explicit adapter selection and the reviewed revision check, with
the page, form and table identified by their existing bindings. A
display-only sample should require none of this trusted execution. This
exercise provides no evidence for protected pages, Studio editing,
screen-reader announcements or physical keyboard usability.

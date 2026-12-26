# Rehearsing the second, fifth and tenth edits

**25 December 2026** · This is automated maintenance evidence on Hug code
and temporary form settings. No one used the visual editor in these checks.
An imposed task can expose which files need repair. It cannot tell us how
often people struggle, how long they take or whether our UI helps.

## Run the same cases

From the repository root, activate a clean environment with the matching
Hug wheel installed. Use the trusted example and tests in this checkout.
The [first script](layout_edits.py) sends the ten cumulative board changes
to Hug's static checker and inspects temporary copies of three forms.
It uses no app imports, handlers or network and discards the copies.

```sh
python -IB designer/research/layout_edits.py "$(command -v hug)"
```

The [separate runtime test](test_board_edits.py) **executes the trusted
board** in five fresh temporary directories, runs local servers, writes
fictional posts to disposable SQLite databases and reads them back from
new CLI processes. It uses the [framework test client](../../tests/test_runtime.py).

```sh
python -IB -m unittest discover -s designer/research -p test_board_edits.py -v
```

Both passed on Linux x86-64 and CPython 3.12.16 against Hug
[9419e295](https://github.com/hugapi/hug/tree/9419e2951258e14a337d6235cbc308096b336948).
The installed 3.0.0a2 wheel's SHA-256 was
`335133a37e415dd0ea2a899401e492f8c0415369f274f8cb4063ad3aa360c42a`.
The [representation probe](page-representation.md) produced the same
counts and diagnostics on this revision as on its original baseline.

## Board changes

[Cards F and G](../../research/usability/cards.md) are the source of tasks.
The harness uses fixed, unique source fragments of the checked-in example
to construct variants, independently of the designer. Each of the ten
cumulative changes passed `hug check --strict --stdin --json`.
Line counts below compare each checkpoint with the original board
using `difflib.ndiff`. They count the resulting diff, so intermediate
changes to the same line can disappear.

| Checkpoint | Cumulative line changes | Verified at runtime |
| --- | --- | --- |
| F2 | +2, −2 | Five-row message editor. Ten messages followed by one older message. CLI returns all eleven. |
| F5 | +5, −4 | Dispatches heading and Share button. Text precedes Created with the same public field set. |
| F6 | Intermediate check | Rendered polling interval changes from 30 to 15 seconds. The form-success connection remains. |
| F10 | +7, −6 | Fictional-data note precedes the form. Seven rows. CLI returns five while the page still shows ten. Polling attribute removed. Manual refresh and form-success connection remain. |
| G | Separate repair | Rename the input to `message` while the stored column stays `text`. Fix reset and focus separately. Both follow the renamed field. |

At each checkpoint one invalid submission returned 400 with both field
errors and created no database. Eleven accepted posts returned 303.
The response after the last post retained the sender's email and supplied
an empty textarea with `autofocus` and no invalid marker. The second
session's pages omitted the address. The CLI read persisted posts with
only `text` and `created`. These are protocol and markup checks. Verify
actual focus, polling cadence, draft retention and simultaneous browser
updates separately with browser tests.

The rename left **two** stale references. Hug reported `HUG-FORM-001`
twice, once after the reset repair and zero times after the focus repair.
A useful inspector should show both references together, where each
comes from and which belong in application code. A text-wide rename
could also change the public table column by mistake.

## What an order override costs

For the [board, CSV and express fixtures](../../research/authoring/README.md)
we tried the same two edits with and without the saved `order` line. The
rest of each file retained button, labels, hint, a comment and another
function's section. The additions and renames are **independent synthetic
signature changes**. They probe static presentation inspection only.
The script deliberately leaves function bodies unchanged in this part.

| Temporary form | Added input | Renamed input | Settings edits for addition, inferred / saved order | Settings edits for rename, inferred / saved order |
| --- | --- | --- | --- | --- |
| `create_post` | `notify` | `text` → `message` | 0 / 1 | 1 / 2 |
| `spreadsheet_to_csv` | `header` | `text` → `cells` | 0 / 1 | 1 / 2 |
| `calculate_shipping` | `insured` | `weight` → `mass` | 0 / 1 | 1 / 2 |

One edit here means changing a single settings location while retaining
the prior customization. It counts neither keystrokes nor clicks. With
inferred order, a new input appeared immediately. With explicit order,
inspection failed until we placed the new input. After a rename, fixing
the label table alone still left an invalid order in every reordered case.
The harness checks both rejections, recovery and byte-for-byte preservation
of each input file across inspection.

**Design implication.** Omit unmodified order on a new design. When an
author deliberately reorders fields, show both the order entry and field
table for review on a later rename. Require the author to choose the new
name and placement. Preserve every unrelated property. This cost does
not justify removing a deliberate hand-written order without permission.

## Which edits to try visually

The board repeatedly touches presentation but distributes it across
several declarations. F3, F4 and F7 exercise the heading, caption and
placement of a text note. Try these on an explicitly selected page under
[HOPE 313](https://github.com/hugapi/HOPE/blob/12a90f755eeb979f22dc08f6e6345125364540d2/all/HOPE-313--Visual-Interface-Authoring.md).
F1 and F8 alter metadata on the function's declaration outside that page.
F2 and F9 affect separate reader limits. F5 mentions the public column
list. F6 and F10 control reads. Keep these in code and explain the source
of each decision. Repetition of F1 and F8 was specified in advance.

For the next usability session, use the
[existing observer procedure](../../research/usability/README.md#observer-only--repeated-layout-work-hope-313)
to record time to find each setting, preview attempts and additional
corrections. Compare visual, code-only and conventional implementations
with the same behavior checks and counterbalanced task variants. Score
human, assisted and scripted sessions separately. Test a return visit
with a renamed input and a stale reference. No human evidence, deployment
timing or speed advantage follows from this rehearsal.

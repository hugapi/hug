# Express shipping recovery in the offline owner kit

Automated replay of `4aed4f11` on Linux CPython 3.12, using the archive's
offline install command and matching wheel SHA-256
`dab3b2340252ab6314d5edea8bc4e7ed1491c2caeedee21087a6eef339c33544`.
I used the [worked second edit](../../examples/express/file.py) and adapted
the quickstart's home page to link to `hug.ui("/shipping")(calculate_shipping)`.
This tests the exercise and its feedback. It supplies no human timing or
unaided completion evidence.

## Move one check from B to C

The [owner kit](solo.py) starts with the browser. Card B asks the owner
to try an unsupported speed before C introduces the command line.
The form only offers `standard` and `express`. There is no third value
to submit through the normal controls. Calling the plain Python function
with `speed="overnight"` gives the standard price because Python does
not enforce `Literal` at call time.

The revised owner kit asks B to show both choices and recover from a
blank weight with express selected. In C the owner rejects an unsupported
speed on the command line, then corrects it. This split is specific to
the browser-first kit. The archived study still assigns interfaces
differently.

## What the owner would see

With scripts disabled, both `hug ui calculate_shipping` and the linked form
under `hug dev app.py` passed the same sequence in Chromium, Firefox and
WebKit. Speed starts at standard. Weight 10 returns 12.5. Clear Weight,
check International, choose express and submit. HTTP 400 says “Weight is
required.” Both choices remain set and the previous result disappears.
Tab twice from the summary, type 10 and press Enter to get 53.0.

| Command after `hug run calculate_shipping` | Result in the frozen kit |
| --- | --- |
| `--help` | Lists both speeds and says “default hidden”. The UI and `hug inspect calculate_shipping` show standard. |
| `10 --speed=express` | Exit 2, “Unknown option --speed=express”. No indication that a space fixes it. |
| `10 --international true --speed express` | Exit 2, “Too many positional arguments”. Use the switch alone. |
| `heavy --speed overnight` | Exit 2, names both fields, asks for a finite weight and lists the valid speeds. No quote. |
| `10 --international --speed express` | Exit 0, 53.0. Omitting both options returns 12.5. |

## Changes after the frozen build

The follow-up parser accepts both `--speed express` and `--speed=express`.
It preserves underscores, empty text and additional equals signs in
attached values. The same choice validation runs on either spelling.
Help identifies the default only for public choices and other already
visible scalar defaults. An extra true or false after a boolean switch
points to the two switch spellings when no positional input remains.
[CLI checks](../../tests/test_runtime.py) cover the choice and a hidden
credential. The [binding tests](../../crates/hug-core/src/lib.rs) cover
duplicates, null and boolean switches, and positional text.

The worked function accepts negative weights. A finite input of `1e308`
with international delivery overflows the result. The CLI reports a
non-finite result and the browser shows a generic HTTP 500. If the
exercise needs realistic package limits, make them explicit in the
application. The card currently supplies no such rule.

## Protocol 25 owner kit replay

This automated replay used the [solo kit](solo.py), a fresh Linux
CPython 3.12 environment and the instructions in its README. The wheel
was `hug-3.0.0a2-cp311-abi3-linux_x86_64.whl`, SHA-256
`906714e5b040b23720854271581c7eb88f58be48de3ee560ab7270e78c382a42`.
The project started empty. The two shipping functions used in sequence
came from **First steps** in the exported manual. The browser checks
used headless Chromium from a separate Playwright environment.

- **A** gave 12.5 and 45.0 for weight 10.
- **B** offered standard and express. Submitting a blank weight kept
  international and express selected. Correcting the weight to 10 gave
  53.0. Returning to domestic standard gave 12.5.
- **C** rejected `--speed overnight` with exit 2, both valid choices and
  no result on stdout. The international express CLI result matched the
  linked browser calculator at 53.0.

The earlier quickstart registered a standalone form and linked to it
from a page. `hug dev app.py` serves both. With `hug ui --web app.py`
the home page loaded but following the link returned 404. The revised
[clock example](quickstart.md#link-to-the-same-calculation) declares both
pages. For C, the replay kept that structure, imported the new function
and changed the label and destination. The [clock regression](../../tests/test_web_application.py)
checks that the CLI, JSON endpoint and linked form each return 125.

The [help checks](../../tests/test_command_docs.py) distinguish a default
drawn from public choices from a free-text value. The exported guide now
matches the choice help. The same build passed the [board replay](board-walkthrough.md).
These results describe worked examples and automated checks only.

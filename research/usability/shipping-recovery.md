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

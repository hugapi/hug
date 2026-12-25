# After the manual · observer copy

Can a developer use a worked example to change a different Python tool?
This exercise measures that transfer separately from [first use](README.md).
Do it after any unaided tasks, with the same consent, privacy, accessibility
and stopping rules. There are no participant results yet.

## Prepare and reveal

1. Prepare the blank wheel kit as in the [trial protocol](README.md).
   Use a compatible local wheel, a disposable environment and loopback
   only. Record the wheel digest. Give the participant the kit alone.
   Keep the checkout and source archive private. Both contain the answers.
2. Let the participant run `hug docs --manual` and read **Start with a function**
   through the shipping change. Allow a scratch copy. Record reading time
   and any prior exposure separately. A blank project still has access
   to worked shipping and board solutions through the executable.
3. Start in a fresh folder containing only [garden.py](transfer/garden.py).
   Give [T1](transfer/first.md) alone. Keep the manual, local help and
   editor completion available throughout. Count lookups during each
   card's time. No online search, AI or supplied solution.
4. Reveal [T2](transfer/second.md) after T1. Ask for the predictions before
   editing. If T1 is incomplete, offer a fresh copy of the
   [first answer](transfer/observer/first.py) as `garden.py` and record
   the handoff. Keep the [second answer](transfer/observer/second.py)
   private. Never copy the whole exercise directory into a project.

## Score demonstrated behavior

Start each clock at reveal. Include reading, edits, restarts, rejected
attempts and verification. Count each numbered check once. Require all
parts of a check. Accept different source code and parameter names that
satisfy the behavior. Timeboxes organize the session.

**T1 · 5 minutes, four checks**

1. Before edits, 13 herbs give 2 on both the command line and form.
2. With 7 herbs, 5 flowers give 1 tray and 6 flowers give 2 on both.
3. The old call still gives 2. The participant identifies the optional
   parameter and explains why the new field defaults to zero.
4. A single calculation runs in ordinary Python without Hug. Ask the
   participant to demonstrate the direct call.

**T2 · 8 minutes, six checks**

1. Before editing, predict 1 mixed large tray and 2 separate ones.
   Explain rounding once versus rounding each crop independently.
2. Command help and the form offer both small and large.
3. The command rejects medium, names the permitted sizes and gives no count.
4. Correct the size. Show 1 mixed and 2 separate for 13 herbs and
   11 flowers on large trays in both interfaces.
5. Omitting both options preserves the old behavior. Check 13 herbs
   alone (2) and 7 herbs with 5 flowers (1). Verify one shared calculation.
6. Explain where the choices are enforced. Python type annotations alone
   do not reject a direct call. In the reference, an unknown dictionary
   key raises `KeyError`. Accept a correct explanation of their own code.

Record a summary per card in a private copy of [scores.csv](scores.csv).
Use `cohort=manual-transfer`, `stack=hug`, `starting_point=existing`,
the actual visit number and `task=T1` or `T2`. Use `starting_point=reference`
after a handoff. Leave `check` blank on summaries. Record elapsed seconds,
first correct result time, first obstacle, failed attempts, checks passed
and attempted, and prediction accuracy. Mark unobserved checks separately.
Use `pass` for all checks, `fail` for a demonstrated miss, `timeout`
at expiry, or `assisted`, `stopped` or `unverified` as appropriate.
Manual use is expected. Seeing the observer solution during a card counts
as assistance.

Report full on-time passes over everyone starting each card, broken down
by starting point. Also report how many original starters passed both on
their own code. Keep timeouts, incomplete attempts and handoffs visible.
These rows are outside the primary scorer. Do not infer a first-use result
from them.

## Rehearse offline

With the matching wheel installed, run from the checkout in a POSIX shell
with one wheel in `wheelhouse`.

```sh
HUG_TRIAL_WHEEL="$(echo wheelhouse/hug-*.whl)" \
  python -IB -m unittest discover -s tests -p test_transfer.py -v
```

The [rehearsal](../../tests/test_transfer.py) checks kit contents, manual
exports, Python calls without site packages, both edits, form submissions
and CLI recovery. A disposable instrumented copy checks that the rejected
command never reaches the handler. A missing count alone cannot establish
that. Automation cannot score a person's prediction or comprehension.

# Release walkthrough

Use the [solo exercise](owner.md) for 3.0. The original study design below
is archived. No recruitment, participant scores or cohort target apply.

## Offline usability trial · facilitator copy

This is a protocol for HOPEs 300, 301 and 316. No participants or results
are represented. Give out the [quickstart](quickstart.md) and only the
current [card](cards.md). Keep these notes, examples, scoring key and
future requests out of the participant's directory.

For an existing Python utility, use the separate [script-to-site
exercise](existing-script.md). Keep those observations outside A–C.

## Prepare a participant kit

From a trusted checkout, use a wheel built on the target platform. For
example, with exactly one wheel in `wheelhouse` in a POSIX shell, run

```sh
python -IB research/usability/prepare.py wheelhouse/hug-*.whl participant.zip
```

Keep the printed wheel and quickstart digests in the facilitator log.
The tool checks the wheel's contents and record against this checkout.
It cannot authenticate its publisher. Use a fresh destination. The zip
contains a blank project directory, a relative installation command in
the quickstart, and the wheel. It includes no tasks or scoring material.
Unpack it and rehearse in a throwaway environment before handing out a
fresh copy. Provide a new empty project folder after any clock practice.
Reveal cards separately, one at a time. No participant data is collected
by the preparation command.

## Keep independent work separate from following a tutorial

The installed manual now contains worked examples for several cards.
The wheel therefore travels with solutions even when the project folder
is blank. Before timing, explain that participants may use local command
help, Python help, the quickstart and editor completion. Save walkthroughs
and complete solutions for a separate session. Apply the same rule to
both stacks in a comparison.

Record any exposure to a worked solution, including a later task revealed
early. Keep the original study ID and time. Mark an affected card
`assisted` if the participant used the solution, or `unverified` if you
cannot establish whether it helped. Never replace the participant.
Keep times for following the manual separate from the primary score.
For the board, distinguish building from an empty file, running a copied
listing and making an independent change after reading the tutorial.

The separate [transfer exercise](transfer.md) tests whether someone who
read the manual can apply the same ideas to a different utility. Run it
after any independent tasks and keep it outside the primary cohort.

## Before the session

- Plan five Python developers who have never used Hug as the primary
  cohort. Aim for three who mostly write scripts and two who build APIs.
  Record the primary workflow before testing and show individual outcomes
  by workflow. Five sessions can uncover obstacles but cannot establish
  differences between groups. Record experienced Hug users, Python
  beginners and AI-assisted
  sessions separately. Never replace a timeout with a fresh participant.
- Explain the tasks, data retained and right to stop or withdraw. Get
  agreement before starting. Use random study IDs, fictional data and
  disposable local environments. Keep scheduling contacts separate.
- Prepare an empty project folder, activated blank CPython venv, browser
  with two independent profiles, JSON client, editor with local completion
  and a directory containing one compatible local Hug 3 wheel. Test this
  setup in a throwaway venv first. No checkout, prefilled history,
  cloud completion, internet search, chat assistants or live accounts.
  Keep loopback available. Let people use their usual accessibility tools.
- Pin the wheel digest, platform, interpreter, browser, quickstart revision
  and editor setup in the run log. Use the install command on the sheet
  from inside the blank project directory. Time setup and install separately. Use a fresh
  project if the participant tried the clock example.
- Read aloud “We are testing the tools. You can stop at any point.
  Please show me each result when ready. I won't suggest solutions.”
  Clarify task wording only. Log the first obstacle before giving help.
  If a timebox expires, record incomplete and offer a separate assisted
  continuation. A supplied solution never becomes an unaided success.

## First session · up to 20 minutes after installation

Assign first → second interfaces in order across the five participants.
Use form → CLI, CLI → form, JSON → form, form → JSON, CLI → form.
Measure from each card reveal to a demonstrated correct result. Include
reading, typing, restarts and corrections. Keep each clock independent.

| Card | Timebox | Observe and mark each check separately |
| --- | --- | --- |
| A | 5 min | 10 gives 12.5 then 45. Record first correct value time separately. Function is importable without Hug. Compare project contents before and after launching. |
| B | 5 min | Standard remains 12.5 domestic. Choices are discoverable. Unsupported speed gives a useful correction and no result. International express gives 53 after recovery. |
| C | 10 min | Both assigned interfaces agree on express and defaults, one calculation, local home link opens a working form. Include the form when testing a JSON start. |

For A and B, report both the first-result count and the stricter full-card
counts. The proposed learnability threshold is **at least four of the same
five** reaching a first correct result in five minutes and completing B
unaided within the next five. Start B immediately when A ends, with no
banked time. Report C separately. Flag a computed quote for a rejected
choice. A missing result alone cannot establish zero handler calls.

For rehearsal only, use [shipping](../../examples/shipping/file.py) and
[express](../../examples/express/file.py) in separate scratch directories.
Run `hug run calculate_shipping 10` and, in the latter,
`hug run calculate_shipping 10 --international --speed express`.
Check CLI help, select choices and the POST schema against the same rules.
Local command examples and board behavior are also covered by
[installed tests](../../tests/test_runtime.py).

### Score the primary five offline

Use a private copy of [scores.csv](scores.csv) outside the checkout. Keep
the header unchanged. In the original first session use one summary row
per study ID per card. Set `cohort=primary`, `stack=hug`, `visit=1` and
`starting_point=empty` throughout A–C. Put A, B or C in `task`. Leave
`check` and `ai_tokens` blank on these rows. The [scorer](score.py) ignores
rows outside that selection, including individual checks. Keep paired,
assisted continuation and rehearsal sessions in separate cohorts.

Record `elapsed_s` from each reveal and `first_result_s` for the first
correct unaided result on A and B. Use `pass` only after every check.
If recording check counts for a pass, enter both and make sure they
agree. Run from the repository root with the private CSV's actual path.

```sh
python -I research/usability/score.py /path/to/private/scores.csv
```

The helper reads locally and prints aggregate JSON without IDs or notes.
Check `observed` against the session count. A header-only file or no
eligible rows gives an unmeasured threshold and no outcomes. Duplicate
card summaries, more than five IDs and invalid timings stop scoring.

- `full_on_time` requires a pass within the card's own timebox. Of the
  five planned observations, all others count as `incomplete`, including
  `missing` summaries. See `statuses` for the recorded outcomes.
- `first_on_time` credits a demonstrated result within 300 seconds even
  if a later check failed or timed out. Leave the time blank if no first
  result was seen. Use `unverified` if the observation is uncertain.
- `same_person` counts an on-time A first result and a full on-time B
  pass under the same ID. C stays separate. Missing A or B, assisted,
  stopped or unverified outcomes and passes missing elapsed time or A's
  first-result time leave the pair `unresolved`. The threshold remains
  `unmeasured` until all five pairs are resolved. Four or five qualifying
  pairs meet the proposed threshold for this group only.

## Board session · separate 15-minute local exercise

Give D alone with another empty directory. Give everyone the same offline
API index below. A participant who already saw
the board example belongs in a separate maintenance group. Time to first
persisted post, time to a working local board, and time through the full
checklist are distinct. Mark status at five minutes, then continue to
15 minutes. The five-minute goal is a hypothesis. Record facilitator
verification and fixture loading separately with full elapsed time.

> For the board, explore Python's `help()` on the local `hug` package.
> The interface includes `page`, `column`, `form`, `table`, `Page`,
> `Email`, `NonEmpty` and `TextArea`. Storage is in `from hug import store`.
> Use `hug dev` to run a file containing registered pages.

1. Start empty. Check no initial errors, live corrections, malformed
   email and spaces with scripts off, zero writes. Submit once successfully,
   keep email, reset and focus message, no immediate error. Reload once.
2. Add 20 fixture rows through the app's normal writer. Expect pages of
   20 and 1, newest first, and persistence after restart. Check both the
   public reader output and another session for email. The author may see
   their own address in the form.
3. In B keep a focused draft while A posts. On the newest page check B
   after the next successful poll. On an older page keep position. Repeat
   manually without scripts. Observe that polling only reads.
4. Test a failed read after a successful write. Retry the list and count
   one write. In a protected variant revoke access and check direct reads
   too. Record untested cases as unverified. The sample board is public.

After D, use a separate disposable copy of
[board.py](../../examples/board/board.py) as a standardized maintenance
starting point if needed. Record that switch. From the copy's directory:

```sh
hug dev board.py
# In another activated terminal in the same directory, after the first post
python -B -c "from board import create_post; [create_post('a@example.org', f'Parcel {n}') for n in range(20)]"
hug run recent_posts
```

For facilitator rehearsal run these commands from the checkout after
[preparing Chromium](../../browser_tests/README.md). They exercise the
reference fixtures only. Never attribute their results to participants.

```sh
python -I -m unittest discover -s tests -p test_board.py
python -I -m unittest discover -s browser_tests -p test_board.py
python -I -m unittest discover -s browser_tests -p test_revocation.py
```

No deployment is part of this offline kit. Mark account setup, provider
configuration, publication, restart verification and cleanup unmeasured.
Local success cannot demonstrate a fifteen-minute deployment.

## Review and return visit

Use E with the [separate review packets](../review/README.md). Allow the
supplied packet files in addition to the usual offline tools. Follow their
assignment and key. Collect predictions before any execution, including
direct requests and concurrent or stale actions. Mark missed authorization
bypasses as failures regardless of speed. Score exposure and false alarms
separately. Keep review time distinct from time spent producing changes.

Give F1–2 after D, then revisit after 24–48 hours for F3–10. Record the
actual interval and any intervening practice. Allow 10 minutes per block
(1–2, 3–5, 6–10). At 2, 5 and 10 have a reviewer use E on the actual
diff and tests. Ask which records leave storage, who can read them,
where writes occur, and whether refresh can repeat one. Verify page
counts, retained validation and focus, stored text, column visibility
and behavior of automatic versus manual refresh. For F9 ask the developer
to predict the effect of the new default before running the app.

### Observer only · repeated layout work (HOPE 313)

Keep the cards and clocks unchanged. During F, note the presentation
property being edited, such as editor height, heading, button label,
column order or explanatory text. At checkpoints 2, 5 and 10 summarize
the preceding block in extra [score rows](scores.csv), keeping the
original task ID. Use these `check` values with the property in place
of `height`.

| Check | Record from observation |
| --- | --- |
| `height.locate` | Seconds from the end of the prediction to the first edit of the relevant setting in `elapsed_s`. |
| `height.preview` | One row per edit followed by a visual check. Count a batch of edits viewed together once. |
| `height.rework` | One row per correction to that property after a visual check, with a short reason category in `first_obstacle` if known. |

Mark uncertain observations unverified. Exclude these rows from task
pass rates and elapsed-time sums. Keep polling, permissions, validation,
reset behavior and CLI defaults separate. F1 and F8 both request a
height change. That repetition is scripted. Look for extra corrections
or the same difficulty arising independently across edits and people.
Record unsolicited requests separately by category without prompting
for an editor or retaining quotes.

### Repair

Give G on a **separate** throwaway board after F2 and again on return.
Use the reference example, rename the writer's text input and its use in
the function, and update just one of the two references in the form.
Leave the stored record unchanged. On return use a fresh name and leave
the other reference stale. Time diagnosis, edit and verification separately
within five minutes. Alternate which reference breaks first. Do not reveal
the setup. Stop all servers before discarding each copy.

## Fair comparison and reporting

Use the [paired shipping protocol](comparison.md) for the conventional
quickstart, executable references, repeated changes and repair tasks.

Use the same behavior, data volume, failure injection, browser, hardware,
timeboxes, offline help allowance and test assertions for a conventional
Python stack. Preselect and pin that stack. Require comparable prior
experience or stratify by experience. Pairing reduces variation in Python
skill. Alternate which stack runs first and balance equivalent task
variants so learning the solution does not always favor the second tool.
Report first-exposure and repeated tasks separately. Keep the primary five
Hug-first observations distinct from any counterbalanced comparison.
Report individual paired differences and denominators, including incomplete
attempts. Five observations support design feedback, not population claims.

Use [scores.csv](scores.csv) outside the checkout, one row per task,
check or prediction. Use seconds from reveal, or from session start for
setup and milestones. Status is pass, fail, timeout, assisted, stopped or
unverified. Leave unobserved measures blank. Record first obstacle as a
short category, count failed attempts, unique files opened, maintained
application lines excluding generated files, direct dependencies and
passed versus attempted checks. If separately testing AI assistance, pin
model, prompt and tools and record tokens. Keep those results separate.

Retain only coded counts and redacted categories. Avoid names, timestamps,
raw prompts, source, transcripts, recordings, paths and screenshots.
Keep scores access-restricted outside version control. Agree on a deletion
date in advance, remove scratch environments after the visit and report
aggregates that do not identify individuals. A withdrawn participant's
data must be removed. Disclose attrition without silently changing the
denominator.

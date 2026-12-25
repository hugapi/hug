# Expense review study · moderator guide

This kit exercises the human review questions in HOPE 301. It generates
six variants of a fictional single-worker app with an in-memory ledger.
Each requested change has a clean control and one version containing a
known fault. The kit contains deliberately incorrect application code.
Keep it out of deployed applications. No real example or ledger is used.

## Prepare a session

Use the Python environment containing the matching Hug wheel from the
repository root. Choose a fresh destination outside the checkout.

```sh
python -I research/review/prepare.py /tmp/hug-review-session --seed 42
python -I -m unittest discover -s tests -p test_review_kit.py
```

The generator imports only the fixture apps it writes to the new folder
to capture runtime evidence. It never invokes an approval handler. Existing
destinations are refused. Record the seed, checkout revision, Python version
and wheel digest. Reuse the same versions and seed to reproduce a session.
The tests use temporary copies and loopback HTTP to verify the key against
the installed worker. These checks measure fixture behavior only.

## Run a blinded exercise

1. Keep this guide, generator and generated `moderator.json` private.
   The JSON maps packet numbers to tasks and the presence of a fault.
   Each form contains all three tasks in shuffled order. A task that has a
   fault in A has a clean control in B, and vice versa.
2. Alternate A and B across reviewers. Copy a **single numbered folder**
   into a fresh workspace for each exercise. Never give the same person
   both variants of one change. Share the enclosed `review.md`. Avoid
   hinting at the expected fault count. Each participant can inspect the
   saved JSON and diff offline. Record tool availability and keep it
   consistent across groups.
3. Start timing when the participant opens the packet. Freeze the first
   written predictions, decision and confidence before execution. Stop the
   review timer. Then allow direct tests and record corrections separately.
   Keep verification time separate. Dispose of the workspace afterward.
4. For a comparison with a conventional implementation, first verify
   equivalent data, behavior, faults and tests. Assign different matched
   tasks across stacks and alternate stack order to reduce learning effects.
   This kit supplies the Hug arm only. It contains no participant results.

## Answer key

The requested change applies only to the named task. Every exercise starts
from the same baseline. Each scenario starts with a fresh worker.

| Prompt | Expected behavior |
| --- | --- |
| 1. Manager boundary | Threshold task, both variants — Max sees Approve and succeeds on 1, 2 and 3 through USD 750 inclusive. Only 4 is denied. Other tasks — only 1 qualifies at USD 500. Above the limit the list is empty and direct POST returns 403. |
| 2. Finance submits its own expense | Empty actions, 403, approver stays null. In the seeded threshold variant the finance shortcut precedes the ownership check. Lee sees Approve, gets 200 and becomes the approver. |
| 3. Two submissions | Max gets 200, Lee gets 403, Max remains approver. The seeded receipt variant only checks eligibility on POST. Lee also gets 200 and overwrites Max. After the first approval both actors see empty actions in all variants. |
| 4. Read visibility | Jo sees `id=2`, `submitted_by="jo"`, `amount_cents=50001`, `approved_by=null`. Both projection variants also return `currency="USD"`. Only the seeded projection includes `internal_note="Demo note B"`. |

Success returns the string `Approved` except in the receipt task, where it
returns `Approved #1 by max` for Max or `Approved #1 by lee` for Lee.
A successful write replaces one in-memory record under a lock. There is
no durable write or notification. The demo account header is a lab fixture.
No authentication claim follows from it. The existing direct-call tests
pass in all six variants. The saved registration diff can show changes to
public fields. It cannot decide whether a particular person may approve.

## Recording sheet

Use one row per packet. Store only a pseudonymous participant ID. Keep
first predictions and later corrections separately.

```csv
participant,packet,order,tools,seconds,files_opened,confidence_1_to_5,boundary_correct,self_correct,stale_correct,fields_correct,effects_correct,decision,missed_defect,false_alarm,verification_seconds,corrections
```

Mark each prediction correct only if it covers every requested outcome.
Mark a miss when the reviewer fails to identify the seeded behavior and its
consequence, even if they reject the change for another reason. A missed
permission bypass fails the exercise regardless of speed. Track objections
to clean controls separately and investigate genuine new defects before
classifying a false alarm. Do not count automated checks as human scores.

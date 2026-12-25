# From an existing script to a site · observer only

This is a separate maintenance exercise for HOPEs 315 and 325. It is
independent of the empty-folder shipping tasks and the timed board.
Follow the [session rules](README.md) for consent, privacy, accessibility,
help, incomplete attempts and cleanup. Do not expose this exercise before
a planned first-use session. Record prior Hug, scripting and API experience
and whether the developer has seen this solution.

## Prepare offline

Install the same pinned local wheel in a blank environment for each
session. Record setup, installation and browser launch separately.
Prepare a fresh directory containing **only** the original
[file.py](../../examples/shipping/file.py). Keep the checkout, sample site,
guide, future cards and answer key away from the participant. Keep the
original bytes privately available for comparison. Use a fresh browser
profile, one terminal for the server and another for commands.

Reveal [one card](existing-cards.md) at a time. For S2 give everyone the
same pointer to local help. “Explore Python's help on `hug.page`,
`hug.site`, `hug.column`, `hug.heading`, `hug.text` and `hug.form`.
See `hug dev --help` for serving the file.” For S4 allow local help on
`typing.Literal`. Record any further hints as assistance. Use an ordinary
editor for the baseline. A visual authoring or AI-assisted run needs
a separately labeled cohort, the same behavioral checks and a record of
tool versions. Keep generated Python that the developer must maintain in
the code count.

## Observe

Start each clock at reveal. Include reading, corrections, save and
verification. Record each demonstrated result and timeouts separately.
These timeboxes organize the session. They are not release targets.

| Card | Timebox | Verify |
| --- | --- | --- |
| S1 | 5 min | First correct quote, then 12.5 and 45 in each interface. Record which came first, keyboard success and whether the command created files. |
| S2 | 10 min | One server, both addresses, round-trip navigation, packing guidance, exactly one notice on each page, working prices and unchanged script. Check the Python source for a single computation and one shared notice. Stop the visual editor if present and rerun from the terminal. |
| S3 | 5 min | Before editing, predict both affected pages and unchanged rates. Check one wording edit, both pages at 5 pm and an unchanged price. Record corrections if the developer finds a missed page. |
| S4 | 5 min | Both choices visible. Omitted speed and explicit standard keep the price. Reject overnight without a quote. After correction expect 53 international express. Check both notices. |
| S5 | 5 min | Explain the failure, restore service, confirm 53 and 12.5 plus the later cutoff on both pages. Separate diagnosis, repair and verification times. |

For S5 use a **separate disposable copy** of the working site, keeping
the developer's files intact. With the server running, replace the
weight annotation `float` with `float[` in the copy of the calculation.
Confirm the old site has stopped serving quotes before revealing the
card. If that edit cannot be applied, or an earlier timeout blocks a
later task, use the reference below and record the switch. Never credit
the handoff as completion of an earlier card.

Record one summary per card in a private [score sheet](scores.csv).
Use `cohort=existing-script`, `starting_point=existing`, `stack=hug`,
`visit=1` and `task=S1` through `S5`. Use `starting_point=reference`
after a handoff. Log first-result and total seconds, failed attempts,
checks passed and attempted, files opened and maintained lines. Add
separate check rows for prediction accuracy, keyboard completion and
recovery phases. Report by starting point with incomplete attempts and
unverified checks visible. These rows never enter the primary A–C score.

## Rehearse without a participant

In a development checkout with Hug installed, run the following offline.

```sh
python -IB -m unittest discover -s tests -p test_shipping_site.py -v
```

Use the [site guide](../../docs/shipping-site.md) for manual rehearsal.
The reference starts with the original script and adds
[app.py](../../examples/shipping/app.py). For the S5 starting point use
the same entry file with the note changed to 5 pm and replace `file.py`
with [the express version](../../examples/express/file.py).
The automated checks use loopback HTTP and the CLI. They provide no
evidence of human timing, keyboard use or independent comprehension.

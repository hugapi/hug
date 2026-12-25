# Paired shipping exercise · facilitator only

This covers A–C and maintenance of a small calculation. The board and
access-control exercises have separate checks. No human results are included.

## Prepare two arms

Use two fresh environments per person with identical Python and editor
settings. Stage the Hug wheel in one local wheelhouse. For the other,
prepare a wheelhouse ahead of time on a matching machine.

```sh
python -m pip download --only-binary=:all: --dest WHEELS fastapi==0.168.4 uvicorn==0.58.0
```

Keep exactly one version per distribution, record all wheel digests and
reuse the same directories throughout. Disconnect before testing installs.
Give only the assigned [Hug](quickstart.md) or [conventional](conventional.md)
sheet. Allow command and Python help in both arms. Reserve worked tutorials
for a separate session. The sheets are part of the comparison.

Record prior scripting, API and FastAPI experience separately, including
none. Within each script-first and API-first experience group, rotate CLI,
JSON and form starts. Use the same assigned interface pair in both arms.
Alternate Hug first and FastAPI first within each group. Keep anyone who
has seen a solution out of first-exposure counts.

Run [A–C](cards.md) from empty folders using the [same clocks](README.md).
Repeat with a fresh folder on the other stack. Counterbalance variants
independently of stack order. For variant B change the two rates to 1.50
and 4.25 and the supplement to 9. At weight 10 the domestic, international
and international express answers become 15, 42.5 and 51.5. For a form
with fixed choices, send the invalid speed through its underlying request.
Check the correction names valid choices. Count an omitted speed separately
from an explicit standard choice. Record any transfer from the first arm.

## Rehearse and prepare the maintenance copies

After A–C, give both arms the same starting behavior regardless of earlier
timeouts. In separate empty directories copy [file.py](../../examples/express/file.py)
plus just the corresponding adapter below. Both use the original rates.
Mark these rows as supplied reference work. Never score the copies as A–C.

| Arm | Adapter | Command | Website and JSON |
| --- | --- | --- | --- |
| Hug | [registered.py](fixtures/registered.py) | `hug run file.py:calculate_shipping 10` | `hug dev registered.py` |
| Conventional | [conventional.py](fixtures/conventional.py) | `python conventional.py 10` | `python -m uvicorn conventional:app --host 127.0.0.1` |

Open the printed URL and follow the link. Try the command with
`--international --speed express` and POST
`{"weight":10,"international":true,"speed":"express"}` to
`/calculate_shipping`. Expect 53 on each. Stop with Ctrl+C. The conventional
form uses GET for this read-only quote and Hug uses POST. Compare outcomes,
including invalid inputs, without requiring the same markup or HTTP method.

For automated rehearsal install both sets of wheels in a separate test
environment. From the checkout run
`python -IB -m unittest discover -s tests -p test_usability_comparison.py -v`.
Require two passes. A skipped arm leaves the comparison unverified.

## Reveal one change at a time

Use fresh copies per arm, then keep changes cumulative. Ask for the predicted
effects before editing. Give only the middle column. Check every interface
and a previous behavior. Use weight 10 unless specified.

| Edit | Request | Check |
| --- | --- | --- |
| 1 | Raise the express supplement to 10. | International express 55. |
| 2 | Add economy with a flat discount of 2. | Domestic economy 10.5, overnight rejected. |
| 3 | Add optional insurance costing 3, off by default. | Insured domestic standard 15.5. |
| 4 | Raise the international rate to 5. | International standard 50. |
| 5 | Make economy the default. | Omitted speed 10.5, explicit standard 12.5. |
| 6 | Rename economy to saver everywhere. Reject the old name. | Default 10.5, economy rejected. |
| 7 | Make insurance cost 4 internationally only, keeping 3 domestically. | Insured international saver 52. |
| 8 | Add a priority speed with a flat supplement of 6. | Domestic priority 18.5. |
| 9 | Restore standard as the default. | Omitted speed 12.5, explicit saver 10.5. |
| 10 | Waive express charges at weight 10 and above. | Domestic express 12.5 at 10 and 21.25 at 9. |

Run edits 1–2 on the first visit, then 3–5 and 6–10 after 24–48 hours.
Use ten minutes per block per arm. Rotate arm order on return. Time each
edit from reveal through verification. Mark unfinished work and blocked
later edits separately. At 2, 5 and 10 record elapsed and cumulative time,
failed attempts, passed checks, files opened, maintained lines and direct
dependencies in [scores.csv](scores.csv). Pause the build clock for a
separate reviewer to predict defaults, public fields and rejected values
from the change before running it. Record review time and confidence.

On separate original copies give a five-minute repair after each visit.
Privately replace the express flat addition with a per-unit addition on
visit one and the international rate with the domestic rate on return.
Give only the failing example and original price rule. Require a regression
check and a working unaffected case. Time diagnosis, edit and verification
separately. Use the [study reporting rules](README.md#fair-comparison-and-reporting).

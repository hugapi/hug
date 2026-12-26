# Private beta quote checks

The installed Linux launcher reported Hug `6258079f`, Studio `7859bf1f`
and protocol 28 before and after this exercise. The three starter files
matched [examples/quotes](../examples/quotes). I ran `start hug` from
disposable copies with a temporary home. The installed pair and the
owner’s projects stayed unchanged.

## Reproduce a wrong price

Review the Python and fixture first. Use fictional examples only.
These Bash commands copy the two files needed to run the checks.
The test commands import and execute trusted code.

```bash
beta="$HOME/Projects/hug-beta"
scratch=$(mktemp -d)
mkdir "$scratch/home" "$scratch/project"
cd "$scratch/project" || exit
cp "$beta/projects/quotes/"{file.py,file.quote_shipping.hug.json} .
export HOME="$scratch/home"
quote() { "$beta/start" hug test quote_shipping "$@"; }
"$beta/start" hug inspect quote_shipping --examples
quote
quote --interfaces
quote --interfaces --plan
```

Review the plan and copy its `revision` into `REV` below. Case 2 selects
International. Its HTTP adapter runs locally on a disposable copy.

```bash
REV=replace_with_reviewed_revision
reviewed_http() { quote --interfaces --case 2 --adapter http --review "$REV" --json; }
reviewed_http
sed -i 's/4\.50/5.00/' file.py
reviewed_http
quote --interfaces --plan
```

The first selected check passed. After the rate edit the previous revision
was refused with exit 2. Assign the newly reviewed revision to `REV` and
repeat `reviewed_http`. The assertion now fails with exit 1. The receipt
identifies the case, adapter, version and outcome without echoing values.

```bash
quote --example International --json
quote --example International --show-result --json
quote --interfaces
sed -i 's/5\.00/4.50/' file.py
quote --example International --show-result --json
quote --interfaces
```

| Observed check | Original | Rate changed | Restored |
| --- | --- | --- | --- |
| International expectation | 45 | 45 | 45 |
| Explicitly disclosed result | 45.0 | 50.0 | 45.0 |
| Declared interface checks | 10 passed | 7 passed, 3 failed | 10 passed |

Only case 2 failed, once each through Python, CLI and HTTP. The separate
malformed HTTP weight still produced the expected field error. The edited
revision was refused after restoration. Restoring identical bytes at the
same path restored the original revision.

## Check zero, failure and disclosure

All four named assertions initially passed. The default selected JSON
reported `observed.kind = "withheld"` even on the wrong price. On the
original sample, `quote --example Empty --show-result --json` returned
`0.0`. The same command with `Negative` reported an expected `ValueError`
without its message. That passing exception assertion differs from the
genuine price mismatch above. Inspection, help and function documentation
showed declared expectations.

I also selected `native` for case 2. The original plan refused this
undeclared adapter with exit 2. Adding `"native"` to only that case’s
adapter list in the disposable JSON invalidated the prior review. Using
a current revision at each step, the installed offscreen native adapter
passed, failed on 5.00 and passed on 4.50. This exercise did not drive a
physical desktop, browser or Studio window.

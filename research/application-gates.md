# Application release gates

Audit of core `7fd1c2fa` plus the protocol 23 refusal changes against
[HOPE 4ad5d04](https://github.com/hugapi/HOPE/tree/4ad5d040b866c6be3c486ad10b88fdcb096eb5a2/all).
The [roadmap](../ROADMAP.md) now covers local images,
template links, keyed table sections, refusal before effects and stale
receipts. Pair the editor and core artifacts before release. The seven
examples are useful local trials. Human usability, screen-reader behavior
and deployment time remain unmeasured here.

## Highest priorities

1. **Identify a changed audience (317, 309).** In the original rehearsal
   a disposable rename of `_email` to `email` exposed saved addresses
   through the board reader. The table looked identical. Source comparison
   exited 0 with an output disclaimer because the reader had no return
   annotation. The stock board kept addresses private. The
   [follow-up](board-exposure.md) now checks this exact change using a
   declared result, both JSON and HTML responses, and strict comparison.
   Keep reviewing actual responses for dynamic and unannotated readers.
2. **Close the recovery loop (307, 310, 311, 312, 316).** Repeat the
   [interruption exercise](interruptions.md) with the selected artifacts
   and [private proxy](../docs/proxy.md). Check both committed and
   uncommitted outcomes after restart. Verify stale sessions fail, a list
   retry never resubmits and a backup restores the ledger. Only an
   [explicit refusal](busy.md) promises the action declined before effects.
   Repeat the [manual accessibility checks](../docs/accessibility.md) at
   real 200% zoom, with CSS and scripts disabled, and with speech. Check
   error association, a single save announcement, long messages and typing
   during refresh. Exercise native error links on Safari given the
   [Linux WebKit finding](webkit-fragments.md).
3. **Prove an editable application survives the editor (325).** The
   [editor rehearsal](https://github.com/hugapi/hug/blob/0b2e6b4dba54ed1e5775a4c6838318b709f62f23/designer/research/acceptance/README.md)
   and [optional history](https://github.com/hugapi/hug/blob/0b2e6b4dba54ed1e5775a4c6838318b709f62f23/designer/docs/history.md)
   cover different tasks. Retained history for one creation does not prove
   arbitrary undo after restart. On one matching wheel pair, compose a
   guarded board, add a second form, change an edge with an unsent draft,
   then create a typed stub from a blank page. Implement, rename, repair,
   interrupt a grouped save with a dev server watching and reopen. Check
   no mixed revision ran, newer edits block undo, and restored Python
   still passes denial and success checks without the editor installed.
   Record unsupported edits and both hashes for each platform.

## Seven short routes through the product

| Demo | What to preserve | Next simplification or proof |
| --- | --- | --- |
| [Shipping](../examples/shipping/README.md) · 307, 311 | One ordinary function, both checkbox states and a keyboard correction | In one session add express and fix a broken annotation. Show which changes survive editing the page and which belong to the function. |
| [CSV](../examples/csv_tool/README.md) · 307, 311 | Pasted tabs, leading zeros, quoted newlines and an editable error | Lead with one paste task. Document the general converter's reversed defaults next to its command so crossing interfaces cannot silently change the dialect. |
| [PNG](../examples/image_tool/README.md) · 307 | Small native upload, new selection on correction, no automatic upload | Lead browser users to `hug ui upload_thumbnail`. Keep base64 as an explicit alternate. Decode bytes in a shared Python helper to avoid encoding the chosen file only to decode it again. |
| [Expenses](../examples/expenses/README.md) · 317 | Threshold, denial of self-approval, stale approval and account scope | Keep the policy visible. Separate the CLI ledger from the in-memory review fixture and the editor demo. Have the owner predict outcomes before revealing tests. |
| [Blog](../examples/blog/README.md) · 308, 311 | Shared template, escaped text, stylesheet and optional photo | Offer a wheel-first path via the [templates extra](../docs/installation.md). Rehearse the photo link and destination denial. A mounted file remains public even on a protected page. |
| [Board](../docs/2.-message-board.md) · 309, 310, 312, 316, 317 | Twenty plus one rows, restart, draft, focus and independent polling | The store already returns a Page. Return it directly and declare the result when projection is reviewable. Keep the tutorial's one-row shortcut distinct from the ten-row change trial. |
| [Tracker](../examples/issues/README.md) · 310, 317 | Two isolated accounts, per-operation checks and denied refresh | Put `python demo.py` first for a browser trial. The separate HTTP exercise has its own in-memory data and revocations end on restart. Never imply shared state or durable sign-in. |

## Owner walkthrough

Use the [solo kit](usability/owner.md). The owner is the sole human tester.
Start from a blank folder, installed wheel and quickstart. Local help and
editor completion are allowed. Record familiarity, copied answers and
assistance separately. The full manual includes solutions. Start an
unaided attempt before consulting it. Keep AI runs separate.

Use [cards](usability/cards.md) A–C in order. Record first quote, express
and correction, then the CLI and working home link. Five, five and ten
minutes are targets. Record friction and repeat the failed step after a
change. Run D in another blank folder. Separate setup, first post, full
checklist, later change and verification. Include persistence, two sessions,
failed list recovery and a deliberate private-field expansion. On return
run F through changes 2, 5 and 10 and a separate G repair. The solo ZIP
omits G and the [expense review](review/README.md). Prepare one repair
copy and one numbered review packet separately. Keep the answer key out
of view until predictions about reads, writes, denials and stale updates
are recorded. Missed authorization rules outweigh timing.

For the comparison, use equivalent assertions, track order, time, failed
attempts, dependencies and code owned. Separate repeat practice from first
exposure. The five-minute board and fifteen-minute deployed demonstration
are hypotheses. Record account, provider, build, publication, restart,
verification and teardown separately only on an authorized destination.
Local proxy work cannot establish deployment time or newcomer success.

## Repeat the automated sample

Linux x86-64, CPython 3.12, Playwright 1.66.1, Chromium, axe-core 4.10.3,
development wheel SHA-256
`506bd12fa2fc6017852d918c89129d4f77a12cbefc19166e663ae89c38ed6082`.
The first loop passed 84 tests. The second passed 30 with one WebKit-only
case skipped. Use an isolated installation with script and template extras,
Pillow and [browser setup](../browser_tests/README.md) including `HUG_AXE_JS`.

```sh
set -e
for suite in shipping_site utilities image_adapter expenses blog board board_integrity issues projection store website first_steps; do
    python -IB -m unittest discover -s tests -p "test_$suite.py"
done
for suite in shipping text_tools file_upload board board_storage accessibility tracker tracker_demo; do
    HUG_BROWSER=chromium python -IB -m unittest discover -s browser_tests -p "test_$suite.py"
done
```

Separate follow-up evidence covers [table sections](table-sections-runtime.md),
[protected resource edits](resource-edit/README.md) and [mounted images](../browser_tests/test_page_images.py).
Those checks span multiple development builds. This audit made no external
deployment, editor installation or human observation.

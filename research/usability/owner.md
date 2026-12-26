# Try hug 3 on your own

Start with the [quickstart](quickstart.md) and an empty directory. Use any
editor and your usual accessibility tools. Keep everything local and use
fictional data. You can stop after any step. No account or telemetry.

1. Open [card A](cards.md#a--first-quote). Start with the desktop form
   using `hug ui calculate_shipping`. Without Qt or a display, use
   `hug ui --web calculate_shipping`. Note where you first paused.
2. Try [B](cards.md#b--change-and-recover). Did the correction tell you
   what to change? The form offers only valid speeds. Submit a blank
   weight instead, then try the unsupported speed when you add the CLI
   in [C](cards.md#c--make-it-reachable).
3. On a separate pass try [the board](cards.md#d--community-board).
   Predict which data leaves storage. For a file named `board.py`, run
   `hug ui board.py` in two terminals in the same directory, or use
   `hug ui --web board.py` and open the printed address in two browser
   sessions. Post in one while a draft is open in the other. Change
   the page size and try again.
4. On a return visit, try an [expense review](../review/README.md).
   Predict the authorization, stale update and disclosure outcomes before
   checking them. Trace any surprise to the line you expected to control it.

A useful report is as short as “I tried …, expected …, saw …”.
If timing, separate setup, first result, correction and later change.
Mention anything you copied or remembered. Use the full manual whenever
helpful and say where you needed it. No forms or recordings required.

The owner is the only human tester. Keep observations separate from
automated replays. No inference about first-time users follows from this run.

## Build the offline walkthrough

From the repository root, use a matching development wheel and a new
destination. The archive includes the wheel, a blank project, the
quickstart and standalone cards A–D and F. The expense review uses the
separate fixture above. The kit includes the base wheel. Supply the two
Qt wheels separately for a desktop run.

```sh
python -IB research/usability/solo.py wheelhouse/hug-*.whl walkthrough.zip
```

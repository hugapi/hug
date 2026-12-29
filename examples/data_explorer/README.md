# Ceramics market

Which mugs sold best, and what would a $2 discount have cost? Explore the
six fictional sales in a fresh copy of this folder. Use a matching Hug 3
development wheel and the Flutter wheel for the graphical hosts. The
ledger uses Python's standard CSV reader. Run one command from this folder.

```sh
hug ui explorer.py:report
hug web explorer.py:report
hug tui explorer.py:report
```

## Explore a selection

1. Choose **Build report**. The six lines total 34 units and $599. The
   Cedar mug leads with 11 × $14 = $154. Text columns show `str` and whole
   numbers show `int`. Sales are units times the displayed price.
2. In Flutter, **Load example → Market** fills a draft. Or enter **6** for
   **Minimum units sold** and choose **Revenue** for **Columns**. Build
   again for three rows, $388 total and $129.33 per line.
3. Enter **mug** in **Item contains**. Try **-20** for **Change per unit
   ($)** and build. The negative price is refused. Use **-2** instead,
   turn on **Reverse order** and rebuild. At unchanged volume, the two
   rows are Linden $80 and Cedar $132. The new total is $212.
4. To keep those rows, select **Save selection.csv beside the app** and
   build once. Check the new file for just studio, item and sales. A second
   attempt refuses to overwrite it. Turn Save off before the next build.
5. Return the change to **0** and choose **Stock**. The 19 mugs generated
   $250 at original prices. The simulated discount cost $38. The ledger
   never changes. Clear the search and lower the minimum to see more rows.

In the terminal, Tab moves between fields, Enter edits or activates,
Ctrl+U clears text, End reveals the last rows and q exits. The first
20 matching rows appear in the preview. Totals, export and replay use
**all matches**. Terminal Find on page only searches the preview.
**Details** includes every field and **Prices** pairs studio and item
with the adjusted price. Sort numbers high to low or items A–Z, then
use Reverse order for the opposite direction.

## Choose another ledger

For another fictional ledger use `hug ui explorer.py:open_csv`,
`hug web explorer.py:open_csv` or `hug tui explorer.py:open_csv`. The
sample report always reads its own sales.csv. The file form accepts
one UTF-8 CSV up to 24,000 bytes. Save this example as chosen.csv.

```csv
studio,item,units,price
Ash,"Blue, bowl",7,18
Fir,Mug,3,12
```

Choose the file and build for two rows, ten units and $162. A malformed
file prompts a correction. Choose the file again for each submission.
Enter **Ash** for Studio to see the $126 bowl sale. For Python replay,
save the printed code as replay.py next to explorer.py and run
`python replay.py chosen.csv`. The recipe reads the local copy you name.
Only use trusted fictional inputs, including when opening a CSV in a
spreadsheet. Save writes exactly the selected cells.

### Choose and order the columns yourself

On the file form, **Columns** accepts a preset or a comma-separated list.
Try `sales,item,units` with chosen.csv. The table and its caption show
`sales (int)`, `item (str)` and `units (int)` in that order. The first row
is 126, “Blue, bowl”, 7. Sort by price or filter by studio even if you
leave those columns out. The totals still cover all matching sales.

Use each name once. Try `item,item` and correct it to `item,sales`.
Reselect the file and turn on Save to export only those two columns.
Open selection.csv in a text editor to check the quoted comma. Move
the export aside before trying another save. To test a file correction,
change the first price to `18.50`. The error should identify line 2
and price. Restore `18`, reselect the file and build again.

### Add a packing cost in your own copy

Suppose each piece costs $1 to pack. In explorer.py, append `"net"` to
the **Details** tuple in `VIEWS`. Inside `analyze`, add
`"net": units * (price - 1),` below `"sales": units * price,`.
Reopen the file form and enter `item,sales,net`. With chosen.csv at
the original prices, the bowl brings in $119 after packing and the mug
$33. The sales summary stays at $162 before packing. Replay with the
edited explorer.py alongside the script. Run the Market and Negative
checks below to verify the original report cases still work.

## Work with the records directly

The `selection` operation accepts CSV lines without a header and returns
a dictionary with `rows` and `summary`. This works without sales.csv.
Use one `--lines` option per record. The two rows below return $80
followed by $132. The summary includes 19 units and $212 in sales.

```sh
hug run explorer.py:selection --lines 'Cedar,Mug,11,14' --lines 'Linden,Mug,8,12' --columns Revenue --adjustment -2 --reverse
hug test explorer.py:selection --interfaces --plan
hug test explorer.py:selection --interfaces --json
```

The seven-adapter check requires the Flutter and MCP extras. It compares
the same public data in Python, CLI, HTTP, MCP and three interactive
sessions. The session checks run without painting a window.

The report and file forms always return text for compatibility. They
also call the experimental `hug.preview_table` with just the public
columns to show a table beside a short caption in local Flutter and
terminal forms. The HTML form (`hug web --html explorer.py:report`) and
CLI keep the text version. Preview availability leaves the returned
value unchanged.

## Replay and check

```sh
hug run explorer.py:report --minimum 6 --columns Revenue
hug run explorer.py:report --item mug --adjustment -2 --reverse --columns Revenue
hug run explorer.py:report --studio Cedar --order item --columns Stock --export
hug test explorer.py:report --example Market
hug test explorer.py:report --example Negative
```

Move any earlier selection.csv before the export command. It creates
a new CSV with item and units only. Run the Python printed below a
result beside explorer.py to read the same selection without writing
a file. For example, the original four-argument recipe still works.

```python
from explorer import select

rows, sales = select("All", 6, "sales", "Revenue")
assert [row["sales"] for row in rows] == [154, 138, 96]
assert sales == 388
```

To try a late delivery, append `Cedar,Cup,10,7` on a new line of
sales.csv. The first command now shows four lines totaling $458.
Remove that line to restore the Market check. Keep the supplied header
and use one to nine digits for both units and whole-dollar price.

## Share the example

```sh
hug docs . --examples --build site
hug build explorer.py:report --include sales.csv --include README.md --include explorer.selection.hug.json --capability 'Create selection.csv on request' --output market.hug
hug install market.hug --inspect
```

Review the source and ledger before sending `market.hug`. The recipient
needs a matching Hug environment. Keep it in place after installation.
Inspect the bundle before unpacking into a new directory.

```sh
hug install market.hug --inspect
hug install market.hug --to Market
./Market/launch run --minimum 6 --columns Revenue
```

For a **movable Linux folder**, follow the runtime, review and licensing
steps in the checkout’s `examples/household_clock/README.md`.
Build into a fresh directory and send it whole before first use.

```sh
hug build explorer.py:report --include sales.csv --include README.md \
  --include explorer.selection.hug.json --capability 'Create selection.csv on request' \
  --standalone --runtime "$RUNTIME" --wheel "$CORE" --wheel "$FLUTTER" --output Market
```

Run the same launch command above for three lines totaling $388. Try
the late delivery edit in `Market/app/sales.csv` for the movable folder
or `Market/sales.csv` for the source install. Run again for $458.

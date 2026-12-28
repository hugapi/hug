# Three tools to keep and change

Use a trusted Hug 3 development wheel. For the full walkthrough install
its app and MCP extras, plus Babel 2.19.0, in the same Python environment.
Use fresh folders and fictional records. Running an app or its examples
executes Python with your account’s access.

From the repository root, make working copies. Keep this shell open.

```sh
repo=$PWD
work=$(mktemp -d)
cp -R examples/csv_tool examples/price_labels "$work/"
mkdir "$work/journal" "$work/draft"
cp examples/linked_journal/file.py "$work/journal/"
```

## Check a supplier spreadsheet

Follow the [paste and repair exercise](../examples/csv_tool/README.md)
or enter `039;"Pine, Ltd."` into **Text** in each of the following forms.
In the terminal, Tab to Text and press Enter to start editing.
Choose semicolon input and comma output. Submit, check
`039,"Pine, Ltd."` and close each client before continuing.

```sh
cd "$work/csv_tool"
hug tui convert_csv
hug ui convert_csv
hug web convert_csv
```

The [plain converter](../examples/csv_tool/file.py) uses Python’s CSV
reader and writer. [The report](../examples/csv_tool/report.py) groups
the paste and options in an Export dataclass. Count records while reading
so quoted line breaks and final blank records are handled correctly.
Change the header default as shown in the paste exercise and rerun it.

```sh
hug test convert_csv
hug inspect convert_csv --examples
hug test convert_csv --interfaces --plan
hug test convert_csv --interfaces
```

The two doctests run separately. The editable Roster case runs through
Python, CLI, HTTP, terminal, both Flutter sessions and MCP over stdio.
These are [programmatic checks](fixtures.md). To offer just this operation
to a [local client](mcp.md), use `hug mcp file.py:convert_csv --preview`
and review the selection before configuring the client with the absolute
file target and no preview flag. Never paste confidential sheets into a
client or assume conversion neutralizes spreadsheet formulas.

## Finish a workshop entry

```sh
cd "$work/journal"
hug web file.py
```

Follow the [visit and correction steps](../examples/linked_journal/README.md).
Try the narrow layout, then reopen the same folder on the desktop.
The [source](../examples/linked_journal/file.py) stores IDs so renaming an
activity changes the history label. A note correction updates one event
using its own revision. The **No note** filter is applied before paging.

For a second location, close every client and add
`location: str = "Studio"` immediately below the note field in Event.
Inspect the plan before writing.

```sh
python -B -c 'import file; print(file.events.plan_migration())'
```

Expect just location and the number of visits already recorded.
If either differs, check the folder and edit before proceeding.
Choose an unused backup name, then migrate this local copy once.

```sh
python -B -c 'import file; file.events.migrate(backup="before.db")'
python -B -c 'import file; print([(r.id, r.record.location) for r in file.events.snapshots().items])'
hug web file.py
```

Old visits should report Studio and retain names and notes. This step
adds storage only. To display it, add `"location": row.record.location`
to the recent projection and `"location"` to the table columns.
Keep [replica experiments](linked-journal.md) separate from this local migration.

## Make printable market labels from Babel

Start outside the finished application. Browse the installed module and
look for format_currency. Inspect the full union annotations, especially
number and locale, before deciding which inputs to expose.

```sh
cd "$work/draft"
hug library babel.numbers
hug inspect babel.numbers.format_currency
hug run babel.numbers.format_currency --trust-library 1234.50 EUR --locale de_DE
hug adapt babel.numbers.format_currency --preview
hug adapt babel.numbers.format_currency --output labels.py
hug run labels.py:format_currency 1234.50 EUR --locale de_DE
```

Both trusted runs should print **1.234,50 €**. Compare the draft with
[the edited function](../examples/price_labels/labels.py). The stall needs
three currencies and three print formats. It accepts decimal text, refuses
fractional cents and passes a Decimal to Babel. Keeping locale explicit
makes the result independent of the host’s language. The
[display settings](../examples/price_labels/labels.hug.toml) label the
fields and explain the difference between printing and exchange.

To recreate the first assertion, replace the draft with the edited Python
file only. Run `hug example labels.py:price_label`, name it Stall, enter
`"12.50"`, press Enter twice for defaults and expect `"$12.50"`.
Review each prompt before RUN, APPROVE and SAVE. Compare with the
[finished cases](../examples/price_labels/labels.price_label.examples.json).

Use the complete working copy for the following Linux handoff.

```sh
cd "$work/price_labels"
hug test labels.py:price_label --example Stall
hug test labels.py:price_label --example Berlin
hug build labels.py:price_label --include README.md --output tags.hug
hug install tags.hug --inspect
hug install tags.hug --to ../Tags
../Tags/launch run 12.50
../Tags/launch web
```

Read all four files before launching. The recipient needs Hug and Babel.
The archive includes editable source and examples. It installs no dependencies.
Try EUR and de_DE with 12,50. Correct it to 12.50 and check **12,50 €**.
Follow the [CAD extension](../examples/price_labels/README.md) in the
unpacked directory and rerun both cases before building a new archive.

## Repeat the checks

From the repository root, run
`python -IB -m unittest discover -s tests -p test_reference_apps.py`.
The installed-wheel checks include the structured export, semantic HTML
requests, stale writes, backup and migration, and the Linux bundle with
Babel. The CSV interface suite above requires its own invocation.
For the rendered Linux and Chromium CSV journey, see
[shipping rehearsal](shipping-journey.md). A passing session test alone
does not establish visual layout or keyboard usability.

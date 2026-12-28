# Market price labels

Use a trusted Hug 3 environment with Babel (tested with 2.19.0).
From this directory, try `hug ui price_label` or `hug web price_label`.
For an unpacked Linux bundle use `./launch ui` or `./launch web`.

Type 12.50 to print $12.50. For a German euro tag choose EUR and de_DE.
Copy the result, including the space before €. A comma in the input?
Replace it with a decimal point and try again. Enter the price already
in the selected currency. No rates are fetched. The tool accepts zero
through 999999999.99 and never rounds away extra digits.

To offer Canadian dollars, add "CAD" to the currency Literal in labels.py.
Run `hug test labels.py:price_label --example Stall` and try
`hug run labels.py:price_label 12.50 --currency CAD`. Expect CA$12.50
with the default US number format. Rebuild before sharing edits.

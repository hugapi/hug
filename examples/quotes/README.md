# One shipping quote, four examples

Start in this directory with Hug 3 installed. The four decorators on
`quote_shipping` describe a domestic parcel, an international one, a parcel
with no weight and an invalid negative weight. The expected amounts are
independent of the calculation.

Read the cases without running the file.

```sh
hug inspect quote_shipping --examples
hug docs quote_shipping
```

After reviewing the Python, try either `hug ui quote_shipping` or
`hug web quote_shipping`. Load **International**. Check that the weight
is 10 and the box is checked. Submit to calculate 45. Try **Domestic**
for 12.5. The expected price is a test assertion, never a saved live quote.

In Flutter, **Load example** fills the form without submitting. If you have
edited an input, choose **Keep draft** to cancel or **Replace draft** to
load the case. Loading **Empty** clears the last result, sets the weight
to 0 and restores the default domestic setting. Submit to calculate 0.
Open the function directly for this exercise. A module selected through
the project browser omits examples because its review excludes companion
files.

Run the checks on your machine.

```sh
hug run quote_shipping --help
hug test quote_shipping
hug test quote_shipping --example Negative
hug test quote_shipping --interfaces
```

The interface fixture refers to examples by name. Three prices are
checked through Python, the CLI and HTTP. A separate malformed request
checks the HTTP field error. Negative weight is a Python exception case.
This fixture selects Python, CLI and HTTP. To include either interface, add
`"browser"` or `"native"` to a named case on a prepared machine.

In a disposable copy, change the international rate from 4.50 to 5.00.
Run the tests again. The unrelated scenarios still pass and International
fails on all three selected adapters. Restore the rate. Then try
`hug design quote_shipping` or `hug design --web quote_shipping` with
the matching hug studio installed. The four Python examples stay in the
source file.

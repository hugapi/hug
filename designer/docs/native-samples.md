# Preview a long result

Open the [shipping example](native.md) in the native editor. Select
**Result** in Layers, then type a line of plain text in **Sample output**
under Properties. Try a long delivery estimate with a few columns of
numbers.

```text
Ground delivery    Zone A    12 packages at 11 pounds each    Shipping $80.00    Handling $6.50    Total $86.50
```

Narrow the canvas until the estimate wraps. Under **Line wrapping**, compare
**Keep lines together** with **Always wrap**. The first keeps each line
intact, so part of the estimate may extend beyond the preview. The second
fits text to the available width. Both preserve the line breaks you enter.
**Wrap by default** removes the explicit wrapping choice.

In a narrow window use Alt+1 for Layers, Alt+3 for Properties and Alt+2
for Canvas. Press Enter in the sample to start another line or Tab to leave
the field. Clear it to restore “Example result.”

## What gets saved

Changing the sample alone leaves **Review changes** disabled. Switching
layers, undoing a presentation change or saving the form keeps the sample
in this window. Reloading the form, including an automatic reload from disk,
opening another target or closing the editor clears it.

Change the result label, hint or wrapping to review a real presentation
change. The sample stays out of the review and the `.hug.toml` file.
The preview treats markup as plain text and never calls the function.
Use the sample to check layout. Actual values and formatting come from
the running application. Forms embedded in pages show “No results loaded”
and have no sample editor.

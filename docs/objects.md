# Keep a Python result and use it again

Make an image, keep the original, then resize a copy. Hug remembers the two
Python objects while the explorer is open. The saved program runs with
ordinary Python and Pillow.

## Set up a private workshop

Use a new directory. On Linux, put the matching Core and Flutter wheels
and a Pillow wheel for your interpreter in a local wheelhouse. For the
optional editor and interface tests, include Studio and the MCP SDK with
its dependencies. See [installation](installation.md) for individual extras.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --find-links=wheelhouse --only-binary=:all: "hug[app,studio,mcp]==3.0.0a2" Pillow
python -m pip check
mkdir workshop
cd workshop
hug run math.sqrt 144
hug inspect PIL.Image.new --types
hug ui PIL.Image.new
```

Expect 12.0 for the first call. Inspect the selected installation before
trusting it. A package can execute code when imported. A call can access
files, services and credentials available to this account. The separate
worker lets you stop work and discard objects. It has the same account
permissions as its parent. Use fictional inputs and trusted packages.

## Follow one image

1. Enter `RGB` for mode and `[640, 480]` for size. Expand **More options**
   and enter `blue` for color. Leave out the quotes around text.
   Choose **Open inputs in Objects**. Check the selected module and inputs.
2. Choose **Review and run**, then **Run once**. Check the blue preview,
   its dimensions and its mode. The result has a name in the session.
3. Select **resize** under the image. Enter `[160, 120]` for size.
   Leave the other fields unset and approve the call. The second result
   is a smaller image. Select the first result to see the original again.
4. Select the smaller image and choose **convert**. Enter `L` for mode
   and run once. Check the new grayscale image. To pass a retained image
   into another call, use the layers button beside an input. A type hint
   helps narrow the choices. The library can still reject the value.
5. Choose **Export Python** and read the calls. Enter `thumbnail.py` in
   **Python filename** before choosing **Save Python**. The file goes in
   the launch folder. Choose a new name if the file already exists.
6. Open the file in an editor. With the automatic result names, add
   `print(result_1.size, result_2.size, result_3.mode)` at the end. Run
   `python -I thumbnail.py`. Expect `(640, 480) (160, 120) L`.
   Change the resize input to `[80, 120]` and run it again. The first
   image stays the same size and the second now measures 80 × 120.

To see a data workflow, install pandas in the same environment. Start
`hug ui pandas.DataFrame` with `[{"units":2},{"units":3}]` as data.
Use Objects and choose **sum**. The units column totals 5. Sorting or
filtering the preview changes the display only. Use a method to change
the data used in subsequent calls. Table search and ordering consider
up to 1,000 rows of displayed cells. Wide columns and long cells can be
clipped. Previewing a generator leaves it untouched until you take items.

## From a JSON document to a column average

Open **Objects** in a fresh graphical explorer with pandas installed.
Review each operation, then use **Run once**. Keep the automatic names.

1. Enter `json.loads` under **Module and callable** and choose **Load inputs**.
   Paste this into **s** and run it.

   ```json
   {"rows":[{"item":"apples","units":4},{"item":"pears","units":6}]}
   ```

2. On the dictionary, choose **Select item**. Keep the original object
   in **a** and enter `rows` in **b**. Run to keep the two records as a list.
3. Load `pandas.DataFrame`. Beside **data**, choose **Use an object for data**
   and select **result_2 · list**. Run and check both rows in the table.
4. Choose **Select item** again, enter `units` in **b** and run. The result
   is a Series. In **Find a method**, type `mean`, choose **mean** and run
   with the defaults. You should see `5.0`.
5. Choose **Export Python** and save as `market.py`. Append
   `print(result_5)` to the file. Run `python -I market.py` from the launch
   directory. Change the number of pears from 6 to 10 and rerun for `7.0`.

A bound value goes to Python unchanged. If a simple declared type differs
from the object you picked, check the hint before running. For example, a
list of records is useful as DataFrame input, while `json.loads` expects
text or bytes. Remove the binding to return to the literal input. These
hints do not check the contents of collections or enforce annotations.

## Color a fractal postcard

Start a fresh `hug ui PIL.Image.new` or `hug web PIL.Image.new` session.
Choose **Objects**. In **Module and callable**, enter
`PIL.Image.effect_mandelbrot` and choose **Load inputs**. Use these values.

| Input | Value |
| --- | --- |
| size | `[600, 400]` |
| extent | `[-2, -1, 1, 1]` |
| quality | `48` |

Review the call and run once. The grayscale image is still in Python.
Keep it there while you apply a palette.

1. Enter `PIL.ImageOps.colorize` and load inputs. Use the layers button
   beside **image** to select `result_1`. Check for `image = result_1`.
2. Enter `#141535` for **black** and `#ffda82` for **white**. Under
   **More inputs**, add `#ce3869` for **mid** and `40` for **midpoint**.
   Review and run once. You should see a dark center and a coral rim.
3. Select **crop** on the color result and use `[100, 50, 400, 350]`
   for **box**. Run once. The 300 × 300 crop is a third object.
   Select the first object to compare it with the grayscale original.
4. Export the Python as `postcard.py`. Try a different mid color in the
   saved program. To keep a PNG, add `result_3.save("postcard.png")`
   only after checking the name is free. Running that line again can
   overwrite the earlier file.

## Inspect the visible data

Use **View preview data** (the braces icon beside the result type) to
review the displayed values as JSON. **Copy preview** copies that snapshot
without running Python again. A table includes just the selected columns
and the current page of formatted cells. The offset starts at zero.
The snapshot can contain private values. Check it before sharing.
It omits session tokens and encoded images. Use **Export Python** to
reproduce the underlying data with the original Python types.

## Turn several calls into a function

In the graphical workspace, pause after resizing the image. Choose
**Save as function** (the function icon on a small screen). Name it
`resize_sample`. Keep the resized result and choose **Image mode, size and
first pixel**. Under Inputs, find the resize value with default 160 and
type `width`. Leave the other inputs blank. Choose **Preview function**.
Check that the function uses `width` in the resize call and returns a list. A color pixel becomes a list of channels. Grayscale keeps its integer.
Choose **Save function** to create `app.py` in the launch folder.

```sh
hug inspect app.py:resize_sample --types
hug run app.py:resize_sample --width 17
hug ui app.py:resize_sample
hug design app.py:resize_sample
```

The modified width should produce a 17 by 120 image. Selecting the original
Python value instead gives Python callers the live image. Inspect the
returned data before sharing it through a service. A conversion can execute
code or expose fields, and a format intended for a different type can fail.

For a numeric result from a scientific library, choose **Finite float**
for a real measurement such as a mean, or **Exact integer** for a whole
count. These options convert the result on each run. Float conversion
can round large values and rejects infinity and NaN. Integer conversion
requires an integral value and never truncates a fraction. Both reject
booleans and complex numbers. Conversion can run library code. Keep
**Original Python value** when the caller needs the library's own type.

The editor offers the first 100 eligible strings, numbers and booleans, including
values inside a list or dictionary. Name up to 32 to make them optional
parameters. For long text such as a JSON document, name the input and
choose **Require named inputs**. The list shows its character count.
Identical values at different positions are separate choices.

To omit the recorded defaults, choose **Require named inputs**. In the
terminal, name at least one value and choose **Preview without defaults**
at the end of the list. For example, with only `width` named, the function
now requires `width: int`. Call it as `resize_sample(17)`. Add an example
after saving, using new values you can share.

This choice removes just the named occurrences from the saved function.
A second copy of the same text in a fixed argument remains visible. Check
the whole preview before saving. The live history and **Export Python**
still contain the original inputs. Keep secrets out of the session.

Every call repeats the steps in the preview in order, even when returning an
earlier object. A later mutation can affect that object. **Effects unknown**
marks calls whose side effects Hug cannot predict.

If a property read or file write introduced a replay stop, choose **Save as
function** and **Use earlier steps**. This leaves out the first guarded
operation and everything after it. Check the omission comment in the preview.
For example, after resizing an image and reading its width, keep the resize
and choose **Public field** with `width` to return the width explicitly.
Reading that field can run code each time the function runs. To keep the
whole sequence, use **Export Python** and review its stops instead.

For an example that completes a coroutine before calling a method, see
[Async workflows](async-workflows.md).

## Check a saved function

To test a scalar result in the graphical workspace, construct
`datetime.date(2024, 2, 29)`, then call `isoformat()`. Save as function
with the name `leap_day`, the last result, **Original Python value** and
`year` for the first date input. Select **Add a public example**. Type
`"2024-02-29"` including the quotes. The expected value is yours to
supply. Hug does not run the history again or copy the preview into the test.

Check the proposed `@hug.example(year=2024).returns("2024-02-29")` and
save to a new `calendar_demo.py`. Review imports and effects before testing.
Each adapter can execute the function independently.

```sh
hug test calendar_demo.py:leap_day --interfaces --examples all --plan
hug test calendar_demo.py:leap_day --interfaces --examples all
hug run calendar_demo.py:leap_day --year 2028
```

The override should return `2028-02-29`. An example adds a dependency on
Hug and makes the chosen defaults and expected result public. Leave it off
for a plain function. For bytes, choose hexadecimal, UTF-8 or ASCII
explicitly. Decoding can fail on incompatible bytes. To check a list such
as the image summary, [author a structured case](example-authoring.md)
after saving with `hug example app.py:resize_sample --ui`.

## Switch hosts

Use `hug web PIL.Image.new` for a private browser session on this machine.
Keep its link private. Each launch starts a separate session. Opening a
second tab on the same link does not create a new interpreter.

Use `hug tui PIL.Image.new` for a terminal. Press **w** from a form.
In Objects, **f** edits parameters, **r** reviews a call, **m** chooses a
method, **i** selects a retained result and **b** binds an object to a
parameter. Press **s** to select a key, column or index from a supported
result. Enter a JSON string such as `"units"` or an integer such as `0`
and review the selection. Use **n** to name the next result. **h** shows history,
**p** reviews Python and **e** exports it. Press **u** to save a function.
Choose a return value and format, name any inputs, then pick **Preview
function**. Review the code before choosing a filename. **d** releases one binding,
**t** revokes approvals and **x** resets the workspace. Press Esc during
a busy call to stop the worker. This clears its objects and grants.

## Know what survives

A second name can refer to the same mutable object. Releasing one name
leaves the other alive. Reading a property can execute code and requires
a deliberate action. An approval for one callable does not approve other
methods. Resetting or stopping cannot undo a file write or network call.
After a failure that might have changed state, choose **Export Python**
and review **Export before failure**. This keeps only the earlier steps.
The script names the omitted operation and counts later steps. You can
keep exploring the live objects. Reset and repeat the corrected sequence
if you need the entire program. **Save as function** offers the same
choice of earlier steps. If a replay stop comes first, the function ends
before that stop. A failed operation known to leave inputs unchanged, such as
changing a leap day to an invalid year on a plain date, lets you correct
the year and keep the successful steps.

If the worker times out or exits unexpectedly, all live references and
approvals expire. When a completed draft fits in memory, choose **Export
Python** and **Export before failure**. Hug keeps only
the earlier script in the open workspace. It never retries the interrupted
action. Check for side effects and changed dependencies before running
the script yourself. You can approve a new call without resetting.
The next successful call replaces the recovery copy. **Stop**, **Reset**
and closing the session discard it.

The exported file lists the observed interpreter and external distributions
when available. Check dependencies, paths and values before sharing it.
External resources, time and randomness can change a result. Some calls
include a stop before a potentially consequential operation. Remove that
stop only after reviewing the destination and effects. For example,
launching a process with `os.spawnv`, `pty.spawn` or
`asyncio.create_subprocess_exec`, or executing a file with
`runpy.run_path`, requires fresh approval on each call. The export stops
before repeating such an action. This check covers known operations.
Other calls can have effects too. Never put secrets in a recorded workflow.

## Own the next version

For a reusable function, go back to the library form and choose **Adapt as
Python**. Select inputs and defaults, review a conversion, add a public
example and inspect the proposed code. An image can become dimensions,
mode or a sample with size and one pixel. A DataFrame can become records
or columns. These choices change what a future caller receives.

```sh
hug adapt PIL.Image.new --result image --preview
hug adapt PIL.Image.new --result image
hug run PIL_Image_new.py:new RGB '[2,3]' --color blue
hug design PIL_Image_new.py:new
```

The source remains editable. Use [example authoring](example-authoring.md)
to save known inputs and an independently chosen expectation. Review
changes with [hug review](change-review.md) before sharing. A local object
session grants no permission to expose a method over HTTP or MCP. Wrap a
specific operation and return plain public data.

For a complete interface exercise, use a copy of the bundled
`examples/postcards` project. Inspect `cards.py`, then run
`hug test cards.py:proof --interfaces --plan`. After reviewing it, run
`hug test cards.py:proof --interfaces --json`. These checks exercise
adapters. Open the real applications to assess layout and keyboard use.
For sharing, start with the [application walkthroughs](real-applications.md)
and the offline recipe in `examples/household_clock/README.md`.

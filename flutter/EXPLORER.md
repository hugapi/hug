# Explore Python from Flutter

Install the [matching core and Flutter wheels](../packaging/flutter.md) in
a fresh environment. From an empty folder run one of these commands.

```sh
hug ui stdlib
hug web --no-open stdlib
hug ui calendar
hug web math.sqrt
```

Choose **Try math.sqrt** to open a form with `144` already entered.
On a narrow screen open **Try an example** first. Edit the number or
choose **Run** to see `12.0`. Opening an example only reads the declaration
and fills the form. **Modules** clears the draft and returns to the list.

To find the same call by keyboard, search for `math`, press Enter, then
search for `sqrt` and press Enter again. Enter `144` in
`x` and press Ctrl+Enter. Try `-1`, check the error and
correct the same field. Enter in a search box opens the first match.
Tab moves through the controls. Ctrl+F selects the current search text
when the search box is visible. **Runnable only** filters the module's
symbols to those with an enabled form. It resets on module change.
A runnable form still needs compatible inputs and may fail at runtime.
Back or Escape moves up a level.

The left column lists top-level modules first. Folder buttons open
submodules. A search includes nested names. On wider screens, the opening
view offers filters over the whole inventory, including unavailable entries,
and the last five modules viewed in this window. **Recently run** reopens one
of the last five successful selections with a fresh form. On smaller
screens use the history icon on the module list. History stores names
only and disappears when you close the window. Narrow screens show one
step at a time. **About** opens module documentation there.

## Read before running

Inspect a symbol's signature, declaration source, documentation and module
origin. Some compiled functions have a stub signature and no documentation.
Expand **Python signature** to read the declaration. When available, the
explorer also shows the defining module, resolved types, alias sources,
structure fields and enum members. These details describe Python types.
They do not convert JSON into class instances.

Alternative signatures describe overloads. The form uses the selected
declaration. A read-only entry explains why it cannot run. Availability in
the catalog does not guarantee the module will load on this machine.
For some read-only declarations, copy the suggested `hug adapt` command
to [preview a wrapper](../docs/adapt.md) in an empty directory. Preview
may identify further changes needed before you can use that function.

Try `statistics.mean` with `[10,20,30]`, `textwrap.fill` with text and a
width, or `json.loads` with `{"items":[1,2]}`. Leave an optional field
blank to use its Python default. Use **More options** for longer forms.
For `pathlib.PurePath`, enter a JSON array such as `["one","two"]` for
the positional arguments. The braces button checks JSON syntax locally
and checks the outer array or object for variadic inputs. It leaves the
original text untouched. Python checks argument compatibility during Run.
If Python names a field in a conversion error, edit that field and retry.

Select `datetime.date`, enter the year, month and day and choose **Run**.
Open **Explore date** and choose `date.isoformat`. This menu lists
runnable methods and properties, with a way back to the constructor.
For another example, open **Try collections.Counter**, run it and choose
`Counter.most_common` from **Explore Counter**. Review the visible `new.`
fields copied from the constructor. Run creates a fresh instance for the
method. You can also switch from a constructor to a property such as
`PurePath.suffix` and back. Check the visible constructor values each
time. The ordinary Run button keeps no object across calls. A truncated
result is labeled.
**Inspect result** expands lists and mappings by index or key. The full
display supplied by Python remains below it, including large integers.

## Open the launcher

In an empty folder, `hug ui` and `hug web` open the standard library.
In a project they keep the ordinary project launch. Use `hug ui stdlib`
or `hug web stdlib` there to open the explorer explicitly. A target such
as `hug ui math.sqrt` still goes straight to the form.

Choose **Launcher** (the grid icon on phones, or Alt+L) from any explorer
module. **Examples** fills an editable form. **Recent functions** reopens
a blank form for one of the last five successful calls in this catalog.
Neither runs a function. **Documentation** includes offline launch help.

Press **Ctrl+F** in Launcher to search **Current project and saved apps**.
Typing filters the first level of the launch folder. Refine the search if
more than 30 names match. Press **Enter** to search functions in visible
modules and nested packages. Press **Enter** again to preview the first
match. **Esc** returns to the results. The preview shows the signature,
input details, documentation and public example inputs when available.
Review the source and imports before using a suggested command. Copying
rechecks the preview and never runs the command.

To try saving, open **New project**, review the starter and choose
**Save starter** in a folder without `hello_hug.py`. The starter never
replaces an existing file. Choose **Review greet** when it appears.
Reopen Launcher and find **hello_hug.greet** under **Recently saved
functions**. This list also includes functions saved through Adapt and
Objects. **Recent projects** lists apps you reviewed or saved.

Both lists keep up to five names each and show only modules still visible
to the project picker. Reopening reads the current declaration. Saved
function names belong to the local explorer session, including tabs
sharing its link. No history or arguments are written to disk by the
launcher. Exported Python can include fixed inputs and defaults.
After restarting, search the project again. For another folder,
start Hug there.

### Reopen from the terminal

In the same folder, run `hug tui stdlib`, press **F5** and choose
**Current project and saves**. Press **/**, enter `greet` and select
**hello_hug.greet**. Use **PgDn** to read the full commands and **Esc**
to return. Use **F5** inside the picker to refresh after editing a file.
If you trust the starter, `hug tui hello_hug.py:greet` opens its form
directly. Bare `hug tui` keeps the project default. For a nested package such as `shop`,
follow the suggested `hug tui --project-browser . --package shop` command
to review the module and its imports before deciding whether to open it.

After saving a function in terminal **Objects**, press **F5** there and
**Enter** to review the newest visible save. Recent names stay in that
terminal session. **Esc** returns to the picker, then to the live objects.
Back in the library, choose **F5** then **Examples** to open an editable
form such as **math.sqrt** with `144` filled in. Press **r** to run it.
**F5** then **Documentation** shows how to open the offline manual.

## Work with live objects

From **Launcher**, choose **Installed packages** to search installed packages
by distribution or import name. For example, search for Pillow and open
PIL. Selecting a package reads its static catalog. Switching libraries
clears the catalog history and leaves live objects in the same local session.

For a direct trial, install Pillow alongside the matched wheels and start
in an empty folder with `hug ui PIL.Image.new` or `hug web PIL.Image.new`.
Choose **Objects** (the layers icon on narrow screens). This opens a
separate, trusted Python workspace. Browsing a selected declaration does
not approve any calls. Review even a familiar name before approving it.
Imports, calls and attribute reads run with your own local permissions.

1. Check the RGB example, name the result `image`, choose **Review and run**
   and **Run once**. The preview shows 640 × 480 and the image mode.
2. Select **resize**, keep `[[160, 120]]` and name the result `small`.
   Approve once, then choose **convert** with `["L"]` to see grayscale.
3. Select the original `image` to inspect it again. For a mutation, choose
   **paste**, then **Find matching objects**. Use `small` for `im`.
   Check keyword names and positional order yourself. Suggestions use
   simple annotations and do not guarantee compatibility. **Append object**
   adds a positional reference after the literal inputs.
4. Approve the mutation. A method returning `None` leaves the original
   binding available. Select it again for an updated preview. Use **Read a
   field** for a deliberate one-time lookup, such as `size`.
5. Check **Manage session → Operation history**, then **Export Python**.
   Review the inputs, package dependencies and effects before copying.
   Save the text as `trial.py` and run it with the same Python packages.
   Known consequential operations require manual review before replay.
   A failed operation can leave objects changed and prevent export.

A session grant can cover later calls to the same operation with different
inputs. Choose **Use prior approval** to request this explicitly. Choose
**Revoke approvals** to forget grants. **Release** drops a single binding.
**Reset workspace** discards all objects and history. Browser tabs using
one private launch link share that session. Keep the link private and
stop the local server when finished. Browser **Stop** interrupts the worker
and discards all its objects. The native pipe waits for completion or the
worker timeout. Neither action rolls back existing effects.

## Adapt a callable

Return to the declaration and choose **Adapt as Python**. For
`PIL.Image.new`, expose only required inputs and choose **Image dimensions**.
Preview the Python and check the JSON decoding and return expression.
**Edit choices** returns to the form. Back leaves without writing.
**Save new file** creates `PIL_Image_new.py` in the launch folder after
checking the draft again. Existing files are refused. Edit the saved file
normally or use `hug design PIL_Image_new.py:new` with Studio installed.
For a custom path, use `hug adapt` with `--output`.

## Reuse displayed text

After running `PurePath.suffix` on the path in the starter example, choose
**Keep result text** to keep `.csv` in memory in this window. Open
**Modules**, then **Try collections.Counter**. The arrow at the start
of the `iterable` field replaces its text with the kept value. Review the
edit before choosing **Run**. This works with text-entry fields and
complete, nonempty displays. Check the target format, especially when
Python displays a value differently from JSON.

Keep one result at a time. The bookmark removal button in the title bar
forgets the kept text. Closing the window also clears it. Neither action
undoes edits to a form. The explorer never copies a result to the system
clipboard automatically.

### Installed code

The Linux window title is **Python libraries · Hug** for both catalogs.
Check the heading to distinguish installed libraries from the standard
library. When opening an installed library, check its origin and the
defining module shown for re-exported symbols. **Run** and
Ctrl+Enter ask before each import and call. **Cancel** keeps your edits.
**Import and run** authorizes that call with your account’s access to
files and the network. Only confirm for code you trust.

Browsing requests static data. Only **Run** asks the shared Python
explorer to execute a reviewed operation. Treat private links like
credentials. The browser server uses a fresh loopback address and a secret
in the launch fragment. Keep one tab per link. Tabs sharing a link share
the selected backend module. A concurrent call is rejected. After an
uncertain response, check what happened before retrying. Stop the local
server with Ctrl+C.

## Repeat the installed checks

Build both clients following [BUILD.md](BUILD.md). Use the project's
private Wayland prerequisites plus Spectacle for native captures, and
a Playwright environment with Chromium for browser captures. Use new
output directories. These checks run independently of the beta launcher.

```sh
/usr/bin/python3 -IB flutter/check_explorer.py trial/bin/hug target/native-explorer
python -IB flutter/check_explorer_web.py trial/bin/hug target/web-explorer
/usr/bin/python3 -IB flutter/check_explorer_onboarding.py trial/bin/hug --native
python -IB flutter/check_explorer_onboarding.py trial/bin/hug
trial/bin/python -IB flutter/test_explorer_session.py
(cd flutter && flutter analyze --no-pub && flutter test --no-pub)
```

The native and web coverage drivers use
[fixed reviewed examples](explorer_cases.py). They
check the displayed value after each explicit submission and return to
the module list. The extra method call uses an already counted module.
The desktop driver starts a private D-Bus session and KWin virtual
Wayland output, enters text and taps buttons through AT-SPI and captures
the compositor output. The Chromium driver checks request order, a
missing-session denial, narrow reflow and the browser accessibility tree.
The onboarding check also opens editable examples at two widths, checks
JSON locally, follows a property and verifies that transferring its
displayed value into another form sends no execution request.
These checks do not measure spoken output, physical input devices,
other operating systems or comprehensive callable coverage.

## 28 December 2026 trial

On Fedora Linux x86-64 with CPython 3.12.16, the core wheel from
`2fa64931` and renderer from `94e4b36c` passed **25/25** distinct module
journeys in each of the native and Chromium drivers. Both also passed
`datetime.date.isoformat` and corrected the negative square root in
place. The inventory shown here contained 664 entries including 11
unavailable ones. The first native launch exposed its search field to
AT-SPI after 0.515 seconds. This is a single observation, not time to a
fully painted window or a performance guarantee.

The browser check resized the calendar form to 375 pixels, submitted
the retained year and verified the displayed answer. An additional
narrow Chromium check opened `math.sqrt` directly, submitted 81 and
read 9.0, opened `calendar` without a run, and confirmed `os.system`
had no Run button. Flutter analysis and 204 widget tests passed.

## Broader installed checks

Pass `--extended` to either driver to include 82 more module selections.
The full set has 112 rows across 108 distinct modules, including dotted
submodules. The drivers report missing and read-only selections separately.
A read-only selection must have no Run button. Count a module as successful
only when a submitted result matches its expected display. The original
25 examples, method and four conversions stay mandatory in both modes.

On the original CPython 3.12.16 candidate both clients verified 43 results
across 39 modules. Another 68 selections were read-only and
`urllib.request.unwrap` was absent. The expected value for
`imaplib.Int2AP(16)` was corrected against CPython to `b'BA'` after
freezing the list. This operation was read-only in that baseline.

To exercise installed code separately, use a disposable environment with
a trusted copy of the corresponding package. Append `--installed idna.encode`,
`--installed humanize.intcomma` or `--installed packaging.version.parse`
to either command above, using a new output directory each time. These
checks cancel the first confirmation, check the draft, then explicitly
authorize a call. Chromium also checks that cancellation sent no run request.

Use `--receivers` separately to run three constructors and then five
methods or properties. Both drivers check the displayed constructor
fields before each submission. For example, selecting `PurePath.parts`,
`PurePath.suffix` and `PurePath.with_suffix` keeps the original path
visible. Each call constructs a new path. These extra checks add no
modules to the coverage count.

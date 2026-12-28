# Explore Python from Flutter

Install the [matching core and Flutter wheels](../packaging/flutter.md) in
a fresh environment. From an empty folder run one of these commands.

```sh
hug ui stdlib
hug web --no-open stdlib
hug ui calendar
hug web math.sqrt
```

Search for `math`, press Enter, then search for `sqrt`. Enter `144` in
`x` and choose **Run** to see `12.0`. Try `-1`, check the error and
correct the same field. Enter in a search box opens the first match.
Tab moves through the controls. Back or Escape moves up a level and
**Modules** returns to the main list.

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
Alternative signatures describe overloads. The form uses the selected
declaration. A read-only entry explains why it cannot run. Availability in
the catalog does not guarantee the module will load on this machine.

Try `statistics.mean` with `[10,20,30]`, `textwrap.fill` with text and a
width, or `json.loads` with `{"items":[1,2]}`. Leave an optional field
blank to use its Python default. Use **More options** for longer forms.
For `pathlib.PurePath`, enter a JSON array such as `["one","two"]` for
the positional arguments.

Select `datetime.date`, enter the year, month and day and choose **Run**.
Select `date.isoformat` in the same module. Review the visible `new.`
fields copied from the constructor. Run creates a fresh instance for the
method. You can also switch from a constructor to a property such as
`PurePath.suffix` and back. Check the visible constructor values each
time. No object is held across calls. A truncated result is labeled.
**Inspect result** expands lists and mappings by index or key. The full
display supplied by Python remains below it, including large integers.

When opening an installed library, check its origin. **Run** and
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
output directories. Neither command needs the beta launcher.

```sh
/usr/bin/python3 -IB flutter/check_explorer.py trial/bin/hug target/native-explorer
python -IB flutter/check_explorer_web.py trial/bin/hug target/web-explorer
trial/bin/python -IB flutter/test_explorer_session.py
(cd flutter && flutter analyze --no-pub && flutter test --no-pub)
```

Both drivers use [fixed reviewed examples](explorer_cases.py). They
check the displayed value after each explicit submission and return to
the module list. The extra method call uses an already counted module.
The desktop driver starts a private D-Bus session and KWin virtual
Wayland output, enters text and taps buttons through AT-SPI and captures
the compositor output. The Chromium driver checks request order, a
missing-session denial, narrow reflow and the browser accessibility tree.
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

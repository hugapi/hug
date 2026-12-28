# Explore your Python installation

Run `hug ui stdlib` with the app wheel or `hug tui stdlib` with the core
wheel. Use `hug web stdlib --no-open` to print a private browser link on
this computer. Keep the link private. Close the window or press Ctrl+C
in the server terminal when finished.

## Read a declaration before running it

Open **math** and search for **sqrt**. Under the name you should see
“Return the square root of x.” Use the information button beside the name
to hide or show docstrings for this window. The label starts visible in
both the standard library and installed package explorers.

Try `hug ui statistics.mean`. Expand the description to read about empty
inputs. Open **Docstring examples** to read the Python prompts and results.
These examples are text. Opening them never imports a package, changes a
field or runs the example. The terminal explorer shows a summary above
the inputs and lists examples below the declaration.

Hug reads literal docstrings from source and stubs. For selected standard
library symbols with no prose, **Help from CPython 3.12** identifies bundled
reference text, which can differ from the installed version. A compiled
third-party package without static documentation has no label. Hug does
not import it to look up `__doc__`.

For **math.sqrt**, Hug reads the offline Typeshed declaration and shows
the origin and the input it can represent. The slash in the signature means Python
takes the argument by position. The field still has a name, **x**.
Enter **144** and choose **Run**. Try **-1**, then **81** to recover.

For direct access use `hug ui math.sqrt` or `hug web calendar`. To inspect
without opening an application, use `hug inspect math.sqrt --types`.
For the terminal see [keyboard instructions](terminal-explorer.md).

## Find an operation without its module name

At the top level of the standard library, search for `isleap` or
`most_common`. In the terminal, start typing to filter the list. Press Enter
to open the selected match. Matching modules appear first. Starting with
two characters, Hug also searches reviewed operation names. Choose `calendar.isleap`
to inspect the declaration, then supply a year and choose **Run**.

These names are shortcuts, not an inventory of every function. Availability
depends on the interpreter and its declarations. Opening a match reads
the selected module without importing it or executing the operation.
Browse a particular module to see its other declarations.

## Find a package when you know its distribution name

In the Python environment that contains your libraries, start outside
the package source tree. For example, if Pillow is installed, run

```sh
hug library --installed Pillow
hug library PIL
hug library PIL.ImageColor
hug inspect PIL.ImageColor.getrgb
```

The first command reads installation metadata. The distribution is
Pillow and its public import root is PIL. Without a query, the command
lists installed distributions with their visible roots. Missing metadata,
editable installs or local names that shadow a library can leave a root
unlisted. Use `hug library --search TEXT` for local projects.

Open `hug ui PIL` or `hug web PIL` and search for **ImageColor** in
**Search symbols and modules**.
In `hug tui PIL`, look under **Modules**. Choose **PIL.ImageColor**,
then **getrgb**. Enter `#804020` in **color**. Review the package path
and only confirm the import if you trust the installed code. The result
is the three channel values 128, 64 and 32. Each package visit lists
one more level without importing its children.

## Try another module

| Selection | Values to enter | Expected result |
| --- | --- | --- |
| calendar.isleap | year `2024` | True |
| statistics.mean | data `[10, 20, 30]` | 20 |
| textwrap.fill | text `red blue`, width `4` | Two lines |
| json.loads | s `{"stock":[1,2]}` | An object with two stock values |
| datetime.date | year `2024`, month `2`, day `29` | 2024-02-29 |
| datetime.date.isoformat | Enter the same three constructor fields | 2024-02-29 |
| collections.Counter | iterable `["a","b","a"]` | Two a entries and one b |
| pathlib.PurePath | args `["one","two"]` | one/two on Linux |
| itertools.combinations | iterable `[1,2,3]`, r `2` | Three pairs |

Text fields take literal text. JSON fields take an array or object.
Automatic fields try JSON first, then plain text. For a string that looks
like a number, use a quoted JSON string in an automatic field. Leave
optional inputs blank for Python defaults. A method constructs a new
object on every run using the fields prefixed with `new.`.

## Omit a default or pass an empty value

In the terminal, native and browser forms, clearing an optional field
restores the Python default. On the command line, omit the option for
that default. For example, `hug run difflib.unified_diff '["a"]' '["b"]' --lineterm=`
passes empty text and removes the trailing newline from each diff header.

For an optional text input `unit: str | None = "kg"`, omission uses `"kg"`,
`--unit=` passes `""`, `--unit=null` passes the word `null` and `--null-unit`
passes Python `None`. HTTP and MCP accept the corresponding JSON objects
`{}`, `{"unit": ""}`, `{"unit": "null"}` and `{"unit": null}`. Check the
schema for nullable inputs. Null for a variadic array or object supplies
no extra arguments. If a library declaration changes while serving,
review it again and restart the service.

## Edit a list without retyping it

Choose **Try statistics.mean** in Flutter and open **Edit as rows**.
Change the second item from 20 to 50. **Cancel** keeps the original
field. Repeat the change, choose **Apply** and check `[10, 50, 30]`.
Choose **Run** to get **30**. You can also start a list of words
without typing quotes or enter one JSON key and value per row.
The row editor supports up to 50 entries. Edit larger inputs directly.
A row can contain a nested value. Check duplicate object keys before
running, since a downstream decoder may reject them or keep just one.

## What the results establish

The catalog uses interpreter metadata, source and [offline stubs](type-stubs.md).
Static declarations may differ from live callables. A suggested form shows
one signature at a time. Select another overload to change the fields.
For example, choose the two-argument form of `itertools.repeat` to set
a count. UTF-8 fields encode literal text as bytes. Optional callbacks
and class objects use Python defaults.
Runtime-only attributes, inherited members and some extension exports may
be missing. Incompatible interpreters and unsupported arguments can fail
at invocation. A listed module may still require an unavailable library.

The explorer runs a reviewed subset of data operations in separate local
Python processes. It limits input size, stops a stalled call after five
seconds and shows up to 50 items per collection. These are resource limits,
not a sandbox. There is no general expression evaluator. Filesystem writes,
process launch and other unreviewed operations are browse-only. To use your
own library, start with [a reviewed selection](library-api.md). To offer
a function to another program, select it separately with [MCP](mcp.md).

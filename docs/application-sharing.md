# Give someone a shipping calculator

Use a trusted Linux installation of the same Hug development wheel on both
computers. This path was designed for a Python 3.12 virtual environment
with `python` and `hug` together in its bin directory. The recipient needs a
browser and that environment, even after the first launch. The bundle
contains source. It does not include Python, Hug, Flutter or installed packages.

## Pack the two-page app

From the shipping example (`examples/shipping/app.py`), run these commands
in the directory containing both Python files. Choose an unused output path.

```sh
hug build app.py --include file.py --include README.md \
  --capability 'Calculate sample prices locally and serve a loopback page' \
  --output shipping.hug
hug install shipping.hug --inspect
```

Read the files before sending just `shipping.hug`. A single function is even
smaller to package. Try `hug build calculate_shipping` in the same folder.
This includes the whole defining file and the matching executable examples.
To disambiguate functions, use `hug build file.py:calculate_shipping`.

## On the receiving computer

Use a fresh folder under your own account. Activate the trusted environment.
The first command below prints the complete JSON document, including source
and any dependency list. Open the bundle in a text editor if preferred.
Check who sent it through a trusted channel. Anyone can edit this document.
A capability description is a claim by the author. Hug cannot enforce it.

```sh
hug install shipping.hug --inspect
hug install shipping.hug --to Shipping
```

Inspection writes nothing. Installation unpacks files and generates a local
launcher. Neither imports the app, downloads dependencies or starts a server.
You can now read the individual files in Shipping. If the sender, source or
dependencies are unfamiliar, ask someone you trust to review them before
proceeding. Launching gives the Python program your normal account access.

When ready, run `./Shipping/launch`. A local page opens in your browser.
Use **Quote** and enter the total package weight in kilograms. Try letters
first, then correct the weight to 10. The domestic result is 12.5. Select
international delivery for 45. Use **Packing guide** to check how to weigh
the box. Prices are illustrative. Stop with Ctrl+C in the terminal. Run the
same launcher again tomorrow. It works from another directory too.

If a browser does not appear, stop the server and run
`./Shipping/launch web --no-open` to get the local address. Keep it private.
The launcher uses `hug web --html` from the installing environment. A function
bundle also supports `./calculate_shipping/launch run 10` after
`hug install calculate_shipping.hug`. Use `launch ui` with a matching
Flutter installation. If the environment moves, install into another new
directory. Existing files and directories are never replaced. Keep earlier
versions and any application data until you have reviewed an upgrade.

## What crosses the boundary

* The versioned JSON format `hug-source-1` holds the target, declared
  capabilities and a map of file names to text. It accepts at most 64 files
  and 2 MiB including JSON escaping. Use UTF-8 and simple ASCII Python names.
* A bare name searches top-level functions in regular Python files in the
  working directory. A file target picks the file directly. An adjacent
  `file.hug.toml` travels with `file.py`. Selecting a function also picks up
  `file.function.hug.json` and `file.function.examples.json` when present.
  This includes [public examples saved from the terminal](save-example.md).
  Check the bundle for private data before sharing.
* For the entry file and each included Python module, Hug also includes
  its adjacent stub (for example, `ship.pyi` beside `ship.py`). These files
  can constrain inputs. If `HUG_STUB_PATH` or a separate stub package
  selects a different file, the build stops. Review the selected declarations
  and their redistribution terms. Place the approved stub beside the module
  and rebuild in an environment without that override or stub package.
  Use a clean receiving environment too, since its overrides take precedence.
* Repeat `--include` for sibling modules, Hug settings or examples,
  `README.md` and `requirements.txt`. Keep dependencies explicit and review
  them separately. Hug does not infer imports, resolve versions or install
  packages. Never include private package URLs or credentials.
* The format has no directories, native binaries, database files, links,
  installation hooks or sender-defined launcher. Use standard Python
  packaging for larger projects. A changed bundle needs a fresh review.

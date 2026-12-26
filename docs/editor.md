# Check an unsaved file

An editor can send the current Python buffer to Hug over standard input.
No editor extension, Python interpreter or saved copy of the file is required.
Try an unfinished declaration in a terminal.

```sh
printf 'def calculate_shipping(\n' | hug check --stdin --json file.py
```

Hug reports `HUG-SOURCE-001` and exits with status 1. Correct the declaration
and the diagnostics list clears.

```sh
printf 'def calculate_shipping(weight: float): return weight * 1.25\n' |
  hug check --stdin --json file.py
```

## Connect a buffer

1. Run `hug check --stdin --json FILE.py` for the current edit. Pass the
   filename as an argument and the complete UTF-8 buffer on stdin, then
   close stdin. The 16 MiB limit applies to the encoded input. Hug uses
   the filename only to label diagnostics.
2. Read the version 1 JSON report on stdout. Exit 0 means no errors,
   exit 1 means findings and exit 2 indicates a usage or input failure.
   Add `--strict` to count unresolved findings as errors.
3. Match each `code` with its `reason`, `correction` and optional `related`
   location. Lines and columns start at one, columns count Unicode scalar
   values, and the end position is exclusive. The report version identifies
   the format. Track your own buffer version and discard late reports.
4. Replace previous findings for the buffer, including when the list is
   empty. Show corrections for review. Hug never edits the buffer.

The Rust checker runs the same single-file rules as `hug check FILE.py`.
It reads neither the file nor its neighbors in stdin mode. For example,
`hug.form(send, focus_on_success="text")` can show `HUG-FORM-002` in an
unsaved buffer when `send` comes from another file. Save both files and
run `hug check FILE.py` to [check a sibling declaration](troubleshooting.md#my-form-uses-a-function-from-another-file).
Python import behavior, final registrations and permissions remain unverified.
The separate `--runtime` option imports trusted saved code. It cannot be
combined with `--stdin`.

## Optional protocol experiment

For contributors testing [HOPE 324](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-324--Editor-Integration.md),
the Rust CLI has an opt-in [Language Server Protocol](https://microsoft.github.io/language-server-protocol/specifications/lsp/3.17/specification/)
adapter. Build from the repository root in a POSIX shell.

```sh
cargo build --locked --release -p hug-cli --features experimental-lsp
HUG_TEST_LSP=1 HUG_BIN="$PWD/target/release/hug" \
  python -I -m unittest discover -s tests -p 'test_lsp*.py'
```

Configure the editor to launch that binary with the single argument
`lsp` and connect over stdin and stdout. Normal builds omit this command.
The server accepts Python documents with full-text synchronization. It
publishes versioned diagnostics using zero-based UTF-16 positions, ignores
older versions and clears diagnostics on close. Each message can carry
up to 16 MiB of JSON. URIs identify buffers and are never opened.

### Inspect a field before saving

Open this example in a Python buffer and hover over `weight` in the declaration.

```python
def calculate_shipping(weight: float, international: bool = False):
    return weight * (4.50 if international else 1.25)
```

The `float` annotation makes weight a required numeric field. The browser uses a text box with a decimal keyboard hint so Hug can validate exactly what you type.
Hover over `international` to see why it becomes an optional checkbox.
Remove `= False` and the next full-text update infers a required select.
After saving as `file.py`, compare with `hug inspect file.py:calculate_shipping --json`.

### Check a nullable field

Try a shipping quote where the caller must choose a speed or explicitly
decline it. Notes and a discount can be omitted.

```python
from typing import Annotated, Literal, Optional
import hug

def quote(
    speed: Literal["ground", "air"] | None,
    notes: Optional[Annotated[str, hug.TextArea(rows=5)]] = None,
    discount: Optional[float] = None,
):
    return speed, notes, discount
```

Hover over `speed` to see `nullable_select` and `required`. Add `= None`
to that parameter and hover again. The field now allows omission.
The notes field keeps its five-row text area. The discount keeps a
numeric control. After saving, `hug inspect quote --json` and
`hug docs quote` show the same controls. Completion can suggest
`--null-speed`, `--null-notes` and `--null-discount`.

Hug recognizes one outer `T | None`, `None | T`, `Optional[T]` or
two-member `Union[T, None]` around supported input types. It also
recognizes direct `typing.` spellings for these wrappers, `Literal` and
`Annotated`. Inspection normalizes equivalent spellings to `T | None`.
These are source hints. Hug cannot verify the bindings of imported names.

For a reusable set of choices, define a public string `Literal` alias
before the function in the same file.

```python
from typing import Literal

Tool = Literal["Bike pump", "Fruit picker", "Tile cutter"]

def lend(tool: Tool, slip: int):
    return f"Slip {slip} reserves {tool}"
```

Hover over `tool` to see a select control. After saving, run
`hug inspect lend --json` to check the choices or `hug web --preview lend`
to view the disabled dropdown. Neither command imports the file.
The qualified spelling `import typing` with `Tool = typing.Literal[...]`
also works. Keep the assignment unconditional and unique. If you set
`__all__`, include both `Tool` and `lend`. Private, imported, computed,
or rebound aliases can stay unresolved. Hover omits the values.

### Protocol details

The server advertises `hoverProvider` and answers `textDocument/hover` with
plain text and the exact parameter name range. The explanation uses
the same source evidence as inspection. A decorator or runtime annotation
can still change the result. Hug omits choice values, defaults and
docstrings from hover. It retains each open document's URI, version,
field positions and explanations in memory until replacement or close.

Hover applies to public parameter names on discoverable top-level functions.
A position outside those names returns `null`. A broken declaration,
ambiguous target or unresolved export list clears previous hover facts.
Hug parses each update once and builds diagnostics and field explanations
from that same syntax tree. By default each buffer stands alone. No editor demand study has been conducted.

## Follow a reset back to its parameter

With the optional protocol build, open the following buffer.

```python
import hug


def save(email: str, text: str):
    pass


def home():
    return hug.form(save, clear_on_success=["text"], focus_on_success="text")
```

Use Go to Definition inside the quoted `text` to reach the parameter.
Change it to `"te"` and request completions inside the quotes. Choose a
public parameter to replace the literal contents. Other entries in the
same clear list are excluded. The editor must apply the selected edit.
Hug never writes the document. This first implementation handles plain
quoted names on unambiguous local functions. Decorated functions,
private names, computed strings and unresolved imports stay unlinked.

For a [local dataclass](records.md#what-source-inspection-can-infer),
complete a path such as `"parcel.address.zip"` to
`"parcel.address.zip_code"`. Go to Definition on the complete path jumps
to the owning `parcel` parameter. A group such as `parcel.address` cannot
receive keyboard focus. If a field type becomes unresolved, dotted links
for that record disappear until the editor can verify the shape again.

## Follow an unsaved change across two files

The experimental language server can check a form against a function
in another open buffer. Configure the editor to send the project's
local directory as `rootUri` and include this in the initialize request.

```json
{"initializationOptions": {"hug": {"openSiblings": true}}}
```

Open `actions.py` at the project root.

```python
def post(email: str, message: str):
    pass
```

Open `board.py` beside it.

```python
import hug
from actions import post as save


@hug.page("/")
def board():
    return hug.form(save, clear_on_success=["message"])
```

Go to Definition on the quoted `message` reaches the parameter in
`actions.py`. Rename the parameter to `text` without saving. The board
now reports `HUG-FORM-001`. Request completions inside the old name
and choose `text` to repair the form. No file changes until you accept
and save the edit in your editor.

Close `actions.py` or break its syntax. The reference becomes unresolved
even if the saved file still has a valid declaration. Reopening a valid
buffer restores the link. Updates retain each dependent's own version.
The server ignores older versions and never reads a saved copy to fill
in missing evidence.

### Scope and memory

Only opt in for buffers you want analyzed together. Hug holds their full
text in memory until replaced, closed or disconnected. Keep the same
`file:///` root spelling for each URI. Use direct imports between Python
files at the root with simple ASCII module names. Nested packages and
ambiguous spellings are outside this experiment. An open root
`__init__.py` disables sibling resolution. A competing open package
such as `actions/__init__.py` blocks that module. Unopened files and the
actual Python import environment remain unknown.

The shared snapshot allows up to 64 buffers and 16 MiB of UTF-8 source
in total. Exceeding either limit discards shared source and links for
the session, reports a warning and continues single-document analysis.
Restart the server with fewer documents to opt in again. No project
imports, automatic edits or dependency installation occur.

## Local timing sample before hover support

These historical timings exclude the extra work of indexing fields for hover.

On Linux x86-64 with an AMD Ryzen AI Max+ 395, a CPython 3.12 driver sent
the 174-byte `examples/shipping/file.py` to a release build. Each iteration
ran a fresh CLI check followed by one full-text change on an initialized
server. After five warm-ups, 100 pairs yielded these wall-clock times.

| Operation | Median | 95th percentile |
| --- | ---: | ---: |
| Fresh `check --stdin --json file.py` process | 0.790 ms | 1.210 ms |
| Existing server, change to diagnostics | 0.045 ms | 0.143 ms |

Timing used `time.perf_counter_ns()` around request submission through JSON
decoding and verification of zero findings. The 95th percentile is the
95th sorted observation. Server startup and document open were excluded.
This small, repeated input measures local transport overhead. It does not
establish editor responsiveness on real projects or justify enabling the
server by default.

# Turn a library function into your own app

Start in an empty folder with Hug and `idna` installed in the same Python
environment. Inspect a public function and try it directly if you trust
the package. You can stop here if its interface suits you.

```sh
hug inspect idna.encode
hug run idna.encode --trust-library example.com
hug tui idna.encode
```

## Keep the inputs you need

To give someone a domain converter that returns text, preview a wrapper.
Read its signature, defaults and return expression. Saving creates one
ordinary Python file in this folder. Neither command imports the selected
library to inspect it or calls the function.

```sh
hug adapt idna.encode --bytes ascii --preview
hug adapt idna.encode --bytes ascii
hug inspect idna_encode.py:encode
```

The default filename replaces dots with underscores and adds `.py`.
Use `--output domains.py` to choose a new file in an existing directory.
Existing files and destination links are refused. Preview and save each
read the current declarations. Check the saved file again if dependencies
or stubs changed between commands.

## Recover a visual draft

Open `hug web idna.encode` and choose **Adapt as Python**. Select
**Decode ASCII**, then try **Expose required inputs only**. In the title
bar, **Undo last change** restores the optional inputs and any JSON
selections they had. **Redo last change** reapplies the change. The editor
keeps one step, grouping consecutive edits to the same field. Making a
new change clears redo.

Choose **Preview Python** to check the source. **Edit choices** or Escape
returns to the draft. **Undo edits** restores all choices from that preview.
Preview again before saving. Back leaves the editor and discards the draft.

**Save new file** refuses an existing filename. If someone created the
file while you were reviewing, choose **Edit choices**, enter another name
and preview again. Undo never changes a saved file. **Reopen saved Python**
shows the reviewed source only while the file still matches. If you edited
it by hand, inspect those changes in your local editor.

## Choose conversions in a terminal

In an empty directory try `hug adapt idna.encode --guide`. Read the
initial Python, including its hexadecimal conversion, then type `edit`.
Press Enter to keep the optional parameters and again to leave the JSON
list blank. Choose **Bytes as ASCII**. Check for `.decode('ascii')` in
the new draft. Type `save` to create that exact file or `quit` to discard
it. You can change the choices again before saving. Nothing executes
during review. A redirected input stream cannot approve the draft.

For a collection example with pandas installed, try
`hug adapt pandas.isna --guide`. Type `edit`, enter `obj` as a JSON input,
and choose **Array with tolist()**. Review the generated import, JSON
decoding and method call. After saving, run the trusted local application
with `hug run pandas_isna.py:isna '[1,null,3]'` to get
`[false,true,false]`. The guide also prints the equivalent CLI command
for creating the same wrapper in another empty directory.

You can combine `--guide` with `--output`, `--overload`, `--construct`
or `--design`. When you choose `--design`, saving opens the file in Studio.

## Open the new wrapper in Studio

With [Studio](studio-trial.md) installed alongside Core, use `--design`
on the save command. Choose a fresh filename under the current directory
without symlinks or `..`. For example, after the preview above, try

```sh
hug adapt idna.encode --bytes ascii --output domains.py --design
```

The terminal shows the module origin and selected declaration, including
its type information. Compare the library's accepted inputs and byte result
with the narrower text input and decoded output in the wrapper. The
[pinned editor](studio-compatibility.md) opens `domains.py:encode`.
Change the label for `s` to **Domain**, review the companion settings diff
and save. The Python source stays unchanged. Opening the editor does not
run the wrapper.

Preview and design are mutually exclusive. A failed save never opens
Studio. If Studio cannot start, keep the saved file and retry with
`hug design domains.py:encode` or `hug design --web domains.py:encode`.
For an existing wrapper, use `hug design` directly.

## Simplify the saved function

The wrapper imports `encode` from the public `idna` package inside the
function. For this operation it takes text and decodes the ASCII bytes
returned by the library. To offer just one field, replace the generated
function with this smaller version. Leaving out the other arguments uses
the library defaults.

```python
def encode(domain: str) -> str:
    """Convert a domain name to ASCII."""
    from idna import encode as to_ascii

    return to_ascii(domain.strip()).decode("ascii")
```

Review the package, import path, data returned and possible effects
before launching. The generated function runs with your account's access.
It uses ordinary Python imports in the environment where you run it.
It does not pin the library version, grant permission to publish an
operation or enforce the explorer's execution restrictions.

```sh
hug run idna_encode.py:encode bücher.org
hug ui .
hug design .
```

Expect `xn--bcher-kva.org`. Close each window before moving on.
The last step needs [Studio](studio-trial.md). Open the project folder
and choose the local function to customize its presentation. You can
also keep editing the file directly.

## Choose what an object returns

If a bounded preview leaves out the value you need, select one attribute
with `--field PUBLIC_NAME`. For example, keep just the color name with Rich
installed, or the hostname from a standard library URL record.

```sh
hug adapt rich.color.Color.parse --field name --preview
hug adapt rich.color.Color.parse --field name
hug run rich_color_Color_parse.py:parse red
hug adapt urllib.parse.urlparse --field hostname
hug run urllib_parse_urlparse.py:urlparse https://example.org/docs
```

Expect `red` and `example.org`. The generated code calls the library once,
then reads `_result.name` or `_result.hostname`. Only a single public ASCII
identifier is accepted. Private and known sensitive names, expressions,
calls, dotted paths and indexing are refused. A name check cannot tell
whether the value is safe to share. Attribute lookup can run a property,
descriptor or custom Python code. Missing fields fail at run time.

Use `--result text` for an object's full Python string conversion.
Review `__str__` and the output first. It may have effects, expose private
data or produce a large string. Choose just one of `--field`,
`--result text` and `--bytes`. An explicit field or text conversion
replaces automatic formatting, including date and iterator handling.
Preview and save never perform the conversion.

## Construct a fresh object for one operation

Use `--construct` for a method or property with an eligible Explorer
constructor. Review both signatures and the two steps in the preview.

```sh
hug adapt collections.Counter.most_common --construct --preview
hug adapt collections.Counter.most_common --construct
hug run collections_Counter_most_common.py:most_common '["red","blue","red"]' --n 1
hug adapt pathlib.PurePath.joinpath --construct --result text
hug run pathlib_PurePath_joinpath.py:joinpath --new-args '["docs"]' --other '["guide.md"]'
```

Expect `[["red",2]]` and the local path to `docs/guide.md`. Explorer's
`new.iterable` becomes `new_iterable` in Python. The constructor prefix
repeats if a method input already uses that name. When both groups have
inputs, method inputs are keyword-only in the wrapper. The wrapper forwards
positional-only values in order. Variadic inputs take JSON arrays.

Every invocation constructs a separate object. Review initialization,
method effects and cleanup before running. Write the lifetime yourself
for a connection, context manager or state shared across calls. A class
method such as `Color.parse` already has a receiver and needs no
`--construct`.

## Record an example and share

Run `hug example idna_encode.py:encode`. Name the example `Domain`, enter
`"bücher.org"` including quotes, then `"xn--bcher-kva.org"` for the
expected result. If you kept the original generated signature, press
Enter for each optional switch before entering the expected result.
Use only public test data. After reviewing the script, enter `RUN` to
try it, `APPROVE` for the expected result and `SAVE` for the companion file.
See [example authoring](save-example.md) for the review steps.

```sh
hug test idna_encode.py:encode --example Domain
hug build idna_encode.py:encode --output domains.hug
hug install domains.hug --inspect
hug install domains.hug --to Domains
./Domains/launch run bücher.org
```

The last two commands let you rehearse receiving the app on Linux.
Review the [source bundle](application-sharing.md) before sharing it.
Tell the recipient which versions of Hug and `idna` you used. The bundle
contains the source and matching example. The recipient supplies the
Python environment and dependencies.

## Preserve exact inputs

Try rounding a decimal to cents. Both the amount and the rounding
increment travel as text, so neither passes through a binary float.

```sh
hug adapt decimal.Decimal.quantize --construct --preview
hug adapt decimal.Decimal.quantize --construct
hug run decimal_Decimal_quantize.py:quantize --new-value 1.225 --exp 0.01 \
    --context '{"prec":6,"rounding":"ROUND_HALF_UP"}'
```

The result is `1.23`. The saved file includes ordinary Python helpers for
the selected Explorer inputs. Read them alongside the function. They run
without importing Hug. A JSON decimal context requires integer precision
from 1 through 1000 and accepts an optional rounding mode. These limits
apply to the JSON field. Review separate constructor settings such as
`new_prec` on `decimal.Context.add` before sharing.

Other supported fields include fractions such as `3/4`, ISO dates and
times, and fixed offsets such as `UTC` or `-00:30`. Fraction text is
limited to 1000 characters and decimal exponents to ±1000.
For `statistics.NormalDist.overlap --construct`, pass
`--other '{"mu":0,"sigma":1}'`. Both numbers must be finite and the
second distribution needs a positive standard deviation.

Check the header for omitted defaults. For example,
`datetime.datetime.combine` leaves the optional zone override to Python.
Use an ISO time with an offset to keep its zone. If a required conversion
cannot be included, generation stops before writing the file.

## What to review in other wrappers

Try `hug adapt statistics.mean`, then
`hug run statistics_mean.py:mean '[10,20,30]'`. The generated function
takes JSON text, decodes it and passes the collection to Python. Add your
own size, shape and domain checks before sharing.

* The header records the selected signature and review notes. The first
  paragraph of the library documentation becomes the docstring. Compare
  overloads with `hug inspect`. Use `--overload N` to select a listed signature, starting at 1.
* Scalar inputs, string literal choices and simple defaults are preserved
  where possible. Unknown required inputs can start as text. Complex
  defaults, sentinel expressions and arbitrary keyword options stay in
  the library. Review omitted parameters before relying on their defaults.
* Byte inputs use UTF-8. Byte results use hexadecimal text by default. Use `--bytes ascii` or `--bytes utf-8` only for known encodings.
  Common dates and times use ISO text and decimals keep their precision as text.
  Annotated iterators and generators yield at most the first 100 items
  in the wrapper. Iteration can have effects. The count does not bound
  time, memory or the size of each item.
* An unknown result, a constructor or a structured object may need an
  explicit return expression such as `return result.name`. Choose which
  fields are appropriate to expose. Check async behavior, aliases and
  custom types against the actual package.
* Missing signatures, private inputs and existing authored
  surfaces may require a stub or a hand-written function. A generated
  draft does not establish that Hug can run every input or render every
  result.

## When text is the wrong input

For a library with no annotations, even a successful run can give the
wrong answer. If `hug adapt more_itertools.first --preview` shows
`iterable: str` and forwards the text unchanged, the first item of
`'[4,5]'` is the character `[`. To accept a JSON array instead, save the
draft with `hug adapt more_itertools.first --json-input iterable`.
That decodes JSON but accepts any shape. To require a nonempty array,
replace its function with this version.

```python
def first(iterable: str):
    """Return the first item of a nonempty JSON array."""
    import json
    from more_itertools import first as first_item

    items = json.loads(iterable)
    if not isinstance(items, list) or not items:
        raise ValueError("Enter a nonempty JSON array.")
    return first_item(items)
```

Check `hug run more_itertools_first.py:first '[4,5]'` returns `4`.
Try `'[]'` as well. The function should reject it.

For normalized version text, try
`hug adapt packaging.version.parse --result text` in an empty directory.
For conversions requiring a method call, review and edit the return
expression yourself. With `tomlkit.parse`, use
`return _call(string).unwrap()` for plain data. Check the fields you
intend to share and test representative nested values.

Selected in-place methods such as `hug adapt builtins.list.sort --construct`
produce a wrapper returning both `return_value` and the changed `receiver`.
Edit that wrapper to choose which data to share. The local Explorer limits
its preview. A generated application returns its own full result.

## Read the generation notes

Preview comments and the save message flag inputs that fall back to
text. Use the suggested `--json-input NAME` only when the library expects
a decoded value. Keep dates written as text for a date parser, for example.
When the result passes through unchanged, check whether the actual value
can be returned as plain data. A type annotation or a selected overload
may describe only one of several possible results.

Try these previews with the corresponding libraries installed.

```sh
hug adapt numpy.sqrt --result text --preview
hug adapt rich.text.Text --result text --preview
hug adapt dateutil.parser.parse --result text --preview
hug adapt pandas.isna --json-input obj --result array --preview
```

The first three choose display text. The last one checks each element of
a JSON array. Remove `--preview` to save it, then try
`hug run pandas_isna.py:isna '[1,null]'`. Expect `[false,true]`.
Passing the whole input as a string can yield a single `false` instead.
For a scalar input, check the result type again before using `tolist()`.

## Decode JSON and select a result

Use a fresh directory with the relevant libraries installed. Start with
`--preview`, inspect the code and remove that flag to write a new file.

```sh
hug adapt numpy.array --required-only --json-input object --result array --preview
hug adapt pandas.DataFrame --json-input data --result columns --preview
hug adapt toolz.partition_all --json-input n --json-input seq --result items --preview
hug adapt msgpack.packb --json-input o --bytes hex --preview
```

Each `--json-input NAME` accepts text in the generated function and decodes
it with `json.loads`. Use the **generated** parameter name. Review the shape
and limits yourself. This option cannot replace a private input, a choice,
a specialized converter or a non-null default. Use `--required-only` when
you want Python to supply every optional argument. A numeric default in a
stub can have a different meaning when passed explicitly, as happens with
`ndmax=0` in some NumPy array signatures.

**Both table conversions omit the DataFrame index**, even if it has a
name. For a frame with index `lot` set to `"lot-7"` and one column `count`
set to `2`, **Table rows** (`--result records`) returns `[{"count": 2}]`.
**Table columns** (`--result columns`) returns `{"count": [2]}`.

If the lot belongs in the output, review its values before sharing them.
Check that the index name does not conflict with a column. Then use one
of these expressions after `return` in the generated Python.

```python
_result.reset_index().to_dict(orient="records")  # [{"lot": "lot-7", "count": 2}]
_result.reset_index().to_dict(orient="list")     # {"lot": ["lot-7"], "count": [2]}
```

To keep the DataFrame in Python, choose **Keep the original result**
(`--result raw`). Both table conversions and `--result array` (`tolist()`)
can materialize a large result and call custom code.

`--result items` consumes up to the first 100 items. Choose
this only when a prefix is useful. Explicit `--bytes` applies even when a
return type is missing. These are application decisions. Inspecting a
draft never tries a conversion on the installed library.

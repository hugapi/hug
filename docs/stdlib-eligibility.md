# Trying standard-library operations locally

Open `hug tui stdlib`, `hug ui stdlib` or `hug web stdlib`. Choose the
module, select a symbol, review the inputs and run it. The examples below
use the explorer's field names. A field beginning with `new.` supplies
the constructor of the object used for this call.

## Read a small table

Select `csv.DictReader`. Paste `["sku,qty","p,2","q"]` into `f`.
This is a JSON list of lines. No file is opened. The first line provides
the keys. The missing field in the second record becomes null.

```json
[{"sku": "p", "qty": "2"}, {"sku": "q", "qty": null}]
```

CSV keeps the quantity as text. To try Python's configuration conversions,
open `configparser.RawConfigParser.get`. Set `new.defaults` to
`{"qty":"0012"}`, `section` to `DEFAULT` and `option` to `qty`.
The result is the text `0012`. Use the same inputs with `getint` to get
the number `12`. Try `"a dozen"` in place of `"0012"` to see the conversion
error. Each invocation constructs a fresh parser.

## Inspect bytes

Try `builtins.memoryview.hex` with `new.obj` set to `é` and `sep` set to
`:`. The UTF-8 bytes are `c3:a9`. In `struct.Struct.unpack_from`, set
`new.format` to `>H`, `buffer` to `xAB` and `offset` to `1`. The result
is `[16706]`, the unsigned big-endian value of the last two bytes.
An offset of `2` leaves only one byte. Correct the offset and retry.
To enter hex digits directly, `builtins.bytes.fromhex` accepts `41 42`
in `string` and returns `b'AB'`. A UTF-8 input containing those five
characters would supply five bytes.

## Choose a codec

Where a field selects an encoding, use a reviewed name such as `utf-8`,
`ascii`, `latin-1` or `cp1252`. Leave optional fields empty to keep
Python’s defaults. The check also applies to constructor fields such as
`new.encoding`, email character sets and encoding tokens submitted to
`tokenize.untokenize`. Try `strict` or `replace` for error handling.
The `codecs.encode` and `codecs.decode` forms also support specific
transforms such as `rot_13` and `hex_codec` with the matching input type.
The worker checks the spelling before asking Python to load a codec.
Normalizing a name with `encodings.normalize_encoding` only edits the
text and never approves it for use.

## Understand a decision

Static discovery reads declarations without calling the target. A useful
signature and editable controls still need a reviewed exact operation.
Review a method together with its constructor. A class grant never grants
other members. The isolated worker checks the operation and origin again.
A result preview may stop at 50 items per collection or earlier under
the shared output budget. Only submit small, trusted examples. A worker
process and resource limits do not provide a sandbox. HTTP and MCP require
separate selection and review.

The local policy excludes operations such as reading a configuration
file, resolving a path on disk or fetching a cookie jar. Even help
formatting can use terminal width and translated messages. Traceback
formatting can retrieve source lines. An empty receiver can also make a
seemingly valid query useless. Where the constructor cannot take your
data, write a small Python wrapper that constructs the object explicitly
and returns the values you need. Keep effects visible in that wrapper.

## Inspect a collection

Try `hug run builtins.list.pop '[1,2,3]'` to inspect the last element.
The method runs on a newly constructed list. To see a result twice,
supply the same receiver twice. For `collections.deque.popleft`, enter
`["front","back"]` in `new.iterable` and leave `new.maxlen` empty.
For `builtins.bytes.hex`, enter `é` in `new.o` to see `c3a9`. The form
uses the iterable constructor overload and supplies UTF-8 bytes.

## Reproduce the measurements

Run these commands from a checkout with the matching wheel installed.
The first command describes the available inventory. The other two
execute only the named examples.

```sh
python -I benchmarks/stdlib.py > inventory.json
python -I benchmarks/stdlib.py --expanded > frozen.json
python -I benchmarks/stdlib_families.py > families.json
```

Keep the frozen sample intact. A denied or mismatched case makes the
execution benchmark exit nonzero after writing the report. The supplemental
sample records exact inputs, expected values and returned data. It rejects
truncated or mismatched results. It checks one workflow per selected path,
including one overload when several exist. The interpreter, available
modules and stubs affect the forms. These samples measure calls through
the explorer worker. Rendered interfaces require separate checks.

## See the change to a collection

```sh
hug run builtins.list.sort '[3,1,2]'
hug run collections.deque.append '[1,2]' 3
hug run collections.Counter.subtract '["tea","tea","milk"]' '{"tea":1}'
hug run decimal.Context.add --new.prec 3 0.10 0.20
```

For selected in-place methods the result has two parts. Python returns
`None` (JSON `null` in `return_value`). The `receiver` shows the updated
collection, such as `[1,2,3]` for the sort. Arrays, byte arrays and sets
appear as lists. Set order may vary. A subsequent invocation starts from
the constructor inputs again. In Flutter, inspect the receiver and keep
its value to supply the changed data explicitly. The usual preview limits
apply. An explicitly selected HTTP or MCP call returns the same two parts
and refuses incomplete results.

On the command line, required method operands take precedence over optional
constructor arguments. Use the constructor's `--new.` names to set optional
values where named inputs are supported. The last example uses precision
three and preserves the text `0.30`.

## Inspect a value without opening a resource

Try `ipaddress.IPv4Interface.with_netmask` with `192.0.2.1/24` in
`new.address`. The result is `192.0.2.1/255.255.255.0`. A property runs
only on explicit selection, with a fresh receiver. A reviewed constructor
does not authorize its descriptors. Other examples include normalized
fractions, CSV column names, path suffixes and the size of a packed record.

`urllib.request.Request.header_items` inspects headers you supply.
It never sends a request. `zipfile.ZipInfo.is_dir` checks an entry name
such as `images/` without opening an archive. Openers, proxy changes,
`ZipInfo.from_file`, archive extraction, formatter attribute traversal
and doctest execution remain unavailable. Treat HTML diff results as
text. Python accepts unescaped markup in the column descriptions.

On CPython 3.12.16 with the trial inventory and bundled stubs, this
receiver change added 2 constructor and 22 instance method forms.
The 76 additional property reads are separate from the callable benchmark.
A local installed-wheel probe ran each added operation with supplied
data and checked for errors and truncation. The receiver tests assert
representative results for each family, invalid input and adjacent denials.
These checks did not exercise a rendered interface.

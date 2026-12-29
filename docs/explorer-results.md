# Reading an explorer result

After you run a reviewed operation, the worker returns a JSON preview.
For example, a generator yielding two dictionaries can produce
`[{"count": 2}, {"count": 3}]`. No live generator or object handle crosses
the worker boundary. Calling again runs the operation again.

- `result` holds the preview. Tuples, including named tuples, keep their
  positional array shape. Finite numbers stay numeric.
- `display` holds the text used by the explorer. Strings appear directly,
  booleans and `None` use Python spelling, and collections use formatted JSON.
- `truncated` means the preview is incomplete. This includes omitted fields,
  inaccessible objects and size limits. The library HTTP and MCP adapters
  reject incomplete previews.
- Top-level bytes and bytearrays retain Python text such as `b'hello'`.
  The additional `bytes` object contains the total `length`, a `hex` prefix
  and `utf8` only if that entire prefix decodes. Both views use at most
  1,024 input bytes. A cut through a multibyte character can omit `utf8`.

## Reading a parsed document locally

Try `bs4.BeautifulSoup` with markup `<h2>Tea &amp; coffee</h2>` and the
parser `html.parser`. The local explorer shows normalized markup as plain
text. It never mounts the document in the browser. The preview reads stored
text and common paired elements such as headings, lists and paragraphs.
It declines the entire fragment for attributes, scripts, comments, unknown
nodes, more than 128 nodes, nesting beyond eight levels or more than 4,096
output characters. Use Objects to inspect the structure of richer documents.
For an application, choose which content to return in Python. HTTP and MCP
keep their existing projection rules.

## What the worker reads

The worker reads built-in containers and consumes iterators, including
one lookahead item to detect truncation. Advancing a generator can run
application code or fail. A failure goes through normal call error handling.
Browsing a declaration does none of this.

For example, open `hug ui itertools.count`, choose the second signature
and enter 7 for start and 3
for step. Run shows a bounded preview beginning with 7, 10, 13. The
one-shot worker closes after sending the preview. Running it again calls
the function again, which can repeat side effects.

To read consecutive pages, choose **Open inputs in Objects** (terminal
**w**) before the first run or after a preview. Review the current inputs.
This starts a fresh call when approved. Inspecting the resulting iterator
leaves it in place. Approve **Take next 20** twice on the same iterator.
The pages begin with 7 and 67. In the terminal, choose **Take items** and
enter a page size. Each approved read advances the iterator. Exported
Python recreates the calls and reads from the beginning.

A small native numeric buffer can produce a scalar or nested JSON arrays.
For example, a two-by-two integer array can return `[[1, 2], [3, 4]]`.
The worker checks the memory format, dimensions and size before conversion.
Large supported buffers show their shape. Object arrays and unsupported
formats have no automatic element conversion. A buffer describes storage,
so the preview does not establish a domain meaning, unit or dtype.

For dataclasses and compatible Pydantic v2 models, the worker looks up
declared fields in stored instance data or Python slots. It skips private
names, common credential names, hidden representation fields and excluded
Pydantic fields. It never calls a model serializer or evaluates a computed
field to fill a gap. Ordinary objects do not expose their instance dictionaries.
A named tuple with a sensitive field is withheld as a whole to avoid moving
values between positions.

The installed-library worker keeps text for known scalar identities such as
dates, decimals and versions. It does not load additional libraries to find
them. Other opaque returns show a type label such as `<Image>`. To inspect
pixels, render a template or select table columns, write a reviewed wrapper
that explicitly returns those values. The isolated standard-library worker
also keeps text for its reviewed operations.

**Review data before exposure.** Field-name checks cannot detect a secret
stored under an ordinary name or embedded in text or bytes. Choose public
outputs explicitly in application code. Only run trusted libraries.

## Limits

The preview visits up to 256 values, descends six levels below the root and
keeps up to 50 entries per collection. Text and labels share 16,384 characters,
with up to 4,096 per value and 256 per label. Duplicate labels after conversion
keep the first value. Integers over 2,048 bits are withheld. A numeric buffer
must fit 16 KiB and four axes of at most 256 elements each. The product of
the axis lengths, counting zero as one, must fit 4,096 to bound empty nested
lists too. These limits constrain the preview. They cannot limit the work a
library does inside a call, an iterator step or its own scalar formatter.

## Reuse one value in the terminal

After a complete result, open a form and press `v`. For a collection,
choose the whole value or descend through keys and indices. **Up one
level** returns to the parent. A byte result offers Python display, hex
and UTF-8 when decodable. Choose a destination field and confirm before
replacing its draft. This does not run anything. Press `x` to forget the
stored result without changing existing fields. A new successful result
replaces the last one. An incomplete preview clears it.

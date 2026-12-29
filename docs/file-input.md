# Choose one file in a local form

Count the lines in a small text file without giving the application a
filesystem path. Save this as `file.py`.

```python
from typing import Annotated

import hug


def count_lines(
    document: Annotated[bytes, hug.File(max_bytes=24_000, accept="text/plain")],
    skip_blank: bool = False,
) -> int:
    """Choose a UTF-8 text file and submit it to count its lines."""
    try:
        lines = document.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        raise hug.InputError("document", "Choose a UTF-8 text file.") from None
    return sum(1 for line in lines if line.strip() or not skip_blank)
```

Run `hug web count_lines`. Choose a non-sensitive file with two words on
separate lines and a blank line between them. Selecting it leaves the
bytes in the browser until you submit. Submit to see **3**. Choose the
file again, check **Skip Blank** and submit to see **2**.

For a desktop window, install the [Flutter app extra](installation.md) and
run `hug ui count_lines`. The picker reads a bounded copy when you choose
a file. Clear removes the selection. Only the bytes reach the function
when you submit. Choose the file again after each attempt.

## What crosses the boundary

The browser sends a multipart form containing the entire file, including
embedded metadata and its filename. Hug ignores the filename. The Python
function receives the file contents as `bytes`. Hug does not save the
file to disk or fill it in again. The function decides what to do with
those bytes. Run trusted code and check it before sending a file.

- Use one required top-level `Annotated[bytes, hug.File(...)]` parameter.
  Other inputs must be scalar. Records, lists and multiple file pickers
  are unsupported on this form.
- Set `max_bytes` explicitly to an integer from 1 through 49,152. An
  empty file is a valid selection. The application decides whether it
  needs content.
- Omit `accept` or supply a single MIME type like `image/png`, up to 127
  characters. Use lowercase ASCII letters and digits on each side of the
  slash. This guides the picker. Always check the contents in Python.
- Use an ordinary unregistered function with `hug ui` or `hug web`. CLI commands,
  JSON routes, registered forms, composed pages and interface fixtures
  do not accept this input. A source preview cannot select or send files.
  A normal Python call still takes bytes directly.

## Recover from mistakes

A missing selection or a file larger than `max_bytes` produces a field
correction before Python runs. In the browser, a request over 65,536 bytes, including
multipart boundaries and other fields, gets HTTP 413. Use a smaller file
or shorter entries. **Choose the file again after any correction.**

Raise [a public input error](input-errors.md) only with wording safe to
show to the user. Hug suppresses unexpected file-handler exception
details in both the response and local worker error output. Your own
logging and return values can still expose the file. Keep filenames,
raw data and exception messages out of them.

For an image example, run `hug web upload_thumbnail` from
`examples/image_tool` with Pillow and the Hug scripts extra installed.
The adapter accepts a still PNG up to 24,000 bytes and one megapixel.

## Check the declaration before opening the form

Run `hug check --strict file.py`. A `HUG-FILE-001` finding points to
a file parameter with an unsupported or unresolved declaration. Use
a direct annotation with a literal limit. Put the input on an unregistered
function and remove list siblings. `HUG-FILE-002` points to a composed
form using a local file handler. Use `hug web count_lines` instead.
Source checks cannot prove what a computed declaration will do at runtime.

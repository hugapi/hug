# Choosing a local PNG for a text thumbnail

**Decision.** The [image example](../../examples/image_tool/README.md)
now offers `hug ui upload_thumbnail` alongside the paste adapter.
The [file contract](../../docs/file-input.md) uses
`Annotated[bytes, hug.File(max_bytes=24_000, accept="image/png")]`.
A native multipart form works without scripts and avoids base64 expansion
on the wire. Selection sends nothing. Submission includes the filename,
which the server discards. Only the contents reach the Python parameter.

The installed protocol 16 tests sent both 24,000-byte fixtures below
through the picker adapter and received the same thumbnail. The 24,001-byte
sample produced a field error. The test also rejects a non-PNG and checks
a file-handler exception for leakage into the response or local stderr.
See [the installed cases](../../tests/test_file_input.py). The original
transport measurements below still explain why a pasted version can
exceed the request limit.

## What the original png_to_text form did

On Linux, I opened `hug ui png_to_text` on loopback with the example's
Python and TOML files. A local Chromium 161.0.8219.4 session with JavaScript
disabled pasted standard one-line base64 into the only PNG input and pressed
**Convert PNG to text**. I measured each actual URL-encoded request body,
including the live session token and the default size of 40. Invert was off.
I also called the same Python function directly. The installed Hug 3.0.0a2
wheel used protocol 14 and Pillow 13.0.0 on CPython 3.12.

| Fixture | File bytes | Base64 characters | POST bytes | Python | Browser status |
| --- | ---: | ---: | ---: | --- | ---: |
| Plus sign in the example README | 77 | 104 | 193 | Thumbnail | 200 |
| 128 × 128 grayscale noise | 16,580 | 22,108 | 23,703 | Thumbnail | 200 |
| 1 × 1 black pixel with A padding | 24,000 | 32,000 | 32,087 | Thumbnail | 200 |
| Same pixel with Latin-1 ÿ padding | 24,000 | 32,000 | 95,861 | Thumbnail | 413 |
| Same pixel with one extra A | 24,001 | 32,004 | 32,097 | ValueError | 500 |
| 160 × 160 grayscale noise | 25,828 | 34,440 | 36,801 | ValueError | 500 |

All successful results matched Python exactly, including whitespace. The
existing text field repeated the full input in the returned HTML on both
200 and 500. The 413 came from the 65,536-byte body limit. These automated
checks measure transport and behavior. They do not measure developer time
or establish that people prefer any particular design.

To recreate the images in memory, use the example's Pillow environment.
The padding is a PNG text chunk. This also illustrates why choosing an icon
can disclose metadata beyond its visible pixels.

```python
from io import BytesIO
from random import Random

from PIL import Image, PngImagePlugin


def noise(side):
    pixels = Random(42).randbytes(side * side)
    image = Image.frombytes("L", (side, side), pixels)
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def pixel(fill, size):
    def encode(count):
        info = PngImagePlugin.PngInfo()
        info.add_text("Note", fill * count)
        out = BytesIO()
        Image.new("L", (1, 1), 0).save(out, format="PNG", pnginfo=info)
        return out.getvalue()

    return encode(size - len(encode(0)))
```

Try `noise(128)`, `noise(160)`, `pixel("A", 24_000)`,
`pixel("ÿ", 24_000)` and `pixel("A", 24_001)`. Use
`b64encode(data).decode("ascii")` from Python's `base64` module. Keep
the form open on your own trusted machine. To compare request sizes,
inspect only the POST byte count. Discard the temporary session afterward.

## Why the string hint was dropped

The original sketch paired a base64 string parameter with a picker
script. It needed a second input mode, a choice between file and text,
client-side conversion and cancellation, and an estimate of the final
URL-encoded body length. Two images with the same byte count could still
have different outcomes. With a separate typed function, Python can
receive bytes from the browser and the original plain script can keep
its terminal input. The two forms share the converter. The visitor makes
one choice about what to send.

Observe first-time developers switching between these tools before
expanding the file control to shared applications. Automated tests
cannot tell us whether people understand when the file leaves their
device, or what the developer must validate.

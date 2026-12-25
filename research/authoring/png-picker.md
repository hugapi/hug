# Choosing a local PNG for a text thumbnail

**Design experiment.** The [image example](../../examples/image_tool/README.md)
currently accepts pasted base64. Hug does not yet offer the picker below.
The first question is whether someone can convert a small local icon without
writing a script to encode it, copying its contents into a terminal or
giving the application a filesystem path.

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

## A proposed first experience

Add one explicit, application-owned browser hint to a trusted adapter.
Keep the original converter callable as plain Python. The proposed hint is experimental. The [working paste adapter](../../examples/image_tool/app.py)
already handles field errors using the same exception contract.

```python
from typing import Annotated

from file import InvalidPNG, png_to_text

import hug


def thumbnail(
    png: Annotated[str, hug.PNGBase64(max_bytes=24_000)],
    size: int = 40,
    invert: bool = False,
) -> str:
    if not 1 <= size <= 80:
        raise hug.InputError("size", "Choose a size from 1 to 80.")
    try:
        return png_to_text(png, size, invert)
    except InvalidPNG:
        raise hug.InputError(
            "png", "Choose a still PNG up to 24,000 bytes and one megapixel."
        ) from None
```

The converter now raises `InvalidPNG(ValueError)` for this adapter to
catch, like [the CSV example](../../examples/csv_tool/app.py).
Keep arbitrary exception text private. The application still owns the
decision to reject animated and oversized images.

Run `hug ui thumbnail`. Show the destination and size limit beside a native
**Choose PNG** control. Explain that the entire file, including metadata,
goes to the local Python app only when the user submits. Show size, a clear
action and a separately labeled **Convert** button. A cancel or validation
error must leave the user in control. Offer the existing paste workflow
when scripts are unavailable.

| Option | What the developer reviews | Consequence |
| --- | --- | --- |
| Typed adapter | One named argument and a byte cap | Works with the existing by-name local launch. Keeps the value a string. Needs static recognition of the hint. |
| Trusted `@hug.ui` option naming the field | A registered route, field reference and cap | Useful for distinct policies on the same function. Adds route and binding decisions for a local task. Renames need a checked reference. |
| CLI switch | A runtime choice each time the app starts | Good for an experiment. A later review of the application alone cannot establish the data flow. |
| TOML, field name or file extension | A display change or a guess | Insufficient authority to enable file reading. Reject it. |

Start with one required plain string and one selected PNG on the explicitly
launched local form. Keep the public type and CLI and JSON transports as
strings. Do not add an arbitrary file API from one example. Revisit a shared
`Base64File` control only after a second application needs the same encoding,
limits and consent. A CSV editor typically wants decoded text and review
before conversion, so it is weak evidence for a generic base64 API.

## Data flow to verify before enabling it

1. **Inspection and preview.** Recognize only the literal, bounded annotation
   without imports. Show the reason, cap and destination type. Render an inert
   description in preview, with no working file input, scripts, reads,
   network, path lookup or handler calls. A visual editor must require an
   explicit Python diff and save to introduce the hint.
2. **Selection.** Keep a usable text form as the baseline. Only a trusted
   live form with this opt-in may enhance it. Use a narrowly scoped script
   nonce and preserve the existing restrictive policy for all other pages.
   Use a native, single-file, unnamed input. Selecting a file sends no
   request. Never send a filename or path. Reject oversize before reading
   bytes. Delay reading until submission. Block duplicate submissions and
   discard a pending read if the user clears or changes the selection.
   Never silently prefer a file to pasted text or vice versa.
3. **Encoding.** Check the signature locally for early feedback and encode
   standard base64 without a data URL prefix. No remote fetch, image preview
   or storage is needed. Check the serialized byte count of the whole
   URL-encoded form, including CSRF, siblings and escaped characters. A
   length check on the raw file alone cannot predict this. For the measured
   long form, offer a smaller icon before sending. Keep the normal same-origin
   POST and the server limit. No automatic retry.
4. **Binding.** Validate independently on the server, including pasted data.
   Reject malformed encodings, conflicting or duplicate values, a raw length
   above the configured cap, and invalid PNG signatures before invocation.
   Let the trusted converter check actual decoding, dimensions and animation.
   A browser accept filter alone establishes none of these. Never infer
   permission to read a path or publish an endpoint.
5. **Recovery.** Clear the encoded field in every returned document and
   diagnostic, including failed sibling validation. Retain harmless fields
   and explicitly ask the user to reselect the file. Keep only the intended
   application result visible. Do not include file data in inspection,
   telemetry, session notices, logs, screenshots or request URLs.

Require installed tests for all six fixtures above, a renamed non-PNG,
corrupt image data, an animated image, cancellation, replacement during a
read, denied tokens, and an invalid size followed by a corrected submission.
Check exact handler counts, zero unsolicited requests and an unchanged
original script. Exercise keyboard and screen-reader labeling on narrow
screens, no-script paste, and source-only preview with the dependencies
absent. Compare running the existing script and the proposed adapter with
new users before expanding the control to additional surfaces.

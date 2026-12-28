"""Public examples for a fictional postcard shop. All operations run in memory."""

import hug


@hug.example(copies=13).named("SecondSheet").returns(2)
def sheets(copies: int) -> int:
    """Count sheets of twelve cards, including a partially filled sheet."""
    if copies < 0:
        raise ValueError("Choose a nonnegative number of copies.")
    return (copies + 11) // 12


@hug.example(domain="bücher.example").named("Bookshop").returns("xn--bcher-kva.example")
def address(domain: str) -> str:
    """Encode a domain for the imprint without contacting it."""
    import idna

    return idna.encode(domain).decode("ascii")


@hug.example(year=2028, month=2, day=29).named("LeapDay").returns("2028-02-29")
def postmark(year: int, month: int, day: int) -> str:
    """Format the date printed on the back of a card."""
    from datetime import date

    stamp = date(year, month, day)
    return stamp.isoformat()


def proof(colors: list[str]):
    """Show how the reversed color strip will look on a monochrome printer."""
    from PIL import Image, ImageColor

    if not 1 <= len(colors) <= 12:
        raise ValueError("Choose between one and twelve colors.")
    strip = Image.new("RGB", (len(colors), 1))
    strip.putdata([ImageColor.getcolor(color, "RGB") for color in colors])
    flipped = strip.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    gray = flipped.convert("L")
    return {
        "size": list(gray.size),
        "swatches": [
            {"color": color, "level": gray.getpixel((x, 0))}
            for x, color in enumerate(reversed(colors))
        ],
    }

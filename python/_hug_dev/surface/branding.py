"""Generate deterministic, opaque square launcher artwork at native sizes."""

import struct
import zlib


def icon(model, size):
    symbol = model["tokens"].get("icon", "panels")
    grid = symbol.split() if " " in symbol else None
    ink = bytes.fromhex(model["tokens"].get("accent", "#4140c9")[1:])
    paper = bytes.fromhex(model["tokens"].get("paper", "#f2f3eb")[1:])

    def chunk(name, data):
        return (
            struct.pack(">I", len(data))
            + name
            + data
            + struct.pack(">I", zlib.crc32(name + data))
        )

    pixels = bytearray()
    for y in range(size):
        pixels.append(0)
        for x in range(size):
            u, v = x / size, y / size
            left = 0.20 < u < 0.47 and 0.22 < v < 0.57
            right = 0.53 < u < 0.80 and 0.43 < v < 0.78
            mark = left or right
            if grid:
                col, row = x * 10 // size - 1, y * 10 // size - 1
                mark = 0 <= col < 8 and 0 <= row < 8 and grid[row][col] == "#"
            elif symbol == "note":
                mark = (
                    0.25 < u < 0.75
                    and 0.17 < v < 0.83
                    and not (0.35 < u < 0.65 and (0.32 < v < 0.38 or 0.47 < v < 0.53))
                )
            elif symbol == "leaf":
                mark = (u + v - 1) ** 2 / 0.05 + (u - v) ** 2 / 0.35 < 1 and abs(
                    u - v
                ) > 0.036
            elif symbol == "angle":
                mark = (
                    0.2 < v < 0.8
                    and 0.24 < u < 0.36
                    or 0.68 < v < 0.8
                    and 0.24 < u < 0.78
                )
            elif symbol == "tide":
                mark = (u - 0.5) ** 2 + (v - 0.5) ** 2 < 0.1 and (
                    v < 0.5 or int(v * 22) % 2 == 1
                )
            elif symbol == "wave":
                mark = (
                    abs(v - (0.5 if abs(u - 0.5) > 0.16 else 0.2 + abs(u - 0.5) * 2))
                    < 0.05
                )
            pixels.extend(paper if mark else ink)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(pixels, 9))
        + chunk(b"IEND", b"")
    )


def native_icons(model, runner, platform):
    if platform == "android":
        res = runner / "android/app/src/main/res"
        for density, size in zip(
            ["mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"],
            [48, 72, 96, 144, 192],
            strict=True,
        ):
            (res / f"mipmap-{density}/ic_launcher.png").write_bytes(icon(model, size))
        for folder in ("drawable", "drawable-v21"):
            (
                res / folder / "launch_background.xml"
            ).write_text("""<layer-list xmlns:android="http://schemas.android.com/apk/res/android">
<item android:drawable="@android:color/white"/>
<item><bitmap android:gravity="center" android:src="@mipmap/ic_launcher"/></item>
</layer-list>""")
    elif platform in ("ios", "macos"):
        for path in (
            runner / platform / "Runner/Assets.xcassets/AppIcon.appiconset"
        ).glob("*.png"):
            size = struct.unpack(">I", path.read_bytes()[16:20])[0]
            if 1 <= size <= 1024:
                path.write_bytes(icon(model, size))
        if platform == "ios":
            launch = runner / "ios/Runner/Assets.xcassets/LaunchImage.imageset"
            for scale, suffix in ((1, ""), (2, "@2x"), (3, "@3x")):
                target = launch / f"LaunchImage{suffix}.png"
                if not target.is_file():
                    raise ValueError("Unsupported iOS launch template")
                target.write_bytes(icon(model, 96 * scale))
    elif platform == "windows":
        data = icon(model, 256)
        (runner / "windows/runner/resources/app_icon.ico").write_bytes(
            struct.pack("<HHHBBBBHHII", 0, 1, 1, 0, 0, 0, 0, 1, 32, len(data), 22)
            + data
        )


def token_asset(source, filename):
    path = source / filename
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("Select a regular asset up to four MiB")
    data = path.read_bytes()
    if not data.startswith(
        {
            ".ttf": b"\x00\x01\x00\x00",
            ".jpg": b"\xff\xd8",
            ".png": b"\x89PNG\r\n\x1a\n",
        }[path.suffix]
    ):
        raise ValueError("Asset signature does not match extension")
    if path.suffix == ".jpg":
        # Drop EXIF, XMP, IPTC and comments before the first image scan.
        result = bytearray(data[:2])
        i = 2
        while i + 4 <= len(data) and data[i] == 255:
            marker = data[i + 1]
            if marker == 218:
                return bytes(result) + data[i:]
            n = int.from_bytes(data[i + 2 : i + 4], "big")
            if n < 2 or i + 2 + n > len(data):
                break
            if marker not in {225, 237, 254}:
                result.extend(data[i : i + 2 + n])
            i += 2 + n
        raise ValueError("Invalid JPEG header")
    return data

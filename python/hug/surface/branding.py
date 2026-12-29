"""Generate deterministic, opaque square launcher artwork at native sizes."""

import struct
import zlib


def icon(model, size):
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
            pixels.extend(paper if left or right else ink)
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
    elif platform == "windows":
        data = icon(model, 256)
        (runner / "windows/runner/resources/app_icon.ico").write_bytes(
            struct.pack("<HHHBBBBHHII", 0, 1, 1, 0, 0, 0, 0, 1, 32, len(data), 22)
            + data
        )

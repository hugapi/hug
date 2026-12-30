"""1920×1080 title animation, recorded results and ribbon choreography."""

from functools import lru_cache
from io import BytesIO
from math import pi, sin

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import Image, ImageDraw, ImageFont
from story import ART, BASE, DIFF, FORMS, LESSONS, OLD, VIEWS

INK = "#191b35"
BLUE = "#235484"
PAPER = "#fffaf1"
C = [
    "#ff806f",
    "#ffdb4b",
    "#b2ec50",
    "#53e4cb",
    "#6fd0ff",
    "#bc9aff",
    "#ff75bd",
    "#ffae61",
]
W, H = 1920, 1080


@lru_cache(None)
def face(style):
    f = TTFont(ART / (style + ".woff2"))
    if "fvar" in f:
        instantiateVariableFont(f, {"wght": 600}, inplace=True)
    f.flavor = None
    buffer = BytesIO()
    f.save(buffer)
    return buffer.getvalue()


@lru_cache(None)
def font(style, n):
    return ImageFont.truetype(BytesIO(face(style)), n)


@lru_cache(512)
def label(s, n, color, style, width):
    # The site's subset fonts have no arrow glyph.
    s = s.replace("→", "->" if style == "mono" else "·")
    f = font(style, n)
    if f.getlength(s) > width:
        f = font(style, int(n * width / f.getlength(s)))
    x, y, r, b = f.getbbox(s)
    layer = Image.new("RGBA", (r - x + 8, b - y + 8))
    ImageDraw.Draw(layer).text((4 - x, 4 - y), s, font=f, fill=color)
    return layer


@lru_cache(50)
def art(name, width):
    src = Image.open(ART / (name + ".png")).convert("RGBA")
    return src.resize(
        (width, round(src.height * width / src.width)), Image.Resampling.LANCZOS
    )


def ease(x):
    v = max(0, min(1, x))
    return v * v * (3 - 2 * v)


@lru_cache(12)
def capture(folder, name):
    return Image.open(folder / (name + ".png")).convert("RGB")


def frame(key, t, duration, folder):
    im = Image.new("RGB", (W, H), INK)
    p = ImageDraw.Draw(im)

    def bg(c):
        p.rectangle((0, 0, W, H), c)

    def paste(layer, x, y):
        im.paste(layer, (round(x), round(y)), layer)

    def text(s, x, y, n=52, c=PAPER, style="display", width=1660, center=False):
        a = label(s, n, c, style, width)
        paste(a, x - (a.width / 2 if center else 0), y)

    def box(x, y, w, h, c, r=30):
        p.rounded_rectangle((x, y, x + w, y + h), r, c)

    def band(y, wave=0, amp=60, size=32, light=False):
        for i, c in enumerate(C):
            points = []
            for j in range(161):
                x = j * 12
                a = wave + j * 0.048 + i * 0.16
                yy = y + i * size + amp * sin(a)
                points.append((x, yy))
            p.polygon(points + [(x, v + size + 2) for x, v in reversed(points)], c)
            if light and i not in (3, 7):
                j = round(160 * ease((t - i * 0.08 - 0.3) / 1.6))
                if 0 < j < 160:
                    x, v = points[j]
                    p.ellipse(
                        (x - 15, v + size / 2 - 15, x + 15, v + size / 2 + 15), "white"
                    )

    def card(x, y, w, h, title, rows, tint=C[3], size=45, delay=0):
        box(x + 10, y + 14, w, h, "#0e1128")
        box(x, y, w, h, "#272b4b")
        text(title, x + 52, y + 40, 36, tint, "text", w - 100)
        for i, row in enumerate(rows):
            yy = y + 125 + i * min(90, (h - 140) / len(rows))
            color = (
                C[2]
                if row.startswith("+")
                else "#ffb7ab"
                if row.startswith("-")
                else PAPER
            )
            if t > delay + i * 0.13:
                text(
                    row,
                    x + 52 + 28 * (1 - ease((t - delay - i * 0.13) * 3)),
                    yy,
                    size,
                    color,
                    "mono",
                    w - 120,
                )

    def parcel(x, y):
        p.polygon(
            [(x, y), (x + 165, y), (x + 207, y - 32), (x + 42, y - 32)], "#ffddb0"
        )
        p.polygon(
            [(x + 165, y), (x + 207, y - 32), (x + 207, y + 90), (x + 165, y + 122)],
            "#c67e39",
        )
        p.rectangle((x, y, x + 165, y + 122), "#ffbf72")
        p.rectangle((x + 68, y, x + 98, y + 53), PAPER)
        text("4 kg", x + 22, y + 72, 28, INK, "mono")

    def header(name, c=C[1]):
        text("hug³", 110, 80, 64, c)
        text(name, 318, 99, 34, PAPER, "text")

    def demonstration(mode, y):
        panel = capture(folder, mode)
        im.paste(panel, ((W - panel.width) // 2, round(y)))

    def result(name):
        idx = VIEWS.index(name)
        tint = C[idx]
        lab, cmd, out = FORMS[name]
        band(780, t * 0.6, 65, 44)
        header(lab, tint)
        text(name, 105, 219, 161, tint)
        card(
            106,
            446,
            1708,
            324,
            "shipping   /   4 kg",
            [cmd, "→ " + out],
            tint,
            55,
            0.18,
        )
        if t > 1:
            parcel(
                1240 + 320 * ease((t - 1) / 1.1),
                266 - 58 * sin(pi * ease((t - 1) / 1.1)),
            )
        if name == "MCP":
            text("express   bool = False", 702, 305, 38, PAPER, "mono")

    if key in ("ask", "pile"):
        bg(BLUE)
        offset = 1 - ease(t * 1.45) if key == "ask" else 0
        paste(art("logo", 504), 1240, 331 + 680 * offset + 10 * sin(3 * t))
        text("Can you build me", 110, 275, 104, width=1040)
        text("a shipping tool?", 110, 406, 112, C[1], width=1060)
        text("A developer’s request   /   illustration", 116, 610, 39, PAPER, "text")
        band(767, t * 0.65, 55, 48)
        parcel(930 + 350 * ease(t * 0.55) if key == "ask" else 1280, 754)
        if key == "pile":
            files = [
                "rates.py",
                "forms.py",
                "args.py",
                "price.py",
                "routes.py",
                "quotes.py",
                "labels.py",
                "options.py",
                "pricing_v2.py",
                "rules.py",
                "rules_final.py",
                "which_rate.py",
            ]
            for i, f in enumerate(files):
                v = ease((t - i * 0.37) * 1.9)
                if not v:
                    continue
                x = 90 + (i * 377) % 1300
                y = -330 + (440 + (i * 183) % 520) * v
                box(x + 8, y + 10, 490, 245, INK)
                box(x, y, 490, 245, PAPER)
                text(f, x + 28, y + 27, 37, INK, "mono")
                for j in range(4):
                    box(
                        x + 30 + (j % 2) * 40,
                        y + 100 + 30 * j,
                        185 + ((i + j) * 47) % 190,
                        14,
                        C[(i + j) % 8],
                        7,
                    )
    elif key == "pause":
        text("Which line", 960, 323, 148, PAPER, center=True)
        text("sets the price?", 960, 510, 148, C[1], center=True)
        p.rectangle((1570, 536, 1580, 661), C[1] if int(t * 2) % 2 else INK)
    elif key == "plain":
        v = ease(t / 2)
        band(423 + 348 * v, 1.4 * t, 265 * (1 - v) + 50, 41)
        if t > 0.8:
            header("app.py")
            text("One rule.", 112, 224, 126, C[1])
            for i, s in enumerate(BASE):
                text(s, 120, 453 + i * 100, 73, PAPER, "mono")
    elif key == "unfold":
        bg(BLUE)
        text("Where should it run?", 110, 106, 110)
        for i, name in enumerate([*VIEWS, "Your own +"]):
            end = 188 + (i % 4) * 414
            y = 368 + (i // 4) * 221
            u = ease((t - i * 0.22) * 1.3)
            x = -450 + (end + 450) * u
            box(x, y, 373, 176, C[i])
            text(name, x + 186, y + 55, 52, INK, center=True)
        text(
            "Seven views   /   separate phone calculation   /   room to extend",
            960,
            886,
            44,
            PAPER,
            "text",
            center=True,
        )
    elif key == "ordinary":
        header("Recorded CLI")
        text("The first quote", 108, 210, 123)
        card(
            110,
            437,
            1190,
            320,
            "app.py",
            ["$ hug run app.py shipping 4", OLD],
            C[1],
            54,
        )
        parcel(1425, 521 - 30 * sin(t * 2))
        band(893, t, 30, 28)
    elif key == "request":
        bg(C[1])
        text("YOU", 120, 142, 49, INK, "mono")
        text("Add express", 110, 244, 163, INK)
        text("for $10.", 110, 440, 163, INK)
        text("Keep ordinary delivery unchanged.", 120, 715, 58, INK, "text", 1100)
        paste(art("logo", 490), 1305, 445 + 30 * sin(t * 2))
        band(883, t, 37, 34)
    elif key == "diff":
        header("Agent   /   scripted proposal")
        text("Read the default.", 110, 201, 112, C[1])
        card(109, 387, 1700, 502, "app.py", DIFF, C[3], 49)
        if t > 1.3:
            text("False keeps express off unless you ask.", 112, 929, 43, PAPER, "text")
    elif key == "predict":
        bg(C[3])
        text("Before you approve…", 118, 173, 94, INK)
        text("shipping(4)", 110, 380, 155, INK, "mono")
        text(
            "$5 or $15?" if t < 3.5 else "$5.00   ·   still ordinary",
            118,
            636,
            102,
            INK,
        )
        band(922, t, 49, 28)
    elif key == "approve":
        bg(BLUE)
        header("Human review   /   animated browser capture")
        when = min(1.65, duration * 0.32)
        demonstration("review" if t < when else "cli", 210)
        if t < when:
            u = ease(t / when)
            x, y = 750 - 488 * u, 450 + 349 * u
            p.ellipse((x - 17, y - 17, x + 17, y + 17), PAPER, INK, 5)
        else:
            for i in (0, 1, 2, 4, 5, 6):
                u = ease((t - when - i * 0.04) * 1.3)
                if 0 < u < 1:
                    x = 829 + 371 * u
                    y = 437 + (243 + i * 66 - 437) * u * u
                    p.ellipse((x - 19, y - 19, x + 19, y + 19), C[i])
                    p.ellipse((x - 11, y - 11, x + 11, y + 11), "white")
            band(781, t, 19, 16, True)
        text("No purchase. No new permissions.", 110, 960, 41, PAPER, "text")
    elif key in ("cli", "http", "mcp") or key.startswith("view-"):
        name = key[5:] if key.startswith("view-") else key.upper()
        if key.startswith("view-") and t < 3.6:
            bg(BLUE)
            header("Browser capture   /   " + name)
            band(866, t, 36, 44)
            demonstration(name.lower(), 240)
        else:
            result(name)
    elif key == "limits":
        bg(C[3])
        text("And the phone?", 110, 190, 112, INK, width=1110)
        text("Still 500 cents.", 110, 397, 100, INK)
        text("Android has its own calculation.", 115, 591, 55, INK, "text")
        text("Edit that surface separately.", 115, 675, 55, INK, "text")
        box(1320, 112, 400, 810, INK, 70)
        box(1341, 138, 358, 755, PAPER, 52)
        text("4 kg", 1520, 303, 64, INK, center=True)
        box(1380, 470, 280, 13, BLUE)
        box(1422, 450, 50, 50, BLUE)
        text("500 ¢", 1520, 596, 66, INK, center=True)
    elif key == "apps":
        bg(BLUE)
        text("Look inside real apps.", 106, 141, 105)
        for i, (src, name) in enumerate(
            zip(
                ["blog", "timer", "field_notes"], ["Low Tide", "Seconds", "Field notes"]
            )
        ):
            x = 85 + 590 * i
            y = 360 + 780 * (1 - ease((t - i * 0.33) * 1.45))
            paste(art(src, 556), x, y)
            text(name, x, y + 423, 53, C[i + 1])
    elif key == "site":
        bg(BLUE)
        band(850, t * 0.6, 53, 37)
        text("This site, too.", 112, 174, 117)
        card(
            110,
            425,
            1150,
            293,
            "Static export",
            ["hug build website --static"],
            C[1],
            55,
        )
        paste(art("lettering", 440), 1350, 266)
    elif key == "end":
        bg(BLUE)
        text("Build more.", 110, 174, 122)
        text("Understand", 110, 330, 122, C[1])
        text("everything.", 110, 484, 122, C[1])
        text("Try it   →   Ask for a change", 115, 705, 54, PAPER, "text")
        paste(art("logo", 531), 1220, 355 + 13 * sin(t * 2))
        band(819, t * 0.42, 58, 46)
    else:
        i = int(key.split("-")[1])
        title, prompt, lab, rows, note = LESSONS[i]
        tint = C[i % 8]
        header(f"WORKSHOP    /    {i + 1:02} of {len(LESSONS)}", tint)
        text(title, 105, 191, 93, tint)
        text(prompt, 110, 328, 49, PAPER, "text")
        if i in (9, 28, 30) and 3 < t < 8.5:
            bg(BLUE)
            header(title, tint)
            demonstration({9: "cli", 28: "buy", 30: "decline"}[i], 245)
        elif rows == ["parcel.png"]:
            paste(art("parcel", 650), 635, 401)
        else:
            card(110, 416, 1700, 439, lab, rows, tint, 49)
        text(note, 110, 910, 43, PAPER, "text")
        p.rectangle((0, 1050, W * t / duration, 1080), tint)
    if t < 0.32 and key not in ("pile", "pause", "plain", "http", "mcp", "predict"):
        for i, c in enumerate(C):
            x = W * (1 - ease(t * 4 - i * 0.035))
            if x > 0:
                p.rectangle((0, i * 135, x, i * 135 + 135), c)
    return im

"""Attach local media to an already exported site. No changes to source assets."""

import html
import re
import shutil
import sys
from pathlib import Path

from story import EDITS


def attach(media, root):
    page = root / "film/index.html"
    content = page.read_text()
    start = content.index('<div id="cinema">')
    end = content.index("</div>", start)
    out = root / "media"
    out.mkdir(exist_ok=True)
    shutil.copyfile(media / "poster.jpg", out / "poster.jpg")
    block = ['<div id="cinema">']
    names = [*EDITS, "silent"]
    if (media / "now-hug-it.mp4").is_file():
        names.insert(1, "now-hug-it")
    for name in names:
        track = "launch" if name == "silent" else name
        for file in [name + ".mp4", track + ".vtt", track + ".txt"]:
            if file == "now-hug-it.txt":
                captions = (media / "now-hug-it.vtt").read_text()
                lines = [
                    re.sub(r"^00:(\d\d:\d\d)\..* --> .*", r"\1", cue)
                    for cue in captions.strip().split("\n\n")[1:]
                ]
                (out / file).write_text("\n\n".join(lines) + "\n")
            else:
                shutil.copyfile(media / file, out / file)
        label = {
            "launch": "Launch film",
            "now-hug-it": "Now hug it · 56 seconds",
            "social": "Social cut",
            "web-cut": "15-second cut",
            "walkthrough": "Technical walkthrough",
            "silent": "Silent film",
            "phone": "Phone",
            "desktop": "Desktop",
            "web": "Web",
        }.get(name, name.upper())
        if name != "launch":
            block.append(f"<details><summary>{label}</summary>")
        block.append(f'''<video controls playsinline preload="none" aria-label="{html.escape(label)}" poster="/media/poster.jpg" src="/media/{name}.mp4"><track kind="captions" src="/media/{track}.vtt" srclang="en" label="English"></video>
<p><a href="/media/{name}.mp4">Open {label}</a> · <a href="/media/{track}.txt">Transcript</a></p>''')
        if name != "launch":
            block.append("</details>")
    page.write_text(content[:start] + "\n".join(block) + content[end:])


if __name__ == "__main__":
    attach(*map(Path, sys.argv[1:]))

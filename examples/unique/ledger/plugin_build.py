"""Run only after explicitly reviewing and installing ledger-stamp."""

from pathlib import Path

from ledger_stamp import module, stamp

from hug.surface import load, save
from hug.surface.web import build

model = load("surface.json")
model["root"]["children"].insert(0, stamp.widget(currency="USD"))
root = Path("branded")
root.mkdir()
save(model, root / "surface.json")
build(root, Path("site"), trusted_modules={stamp.name: module()})

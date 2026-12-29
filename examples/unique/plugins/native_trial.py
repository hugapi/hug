"""Run from a writable directory after installing ledger-stamp."""

from pathlib import Path

from ledger_stamp import flutter_widget, stamp

import hug
from hug.surface import document, save
from hug.surface.distribution import build

model = document(
    "receipt",
    "Receipt",
    hug.column(
        hug.heading("Spring edition"),
        stamp.widget(currency="USD"),
        hug.text("Paper · $24.00"),
    ),
    app_id="org.hugtrial.receipt",
)
save(model, "surface.json")
build(
    Path.cwd(), "linux", Path("client"), trusted_widgets={stamp.name: flutter_widget()}
)

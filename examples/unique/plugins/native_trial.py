"""Run from a writable directory after installing ledger-stamp."""

import argparse
from pathlib import Path

from ledger_stamp import android_binding, flutter_widget, stamp

import hug
from hug.surface import document, save
from hug.surface.distribution import build

parser = argparse.ArgumentParser()
parser.add_argument("--android-x64", action="store_true")
mobile = parser.parse_args().android_x64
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
    Path.cwd(),
    "android" if mobile else "linux",
    Path("client"),
    android_arch="android-x64",
    trusted_widgets={stamp.name: flutter_widget()},
    trusted_android={stamp.name: android_binding()} if mobile else None,
)

"""Bounded adapter experiment. Reject drift outside the reviewed parameter subset."""

import json
import sys
from pathlib import Path

# Only bridge primitives with an obvious asynchronous meaning.
WIDGETS = {
    "Center": {},
    "Opacity": {"opacity": "float"},
    "RotatedBox": {"quarterTurns": "int"},
    "ClipRect": {},
    "AbsorbPointer": {"absorbing": "bool"},
    "IgnorePointer": {"ignoring": "bool"},
    "Offstage": {"offstage": "bool"},
    "Directionality": {"textDirection": "direction"},
    "SizedBox": {"width": "float", "height": "float"},
    "GestureDetector": {"onTap": "tap"},
}
TYPES = {"direction": "Literal['ltr','rtl']", "tap": "Callable[[], None]"}
HEADER = """from collections.abc import Callable
from typing import Literal
from hug import ui
from hug.surface.extensions import Extension

"""


def generate(metadata, root):
    package = root / "hug"
    lib = package / "dart/lib"
    lib.mkdir(exist_ok=True, parents=True)
    python = stub = HEADER
    dart = """import 'package:flutter/widgets.dart';
Widget buildComponent(Map<String,dynamic> p, List<Widget> children, void Function(Map<String,dynamic>)? change){
  final child = children.single;
  return switch (p['widget']) {
"""
    for widget, props in WIDGETS.items():
        params = metadata[widget]
        selected = {"child", *props}
        if not selected.issubset(params) or any(
            not p["named"] or p["required"] and k not in selected
            for k, p in params.items()
        ):
            raise ValueError(f"Review {widget} constructor drift")
        schema = {"widget": "str"}
        values = [f"'widget': '{widget}'"]
        signature = ["child: ui.Node", "*", "key: str"]
        args = []
        action = "None"
        for name, kind in props.items():
            signature.append(f"{name}: {TYPES.get(kind, kind)}")
            if kind == "tap":
                action = name
                args.append("onTap:change==null?null:()=>change({})")
                continue
            schema[name] = "str" if kind == "direction" else kind
            values.append(f"'{name}': {name}")
            expr = f"p['{name}']"
            if kind == "direction":
                expr = f"TextDirection.values.byName({expr})"
            if kind == "float":
                expr = f"({expr} as num).toDouble()"
            args.append(f"{name}:{expr}")
        decl = f"def {widget}({', '.join(signature)}) -> ui.Node:"
        stub += decl + " ...\n"
        python += decl + "\n"
        if widget == "Directionality":
            python += "    if textDirection not in ('ltr','rtl'): raise ValueError('Expected ltr or rtl')\n"
        if widget == "Opacity":
            python += "    if not 0 <= opacity <= 1: raise ValueError('Expected unit opacity')\n"
        python += f"""    spec = Extension('sdk.sample', ('flutter',), {schema!r}, 'Requires {widget}', change={{}})
    return ui.custom(spec, {{{", ".join(values)}}}, child, key=key, on_change={action})

"""
        args.append("child:child")
        dart += f"    '{widget}' => {widget}({', '.join(args)}),\n"
    dart += "    _ => throw UnsupportedError('Outside reviewed SDK subset'),\n  };\n}\n"
    (package / "flutter.py").write_text(python)
    (package / "flutter.pyi").write_text(stub)
    (lib / "sdk_sample.dart").write_text(dart)
    (package / "hug-widget.toml").write_text(
        'contract=1\nname="sdk.sample"\npackage="sdk_sample"\n'
    )
    (package / "dart/pubspec.yaml").write_text(
        "name: sdk_sample\nenvironment:\n  sdk: ^3.14.0\ndependencies:\n  flutter:\n    sdk: flutter\n"
    )
    (root / "pyproject.toml").write_text("""[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"
[project]
name="hug-sdk-sample"
version="0.0.1"
[tool.setuptools]
packages=["hug"]
[tool.setuptools.package-data]
hug=["flutter.pyi","hug-widget.toml","dart/pubspec.yaml","dart/lib/*.dart"]
""")
    for widget, field in [
        ("LayoutBuilder", "builder"),
        ("FadeTransition", "opacity"),
        ("CustomPaint", "painter"),
    ]:
        print("Dart only", widget, metadata[widget][field]["source"])


if __name__ == "__main__":
    generate(json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]))

"""Run reviewed, byte-identical hug adapt drafts on the frozen CLI cases."""

import argparse
import ast
import hashlib
import json
import platform
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from importlib import metadata
from pathlib import Path

# Support python -I without importing from the caller's working directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import audit
finally:
    sys.path.pop(0)


# Review includes the complete saved file, including defaults and imports.
# A new generator or package version may need a new source review.
REVIEWED = {
    "idna.encode": "1923c153f4000011ff45d01d7675508b6be68e55e143f8ca2353c058661f6f40",
    "idna.decode": "1a4f235cc7c1ef443666b6db9770826da7466060894fbdf4fae9ec864a53aa66",
    "idna.uts46_remap": "344b88dc55cd12ac900d417bf06456cadf99fe1862700ce93cda37e242227683",
    "attrs.validators.ge": "0fc52bf09e162260f34d16094ac7fa94740ddf1acfe3dc979aa223d79d710562",
    "attrs.converters.to_bool": "fbeec097aa5d509635f534b88696617b0dc045490110a4cda4ebf5a28b820fc3",
    "PIL.ImageColor.getrgb": "1f9b4bae99dc956d84ddbf9a102ff40eb6d9ad31b321a44ebc249b812a2fdcda",
    "PIL.ImageColor.getcolor": "7dd34ca8e63d395f747adbbc42b6fc84c09301ca27d476e5ca0e41b6f889ffcd",
    "PIL.Image.new": "850923588ac871bceb39ffd1b9f7676194cbcc0c77d8e41e884e0ab1f7d093a5",
    "numpy.sqrt": "b5bc4f28aed597c67132e75cb09fdd0462727810eeaf82e08045014d90178fa7",
    "numpy.mean": "e2a49c7fa4fff9f2a1b60d4b7cf124f2e35b0dda0a9443b21fd887ad262054b8",
    "numpy.array": "bbc5226c92a8543355f36543950c58f61daf98a4b63a9559c60963e0bb715bee",
    "numpy.add": "f4d0bd8811146edeb90463fed875f12de7c5db2f97206fd5a680d392ca1cb252",
    "pandas.DataFrame": "b0e9208f2e9523ae8799c9b8715453645cedd9392da01884f9bb74433878bf8a",
    "pandas.to_datetime": "9bd20e4edadfac1a1511c7c4b6a96f26dcbd617bab926cf5d6fabb3cd8845214",
    "pandas.isna": "42446f39413111bc7bfa7f86ecc51a22af0ec0d0945e1f326a8e6542594c47e1",
    "dateutil.parser.isoparse": "71216dd734f58f8787377469fdcfde5884f9f46f8dc6dd13e71239450bcfdc7c",
    "dateutil.parser.parse": "bf59fb57f26898be3254656f756d517fb14392865de497578e3cf810191e7eb8",
    "dateutil.easter.easter": "ba7b2553a52353539be855d4d948109e4a8383aabfadbd8f63054117194f1e43",
    "yaml.safe_load": "e18e63f8721d26528d0c52190dc83e1bed00f4cb107415f2985cbc5c8ad2114e",
    "yaml.safe_dump": "c7d3dab422079cd043625d1a598382a33966e6e08d4e540eac089d4a889b7c9a",
    "packaging.version.parse": "e0b62239624e7f42477e5705f1ae44c72a26c0a75412d670bd6eb968d7c41fbd",
    "packaging.version.Version": "09656bd3f9e96b3b47df60411dbd150b80fcdf317677407425dbd476e2a133d4",
    "packaging.utils.canonicalize_name": "d76106c25571b257c675896f5a69db3bc330ff82653f8b462c8ab8ba44df513b",
    "humanize.intcomma": "c0297d024c435b8cb74d88bc5ea1b441c29cd94b1b5dae8b8b5c625e15703da5",
    "humanize.naturalsize": "9bd93a6e9001f1ddfddfca06f8712e2bcfd1928cf04a087a8e787c2fca391449",
    "humanize.ordinal": "ac9d7bd691d6b8da989eca3f8f8a4f0264bec817fe724c9a1edf35f70ed3bf73",
    "more_itertools.chunked": "dc3722b4f6a2c4e13e5be3e68a1f3b2aaa27457191b6693aab0c267e6bbae4b6",
    "more_itertools.first": "620b3c5b369d134000c28a1fab1bdb89978cfb17df33d21f0f52d65222862b1b",
    "more_itertools.distinct_permutations": "fc168bd44d89de97e4c37b1da385610e2f027961abb1d070b9c22379d764e4f3",
    "toolz.frequencies": "3516c0855694dc79d4dd1e95fa15aab7107ec2b2687971d98aa26a72cb15e6f1",
    "toolz.merge": "69ae60fa29ab41d5bd0a26aa26da1a313e2816644fc426bddec62344a99658c3",
    "toolz.partition_all": "4f7a2b8f59b1925756f0de1c8ef27ff1b51b0c9004225d2fff83af8573b53c1a",
    "babel.numbers.format_decimal": "dba63e0a54452d354c9a845852fdfd8dc2e7f1f94b7ba61ed400e122bb14de55",
    "babel.numbers.parse_decimal": "d6a6c772853b577e20ab8ed464ad6e31f030999b137bcb94e6d3e5395da2a696",
    "babel.core.Locale": "0db28ef908cd6fb896c3924bd2dd2238884e671b42edaaf58976ee767516e154",
    "pint.Quantity": "4f6a0d98420265009b1e306cbf00bb65c7b852a0a644996d1b1cfe6f70a28daa",
    "msgpack.packb": "41c12038ffb74598a78f35c07816aaa072caef5e44a7e17d741c770bd54456c8",
    "pendulum.date": "72b51a6b637b35471e03ee4eb61618f68f5eeac85b47d4576f0d9f8fdef93429",
    "pendulum.duration": "d8857393fadcfc9bc2c2eca27ce8a9e6164d83e2c3c3b573d3ccd8faab943660",
    "pendulum.parse": "b7340be960955a5d0e542c021bd9407695b83455d602d09049d4970af72b55f7",
    "rich.markup.escape": "b56577a9a27c7edc137307562ea4bd141848e563afc63166852966bd83066d9e",
    "rich.text.Text": "64de4b09a624b9a6c839c385c5ca10c4e9621012b141a179a504f628eb9bc4ff",
    "rich.color.Color.parse": "fb6fb60910b31579a74e9c2482e5486ba0ecdbbcdad8488b583ebdffb75e7f37",
    "bs4.BeautifulSoup": "17c70b4e8337fce4a299278cb4b82aeb50c504aec02027ca126cce59a237a51a",
    "bs4.dammit.UnicodeDammit": "ea50b7619e8e38889becd19367af399d5d4e7f9e22011bf67850a54b048daa78",
    "pydantic.HttpUrl": "eb47771efc2afae508474e7859a4ba5d15c999db8396f773ae9e04331ad33266",
    "jinja2.Template": "24a871a3425d596475c1d0a192dcc9858827caaf1c979ce8aa30f43e9eae65ce",
    "jinja2.utils.url_quote": "3d5499fc40ba00c6d9fc8030d0099c1a2b9e002b4c9aa3dc5cd86753f1f0d194",
    "tomlkit.parse": "0d4eac56a36350a4b8f678181d099061c87eb4cd416f9a8c3eb3bcee0b133883",
    "tomlkit.dumps": "7580758ca3c76edf41c5daf4a52714333ee0a90589cd4cc1d68ab192596cfdf5",
    "tomlkit.string": "ba6e73c19c9f8437bdfe3435d45165466672d9ee073d285d679fd89cbc73ff54",
}

SELECTED = {
    "attrs.validators.ge": (
        ["--json-input", "val", "--result", "text"],
        "4072007222fc91ae3af925e46c87d3d262654d75a0895517b9ed9f44e40aa628",
    ),
    "msgpack.packb": (
        ["--json-input", "o", "--bytes", "hex"],
        "b4b7b042b3de6f704a7662df7949da7deca0d0f36a3727f1c46017944de7537a",
    ),
    "yaml.safe_dump": (
        ["--json-input", "data"],
        "8ad01cc7f1c636b063192b64610ae9185dd20c076876acbfb348fa229fe94600",
    ),
    "more_itertools.first": (
        ["--json-input", "iterable"],
        "1c974547dbfc0943b09a9651fe57ee1f98cb76100633dc961ff02e3cad805f85",
    ),
    "toolz.partition_all": (
        ["--json-input", "n", "--json-input", "seq", "--result", "items"],
        "72c41f41d1ff6f3f9c7309880339d8ff434111fbcb53c72a63f764ae2590aa85",
    ),
    "pandas.isna": (
        ["--json-input", "obj", "--result", "array"],
        "3f2cb50529b09bf61fa4dc444afb257ea40adbdaae250273896959ef5f0a759f",
    ),
    "pandas.DataFrame": (
        ["--json-input", "data", "--result", "columns"],
        "0ff7f819516f1310951f60af1e6c66012de0cc27701a01518fe9fbba4ebb40cb",
    ),
    "numpy.array": (
        ["--json-input", "object", "--result", "array", "--required-only"],
        "37bf169eb2ef283309d842346e2df3a40966be443b0e6896d5b9485661623d7f",
    ),
    "numpy.add": (
        ["--result", "array"],
        "c8728e7b721bc1b0be1d91e78c2d03d5b08f1dbc48da4422ecc39c7b94891a3c",
    ),
    "numpy.mean": (
        ["--json-input", "a", "--result", "text"],
        "77b2f56bc810f9db6f8b6a285871c148e46a59722b4748db2ba3f7a43aaa9b46",
    ),
    "tomlkit.string": (
        ["--result", "text"],
        "67f27ffcec002f3858260faae2dc404b60da2a7bafa325ec98e6558bbd6d661e",
    ),
    "tomlkit.parse": (
        ["--result", "text"],
        "00637291525361c7fcff5f26b51fc49b214157eb9d439a4644d0416f49d1889c",
    ),
    "pydantic.HttpUrl": (
        ["--result", "text"],
        "21b3d1e9dc74bcd22ec5efbb6e2847cce45628ad170ff05b73f9364b2bd235ac",
    ),
    "bs4.BeautifulSoup": (
        ["--result", "text"],
        "5c9a5a7d0d698d162da803220e4b9554339e69cd7c1e65c5c8410ad3dbc804dc",
    ),
    "rich.text.Text": (
        ["--result", "text"],
        "ae22162984472f67d520d12617db27685fa0e239d88712b366e9641c7a0573fc",
    ),
    "pendulum.parse": (
        ["--result", "text"],
        "8a72f54bc4060e83ec85e345b009766faf461311887881ddf22b6a8409da0801",
    ),
    "pendulum.duration": (
        ["--result", "text"],
        "5f467f1a30073687ad05b5508dd1ff8fb8b44477ba0483a08d5138777d111622",
    ),
    "pint.Quantity": (
        ["--result", "text"],
        "1bc72b2d654c866a9bd37580af1d3f524be9de59d999357200492e51b9921f93",
    ),
    "babel.core.Locale": (
        ["--result", "text"],
        "67d44b4ad66ee9106d9392b3233df3442e5d1883d45eabc7efd30d6f03756dfe",
    ),
    "packaging.version.parse": (
        ["--result", "text"],
        "8915fa523215bddc8e135b03ba4a49659c53c5603654bc4767195ef5e431206e",
    ),
    "dateutil.parser.parse": (
        ["--result", "text"],
        "c07a6bb61ab5df1cb124a62760dfc0b3d72386fbc642c08be8d7896e013ed961",
    ),
    "pandas.to_datetime": (
        ["--result", "text"],
        "255814d79e5993da8f2cfb25b160071e6778984a8de007ed2e623a9dfe010a03",
    ),
    "numpy.sqrt": (
        ["--result", "text"],
        "83b7218c5adb2ebb018323c0147dd3ae505ee97cc7493e02c07e1c7a68a6a8c1",
    ),
    "idna.encode": (
        ["--bytes", "ascii"],
        "79f5dd7bd45a60a36b7339fe85f1236a00801879f02740112b3b047e7f2c7190",
    ),
    "rich.color.Color.parse": (
        ["--field", "name"],
        "c0b2d5fdfc82e6826eaea29a1546ef989d36bedd6be2da4fe318ecb817f66390",
    ),
    "bs4.dammit.UnicodeDammit": (
        ["--field", "unicode_markup"],
        "708e607c6306695587fcdfab964b3b1ed8bfd3e32277b1df1b24ec65dfae16be",
    ),
    "dateutil.parser.isoparse": (
        ["--result", "text"],
        "e8115956dbc9a70daddf21ea282e3e8fa43d1ba4e5fedb0afd8c24719a668ca1",
    ),
    "packaging.version.Version": (
        ["--result", "text"],
        "4f1fd009d24bb99dd0bfa1a9b6de97963f28c0407bba6ea76d85ff79be0a8754",
    ),
}


def arguments(name, values):
    """Bind the unchanged inputs to reviewed generated signatures."""
    if name == "toolz.merge":
        return ["--dicts", json.dumps(values)]
    if name == "more_itertools.distinct_permutations":
        return [json.dumps(values[0])]
    if name == "bs4.BeautifulSoup":
        return ["--markup", values[0], "--features", json.dumps(values[1])]
    options = {
        "PIL.Image.new": ["color"],
        "pandas.DataFrame": ["data"],
        "babel.numbers.format_decimal": ["format", "locale"],
        "babel.numbers.parse_decimal": ["locale"],
        "babel.core.Locale": ["territory"],
        "pendulum.duration": ["days"],
        "rich.text.Text": ["text"],
    }.get(name, [])
    args = audit.cli_args(values)
    start = len(args) - len(options)
    bound = args[:start]
    for option, value in zip(options, args[start:], strict=True):
        bound.extend(["--" + option, value])
    return bound


def matches(name, output, expected):
    # Local CLI prints structured values as compact JSON without a result
    # envelope. Do not interpret scalar-looking strings as typed evidence.
    if output.rstrip() == expected:
        return True
    if name == "attrs.converters.to_bool" and output == expected.lower():
        return True
    if expected.startswith(("{", "[", "(")):
        try:
            value = json.loads(output)
        except json.JSONDecodeError:
            return False
        if isinstance(value, (dict, list)):
            return audit.semantic_match(name, value, expected)
    return False


def invoke(name, source, target, args, expected):
    # Only carry the reviewed bytes into the execution directory.
    with tempfile.TemporaryDirectory() as directory:
        Path(directory, target.split(":")[0]).write_bytes(source)
        output, error = audit.command(directory, "run", target, *args)
    return {
        "run": [target, *args],
        "cli": error is None,
        "output": output,
        "error": error,
        "match": matches(name, output, expected) if error is None else None,
    }


def adapt(name, values, expected, flags, reviewed):
    filename = name.replace(".", "_") + ".py"
    row = {
        "flags": flags,
        "generated": False,
        "reviewed": False,
        "cli": None,
        "match": None,
    }
    with tempfile.TemporaryDirectory() as directory:
        _, error = audit.command(directory, "adapt", name, *flags)
        path = Path(directory, filename)
        if error or path.is_symlink() or not path.is_file():
            return dict(row, error=error or "Expected a regular saved Python file.")
        source = path.read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    row["source_sha256"] = digest
    try:
        module = ast.parse(source)
    except SyntaxError as exc:
        return dict(row, error=str(exc))
    function = name.split(".")[-1]
    if not any(
        isinstance(f, ast.FunctionDef) and f.name == function for f in module.body
    ):
        return dict(row, error=f"No top-level function {function}.")
    row["generated"] = True
    if digest != reviewed:
        return dict(row, error="Source requires review before invocation.")
    row["reviewed"] = True
    row.update(
        invoke(
            name, source, f"{filename}:{function}", arguments(name, values), expected
        )
    )
    return row


def probe(case):
    package, name, values, expected = case
    default = adapt(name, values, expected, [], REVIEWED.get(name))
    selected = (
        adapt(name, values, expected, *SELECTED[name]) if name in SELECTED else None
    )
    # Independent hand-written control from audit.py, never a generated win.
    source = audit.wrapper(name, values)
    manual = invoke(
        name, source.encode(), "file.py:probe", audit.cli_args(values), expected
    )
    manual["source"] = source
    return {
        "package": package,
        "target": name,
        "inputs": values,
        "expected": expected,
        "default": default,
        "selected": selected,
        "manual": manual,
    }


def summarize(rows):
    counts = {}
    for mode in ("default", "selected", "manual"):
        cases = [r[mode] for r in rows if r[mode] is not None]
        keys = ["cli", "match"]
        if mode != "manual":
            keys.extend(["generated", "reviewed"])
        counts[mode] = {
            "cases": len(cases),
            **{key: sum(case[key] is True for case in cases) for key in keys},
        }
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=3)
    options = parser.parse_args()
    expected = json.loads((audit.ROOT / "expected.json").read_text())
    cases = [
        (pkg, name, values, expected[name])
        for pkg, group in audit.targets().items()
        for name, values in group.items()
    ]
    with ThreadPoolExecutor(options.jobs) as pool:
        rows = list(pool.map(probe, cases))
    report = {
        "manifest_sha256": audit.DIGEST,
        "python": platform.python_version(),
        "adapt_sha256": hashlib.sha256(
            Path(metadata.distribution("hug").locate_file("hug/_adapt.py")).read_bytes()
        ).hexdigest(),
        "cli_sha256": hashlib.sha256(audit.HUG.read_bytes()).hexdigest(),
        "packages": {d.name: d.version for d in metadata.distributions()},
        "counts": summarize(rows),
        "rows": rows,
    }
    options.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    )
    print(json.dumps(report["counts"]))


if __name__ == "__main__":
    main()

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
    "attrs.validators.ge": "70f9053a5cd7fda5667162676262c3678f8b35d2454767cf3e8f714d37ee5968",
    "attrs.converters.to_bool": "93cb5460412843afe1fca4a84da4c5665224b2f63c02275bf86da32150eb1a29",
    "PIL.ImageColor.getrgb": "163c854e65299cbe2169c5929f83c61c249534f1356ae4e51604a876bcc89f18",
    "PIL.ImageColor.getcolor": "43b200166ffb29f2a0bdc5e5b61349b7387dc0f1831622d58f32398543665672",
    "PIL.Image.new": "0b723d6fb91ae83a43fdb1df874f25246d8f15afb9b1b8bf4b29a8eba1f8e306",
    "numpy.sqrt": "5d9908711288dd06645c4941e0b432f67f0304e413a26d4994c7da6a64efd9d0",
    "numpy.mean": "e5daa3b33f2b7a8dd3fc59c5270b6afc2fbdbe7c365cfa1c45cc720ae1c67f67",
    "numpy.array": "be29c805567aa72f66f29e609387f25cc61d3e35f281bf74973fcf03ad2b5ef4",
    "numpy.add": "549333bc5777fbcc1753d19bdbb2536d9399d325133dfb8c42614e5898b6368b",
    "pandas.DataFrame": "2a80500441aa2fdcf348cbbb2fe8ff2f33a5220fdc68be1bdec016950e499f63",
    "pandas.to_datetime": "a7b5a9e4649174f3391951295df24e1fd9d5e7cf6c037e4416051e5806065f4d",
    "pandas.isna": "49878b35f3d2899a1c1bdeae954afcc2161225e3aad405dfa1f9e826db8b934a",
    "dateutil.parser.isoparse": "71216dd734f58f8787377469fdcfde5884f9f46f8dc6dd13e71239450bcfdc7c",
    "dateutil.parser.parse": "63c28e0271a6e6210f7c2a4648656d87377a25c798000a2a628d2ca29adea4d0",
    "dateutil.easter.easter": "ba7b2553a52353539be855d4d948109e4a8383aabfadbd8f63054117194f1e43",
    "yaml.safe_load": "edf8f079b1c6972490f81c6a7ddbad3a0f2b877e8706e649e857269ac916c097",
    "yaml.safe_dump": "1e756f57653b8b93b53d6ac0a2ab2b2b0ce9253f202990fc64ef9216eefb3449",
    "packaging.version.parse": "fce49cbda6935e9ed07d114b30addc0631e6db5dea79f2a8e4293bd36f80e16e",
    "packaging.version.Version": "97b016476919b7847044ddc68dcffdad986ad168dfeec0283c712c627fd5d6f2",
    "packaging.utils.canonicalize_name": "a3d903a18376829251824c4cf73e8043f5ffdb76f4327ba312684e0e20bb92c8",
    "humanize.intcomma": "b6a2f09d0bea347cc589ba058e0dd82048ee174f74a60498f30c83bf774e4053",
    "humanize.naturalsize": "b5b38c94ed20321630676226288c6dc30780c52123404956f3a61c901ccc79cf",
    "humanize.ordinal": "bf0d733fdc0bee87918f5458e886549fb595b5acd8a5197243d77bda43b33cd6",
    "more_itertools.chunked": "dc3722b4f6a2c4e13e5be3e68a1f3b2aaa27457191b6693aab0c267e6bbae4b6",
    "more_itertools.first": "7d32aa88ae55e61b41a8b7121dfa1dfea2e5987f19483b2189ea598eb343eb76",
    "more_itertools.distinct_permutations": "fc168bd44d89de97e4c37b1da385610e2f027961abb1d070b9c22379d764e4f3",
    "toolz.frequencies": "f854e93166e6253590f81eb6dce65af024d89b7e117e3ff58285f25c0e159f73",
    "toolz.merge": "664da06bf21d8fa5a07a56fd72397966de6da87f332013bec06c7f7191e7b206",
    "toolz.partition_all": "9ebd821aa9018996a3dad3a6c91f4aa713e6c101f8469e99286f972c02c01e81",
    "babel.numbers.format_decimal": "ab491d06a1e0fc5fc6d612657e616f71dcff2c54f1efa7346ed26cc4abf78865",
    "babel.numbers.parse_decimal": "d6a6c772853b577e20ab8ed464ad6e31f030999b137bcb94e6d3e5395da2a696",
    "babel.core.Locale": "5c67a141556347e586a0892bf571ae3f31755cddd43b45644f72764e3d80146a",
    "pint.Unit": "bfd846d09871d9aac5d191f6fd15998680b72218aae02877ad54f4e2e6b0b604",
    "pint.Quantity": "c9eab1e6e56ecc24d404c91e6557326f09cd930b6a5d95b6d27afe33ba5fe36f",
    "msgpack.packb": "e09ef468c7aeb239837def4302f11be0a6437a634628b2195ae8befdefdecb2e",
    "pendulum.date": "72b51a6b637b35471e03ee4eb61618f68f5eeac85b47d4576f0d9f8fdef93429",
    "pendulum.duration": "50fe0ead4f24dfb24b21cb02dcc365d136a38443ef9672c64cd5cf6695c94e2a",
    "pendulum.parse": "d195c3c0f3d7f4f270481c3fb5437d39f86434e9416bc20a60496666fe2f2cf9",
    "rich.markup.escape": "b56577a9a27c7edc137307562ea4bd141848e563afc63166852966bd83066d9e",
    "rich.text.Text": "5ea7718671b023bd923473f6253f51b36d305c7f63c5404500a08c4bfb878a0f",
    "rich.color.Color.parse": "cd36f7262546293fa7de0d38d5162832dc6dfabd095cf8dc978e8145461df468",
    "bs4.BeautifulSoup": "6237cf498e727d32655771ab8060c0d8df20eb2520d644573ea4745296c771d3",
    "bs4.dammit.UnicodeDammit": "8ce01c12f5886c0271f3c8d03ebc41197bddcfdff26f6cc9c23e8ff04bb37d71",
    "pydantic.HttpUrl": "a3223a101263fe39509ef400332015e49f8612096d6bec0910735540fe732598",
    "jinja2.Template": "841cae10b17a47ce34bbb64426b311baefad63bee51f6dc8da5694cdacb96c14",
    "jinja2.utils.url_quote": "eadd489c18427b2522f53058a65aee39ecbb9acea435f18cf88e1befe50081d1",
    "tomlkit.parse": "e48e3c175a364ee94f926fcf57369f7b7ddf88667eca2b9d88c02103f79a7d48",
    "tomlkit.dumps": "7580758ca3c76edf41c5daf4a52714333ee0a90589cd4cc1d68ab192596cfdf5",
    "tomlkit.string": "982c8ed936abaf223e790eec9f316f53284ff0ce2e333501699907a69765ec0e",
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
        "c9f5b3f537cc7e52d04049a8acb906e754b0bd5d0b923aaade23a72637c30c08",
    ),
    "more_itertools.first": (
        ["--json-input", "iterable"],
        "f0d866090a08213faba678650d339141bb5404f95f6c7d040bea51ef385fb0df",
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
        "1a49d5f5abb34de77a911f4d565b9527e509d983110e06eb9d88e4c262cb7c14",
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
        "ac5a8f0fb157479c2f0e2e8b7258924ca2e421a44ea4a92158dcfb63fb211d85",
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
        "94af1efa335e6eb1e27a8f20e95f96ef613126429e15c11dace6dac64bfe06c9",
    ),
    "pandas.to_datetime": (
        ["--result", "text"],
        "e63187daa0ea0a500f7fb3807160642cc1eee90246323f76bc672d38f093b3a1",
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


def adapt(name, values, expected, flags, reviewed, *, bound_args=None):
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
            name,
            source,
            f"{filename}:{function}",
            arguments(name, values) if bound_args is None else bound_args,
            expected,
        )
    )
    return row


def probe(case):
    package, name, values, expected = case
    default = adapt(name, values, expected, [], REVIEWED.get(name))
    selected = (
        adapt(name, values, expected, *SELECTED[name]) if name in SELECTED else None
    )
    # Keep the constructor-only and explicitly selected conversion measurements
    # intact. A further, separately reported arm can use a generated method
    # with the same receiver and context used by the handwritten control.
    method = None
    if name == "jinja2.Template":
        method = adapt(
            name + ".render",
            values,
            expected,
            ["--construct"],
            "bbc52d26862f262e24934975bd3c3317805d5c5fd24cfc5620bc6e07fba71a1f",
            bound_args=[*values, "--args", json.dumps([{"name": "Ada"}])],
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
        "method": method,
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
    for modes in (("default", "selected"), ("default", "selected", "method")):
        counts["_or_".join(modes)] = {
            "cases": len(rows),
            "match": sum(
                any((row.get(k) or {}).get("match") is True for k in modes)
                for row in rows
            ),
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

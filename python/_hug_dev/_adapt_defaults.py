"""Small reviewable result conventions for statically identified library types.

An annotation informs a proposed source edit only. Never use this table for
live object access, public exposure, or decisions about execution authority.
"""

# Conversions apply to a family of return types, including factories. Leave
# unrecognized types unchanged even when the class name looks familiar.
_TEXT = {
    "babel": {"Locale"},
    "packaging": {"Version", "Requirement", "SpecifierSet", "Specifier"},
    "pendulum": {"Duration", "Date | Time | DateTime | Duration"},
    "pydantic": {"HttpUrl", "AnyHttpUrl"},
    "pint": {"Quantity", "Unit"},
    "bs4": {"BeautifulSoup", "Tag", "NavigableString"},
    "rich": {"Style"},
    "tomlkit": {"String", "TOMLDocument"},
}


def defaults(module, form):
    """Return a proposed conversion and JSON fields, with no library imports."""
    package = module.partition(".")[0]
    hint = form["returns"].strip("'\"")
    if hint in _TEXT.get(package, ()):
        return {"result": "text"}
    if package == "PIL" and hint in ("Image", "Image.Image"):
        return {"result": "image"}
    if package == "rich" and hint in ("Color", "Text"):
        return {"field": "name" if hint == "Color" else "plain"}
    if package == "bs4" and hint == "UnicodeDammit":
        return {"field": "unicode_markup"}
    if package == "numpy":
        if form.get("instance_type") == "numpy.ufunc":
            return {"result": "array"}
        if hint.startswith(("NDArray[", "numpy.ndarray[")):
            # Let NumPy select dtype, order and the default copy policy.
            first = next(iter(form["parameters"]), None)
            if (
                first
                and first["required"]
                and first["annotation"] in ("Any", "ArrayLike")
            ):
                return {
                    "result": "array",
                    "json_inputs": [first["name"]],
                    "required_only": True,
                }
    if package == "pandas" and hint == "DataFrame" and form["kind"] == "class":
        fields = [
            p["name"]
            for p in form["parameters"]
            if "dict[" in p["annotation"] and "ListLike" in p["annotation"]
        ]
        if fields:
            return {"result": "columns", "json_inputs": fields}
    return {}

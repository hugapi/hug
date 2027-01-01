# Hug NumPy

Install the local Hug wheels from the same checkout as this example.
The formatter API first appears at 9d79ca1e6. Earlier wheels have the same
version number. Use a fresh Python 3.12 environment from the repository root.

```sh
python -m pip install ./packages/core ./packages/cli ./packages/http ./packages/mcp ./packages/tui
python -m pip install build jsonschema
work=$(mktemp -d)
cp -R extensions/numpy "$work/provider"
python -m build -o "$work/dist" "$work/provider"
python -I tools/check_extension_boundaries.py "$work/dist/*.whl" "$work/dist/*.tar.gz"
cd "$work"
python -m pip install dist/*.whl
python -I provider/examples/station.py show
python -I provider/examples/station.py export
python -I -m unittest discover -s provider/tests
python -m pip uninstall -y hug-numpy
```

## Choose a scope

Call `hug_numpy.install(app)` once on a fresh `hug.Group()` before adding
routes or commands. See [the greenhouse](examples/station.py). Both commands
call the same ordinary function. Export includes two rows of temperatures.
Show adds the shape and dtype. Neither exposes the probe serial number.

For a standalone tool or form, apply `@hug_numpy.numpy_output()` to the
handler before registering it. This attaches formats wherever that function
is used. Direct calls still return the original values. The manifest advertises
the decorator for full Hug installations. Importing the package registers
nothing and loads NumPy only when you opt in.

To write a provider, register an exact foreign type with
`app.format(Type, to="structured", opaque=True)`. Hug passes that original
value to trusted code. Validate it before conversion and annotate the return
type for projection and schema generation. Add a text converter for a human
view or a JSON converter for one serializer. The second group in
[the tests](tests/test_numpy.py) deliberately publishes only the shape.
Use a fresh group if setup fails, since separate registrations are independent.

## Contract

* NumPy 1.26 through 2.x, ordinary ndarrays of rank zero through three.
  A scalar array becomes a scalar. Other arrays become nested lists.
  Empty axes lose trailing shape information in JSON. Text preserves shape.
  The schema describes possible ranks and scalar types, not rectangularity,
  dtype or per-value limits. Use concrete scalar annotations and `np.ndarray`.
* Booleans, fixed-width Unicode, signed and unsigned integers within
  ±(2⁵³ − 1), and finite float16/32/64. Conversion preserves the actual
  binary value, so float32 can show more digits. Use explicit application
  strings for exact large identifiers. Bytes, complex numbers, temporal,
  object and structured arrays, extended precision and subclasses are
  unsupported. Object elements are never inspected.
* Each array allows 10,000 entries per level and 1 MiB of logical storage.
  Unicode scalars have the same byte limit. These are per-value bounds.
  Applications must bound the number of arrays they expose. Select public
  fields and authorize the handler independently. Projection failures withhold
  the result and do not imply it is safe to retry.
* UI and terminal views fall back to text. There is no chart, interactive
  grid or binary transfer. MCP uses the handler decorator and provides both
  structured output and a text view.

Inspired by [preconvert_numpy](https://github.com/timothycrosley/preconvert_numpy).

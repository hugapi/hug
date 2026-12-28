# Audit the standard library explorer

Install a local wheel in a clean CPython 3.12 virtual environment. Unset
`HUG_STUB_PATH` for the bundled Typeshed comparison. Run from the repository
root with the environment's interpreter.

```sh
python -I benchmarks/stdlib.py > coverage.json
python -I benchmarks/stdlib.py --exercise > verified.json
python -I -m unittest discover -s tests -p 'test_stdlib*.py'
```

The default command requests the module list and each available description
from the local explorer. It never requests a run. Use `--static-only` to omit
the explorer checks. `--exercise` requests execution for 12 fixed
data-only examples covering arithmetic, dates, text, JSON, counting,
path manipulation and combinations. A missing inventory entry, unclassified
unavailable module, failed description request, unexpected exception or
failed example causes a nonzero exit. Read `errors`, individual module
`diagnostics` and `execution` before comparing totals.

## What counts

The interpreter supplies the top-level denominator through
`sys.stdlib_module_names`. The catalog includes private modules and unavailable
platform names. It walks regular packages under interpreter roots, skips
symlinks and records built-in and frozen origins. A located module can still
fail to load, for instance if a native dependency is absent. Zip imports,
custom loaders, namespace packages and dynamic submodules are outside the
file scan.

Two views use the same independent set of candidate names. The audit scans
public function and class declarations in source and version-filtered stubs,
including methods, conditional branches and declarations absent from
`__all__`. These last two groups can make the denominator larger than the
real exported surface. Inherited members, generated attributes, properties,
private names and imported aliases without declarations are outside it.
`missing_candidates` lists each difference by module. `unresolved_exports`
lists literal exports without a resolved declaration. A missing declaration
for an extension cannot be counted by this method.

`callables` counts every displayed function, method and class by public path,
including re-exports. `signatures` counts one displayed signature per path.
A class needs an explicit initializer or allocator. Overloads are preserved
as alternatives. The suggested form favors fewer callback or class
parameters, then fewer literal or None-only hints, byte inputs, mapping
protocols and required fields. Wider forms win remaining ties, then the
first declaration. A user can select a different overload. A signature is `typed` if any input or result has an
annotation, including Any. The synthetic class result is excluded. A complex
type here means any annotated spelling outside a short scalar list recorded
in the JSON.

`forms` counts signatures retaining all required inputs with controls for
every displayed field. Optional Python objects can use defaults. This includes
zero-input operations and read-only previews. `enabled_forms` additionally
requires that the explorer allows a run. Neither count verifies rendering,
conversion or runtime behavior. Only the examples verify calls. The
source-only comparison uses the same form builder with stubs disabled.

## Installed-wheel observation

With integration revision `55016331` and the updated audit on CPython 3.12.16, Linux x86-64, the
explorer listed all 301 top-level names. Across 664 entries, 653 were located,
11 were classified unavailable and 55 located modules had no static public
symbols. No description request failed. All 12 reviewed calls passed.

| Measurement | Source only | With bundled stubs |
| --- | ---: | ---: |
| Candidate paths found out of 12,020 | 7,984 | 10,857 |
| Callable paths including re-exports | 11,405 | 16,722 |
| Resolved signatures | 10,421 | 15,314 |
| Signatures with annotations | 175 | 12,700 |
| Signatures with stub annotations | 0 | 12,618 |
| Control descriptions | 10,421 | 14,869 |
| Enabled forms | 238 | 489 |

| Module kind | Callable paths | Signatures | Typed | Enabled forms |
| --- | ---: | ---: | ---: | ---: |
| Source | 12,297 | 11,252 | 8,966 | 316 |
| Package | 1,806 | 1,690 | 1,512 | 46 |
| Built-in | 981 | 867 | 858 | 20 |
| Extension | 992 | 914 | 882 | 107 |
| Frozen | 646 | 591 | 482 | 0 |

The JSON also breaks out constructors, method kinds, constants, overloads,
untyped signatures, complex inputs and complex outputs. Missing counter keys
mean zero within a measured group. Keep the JSON with the tested wheel
revision as the reviewed execution list and interpreter builds change.

## Expanded comparison

Run `python -IB benchmarks/stdlib.py --expanded > expanded.json` with the
installed interpreter. This includes the original twelve examples. Use
the same list on both installations, including unavailable targets. The
command writes the full report and exits nonzero for any gap. It requests
runs only for explicitly listed examples with enabled forms. The status
separates missing symbols, description errors, disabled forms, run errors,
truncation and mismatches. A pass requires the expected JSON value,
including nested scalar types. Bytes and several objects use the explorer's
text representation. A successful result does not establish correct
behavior for other arguments. Counts include method and property journeys.
`rendering` is null because these requests do not exercise a renderer.

On the previous installed candidate (core `42ee34ba`, Linux CPython 3.12.16),
52 of 121 examples passed in 39 of 107 modules. All 69 remaining examples
were disabled. The original totals above reproduced exactly. The 16,722
callable paths split as follows.

| Kind | No signature | Incomplete controls | Async | Awaiting review | Enabled |
| --- | ---: | ---: | ---: | ---: | ---: |
| Class | 1,408 | 34 | 0 | 1,268 | 35 |
| Function | 0 | 140 | 16 | 3,699 | 306 |
| Method | 0 | 268 | 148 | 9,075 | 130 |
| Class method | 0 | 3 | 0 | 112 | 18 |
| Static method | 0 | 0 | 0 | 62 | 0 |

`eligibility` and each module's corresponding groups partition callable
paths by first blocker in the default suggestion. Missing signatures take
precedence, then missing previews and incomplete controls, followed by
declaration and explorer restrictions. Raw reasons are counted separately.
Shapes use the first applicable group among unresolved, zero inputs,
variadic, keyword-only, positional-only and ordinary. Overloaded paths
also appear in a separate overlapping group. Disabled method previews can
omit constructor fields. Complete controls therefore give an upper bound
on opportunities for review. They cannot establish safe effects or even
that a receiver can be built. The source-only view describes suggestions
without stubs. Execution always uses the installed explorer.

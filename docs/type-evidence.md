# Read generic annotations without importing a package

In the adjacent stub for `more_itertools.more.distinct_permutations`,
the iterable parameter uses a type variable shared with the return type.
The [static catalog](type-intelligence.md) keeps the original annotation
and adds evidence to the parameter.

```json
{
  "annotation": "Iterable[_T]",
  "type_variables": ["_T"],
  "aliases": [{"name": "more_itertools.more._T", "source": "adjacent"}]
}
```

Read `resolved` when present, otherwise `annotation`. Match the element
identifier against that field's `type_variables` list. A missing list means
there is no verified free variable to use. Each overload and its
`return_type` carry their own evidence. A string is one possible iterable
of characters. The application still chooses what to accept and when to
run a function.

## How aliases bind

```python
from typing import TypeAlias, TypeVar

T = TypeVar("T")
Pair: TypeAlias = tuple[T, T]

def pack(rows: list[Pair[int]]) -> Pair[str]: ...
```

The parameter resolves to `list[tuple[int, int]]`. The alias entry records
the qualified name of `Pair`, its declaration source and `arguments` equal
to `["int"]`. Neither occurrence of the substituted `T` remains free.
The reader resolves arguments in the caller's module and the alias body in
its defining module. Explicit imports and re-exports can link the two.
Legacy aliases bind in first-use order. Python 3.12 and later also support
simple `type Pair[T] = tuple[T, T]` declarations in declared order.

A recognized `TypeVar` with a bound or constraints contributes a display
hint and a `bound` string or `constraints` list on its alias entry. An
unresolved identifier, a spelling shared by different declarations, or
a constrained variable cannot establish a free element type. For a
parameterized record such as `Record[int]`, `structures` shows the
declaration source, kind and public field annotations as written.
A field declared as `T` stays `T` in that sketch.

## Limits

Use the original annotation when expansion fails. Unsupported cases include
substitution through bounded or constrained parameters, variadic type
parameters, unknown factories, dynamic expressions and recursive aliases.
The reader does not check subtype compatibility, infer relationships across
calls or specialize inherited fields. Expansion has a 128-step budget per
hint, including reused argument trees, with a nesting limit of 16 and a
2,048-character limit on annotation input and resolved text. The installed
catalog reads at most 32 additional type modules per description. These
hints grant no authority to import, construct or execute anything.

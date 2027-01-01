# hug

The core of Hug: what a Python function means, checked and described once. It
is small, written in Python alone and depends on nothing.

```python
import hug


@hug.local
def book(*, seats: Annotated[int, hug.Range(ge=1, le=8)], name: str) -> str:
    """Book a table."""
    return f"{name}: {seats}"
```

`book(seats=9, name="Ada")` raises `hug.InputError`. `hug.describe(book)`
returns the inputs, rules and examples as plain data. Install `hug[cli]` to
offer the function as a command.

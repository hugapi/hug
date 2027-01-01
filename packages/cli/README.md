# hug-cli

Offers a Python function as a command. Install it as `hug[cli]` and write
`import hug`.

```python
import hug


def quote(item: str, *, units: int = 1) -> str:
    """Price an order."""
    return f"{item}: {units * 3}"


main = hug.Command(quote, result="print").main
```

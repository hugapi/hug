# Save a completed async call as a Python function

Build a small menu sign. Python's `asyncio.sleep(0, result="café")` yields
control once, then returns the text. The next step uppercases that text.
Changing the word in the saved function should change the sign.

Start in a new folder with [Hug and the app and MCP extras](installation.md)
installed. Run `hug ui math.sqrt` and open **Objects**. Use a fresh session
so that only the two calls below enter the function.

1. Enter `asyncio.sleep` in **Module and callable** and choose **Load inputs**.
   The form may show only `delay`. Switch to **Raw JSON**, enter `[0]` in
   **Arguments** and `{"result":"café"}` in **Keywords**.
2. Choose **Review and run**, check the arguments and choose **Run once**.
   Select the returned `café`, choose its `upper` method and run once with
   no arguments. Check that the second result reads `CAFÉ`.
3. Choose **Save as function**. Name it `menu`, select the second result
   and keep **Original Python value**. Name the input with default `'café'`
   **word**. Leave the zero unnamed so callers cannot change the delay
   through the function signature.
4. Choose **Add a public example** and enter `"CAFÉ"` including the quotes.
   Preview the function. Check that the example uses `word='café'` and that
   the sleep call uses `result=word`. Save to a new `drinks.py`. The example
   publishes both values and requires Hug when you import the file.

Close the workspace. From the same folder, try the saved file in a fresh
interpreter and then run the example through the adapters.

```sh
python -c 'from drinks import menu; print(menu(), menu(word="tea"))'
hug test drinks.py:menu --interfaces --examples all --plan
hug test drinks.py:menu --interfaces --examples all
hug run drinks.py:menu --word tea
```

Expect `CAFÉ TEA` from Python, seven passing adapter checks and `TEA` from
the CLI. The plan leaves the calls unexecuted. Each adapter can rerun both
steps during the test. These checks do not open graphical windows.

## Calling from an event loop

The saved `menu` is synchronous. It calls `asyncio.run` to complete the
sleep step. Calling it on a thread already running an event loop raises
`RuntimeError` and can leave an unawaited coroutine warning. Even
`await menu()` calls it on that thread first. In an async function or
notebook with a running loop, use a worker thread for this example.

```python
import asyncio
from drinks import menu

sign = await asyncio.to_thread(menu, word="tea")
```

If several operations must share one event loop, write an `async def`
and await those calls together in that function. Each exported
`asyncio.run` creates and closes its own loop.

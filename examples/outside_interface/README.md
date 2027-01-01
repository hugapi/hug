# An interface Hug does not know about

`form.py` asks for the inputs of any described function, one line at a time. It
uses only public names of the core in `packages/core`:
`hug.prepare`, `hug.InputError` and `hug.GuaranteeError`. The rules in
`wrapping.py` hold here exactly as they do on a command line.

```sh
python -m pip install hug
python form.py
```

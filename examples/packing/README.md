# Packing

A program that ships as a command and nothing else. Its `pyproject.toml` lists
`hug[cli]`, so an installation has the core and hug-cli, without the web server,
the terminal interface or the `hug` tool.

```console
$ packing boxes 25
3 medium boxes
$ packing boxes 0
usage: packing boxes [options] items
packing boxes: error: argument --items: Must be at least 1 and at most 10000.
$ packing courier --heaviest 31
usage: packing courier [options]
packing courier: error: argument --heaviest: Split this item.
```

With Hug's own tools installed, `hug check packing.py` says when the program
starts to use an interface that it does not list.

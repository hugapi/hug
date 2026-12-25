# Verify the installed offline manual

From the matching checkout, run the [wheel checker](../tools/check_wheel.py)
with a trusted local wheel and a CPython driver with pip. Each invocation
installs into a new environment without consulting an index. The optional
form checks need loopback access.

```sh
python -IB tools/check_wheel.py --forms wheelhouse
```

The checker exports `hug docs --manual --build` outside the checkout and
looks for `calculate_shipping` in the home page, first guide and search
index. This runs even without `--forms`. The pinned 3.0.0a1 upgrade baseline
predates the manual and skips only this export check.

To verify every output byte, use a separate clean environment with the
same wheel installed. Run from its matching source tree.

```sh
python -IB -m unittest discover -s tests -p test_manual.py -v
```

The [two manual tests](../tests/test_manual.py) compare both exports and
check help, invalid commands and protection against overwriting an existing
directory. They run the installed CLI with invalid interpreter settings
and a missing temporary directory. The manual export starts in a directory
with a malformed project file and an unrelated folder named `--manual`.

## Linux x86-64 host trial

The wheel `hug-3.0.0a2-cp311-abi3-linux_x86_64.whl` had SHA-256
`35a4ce336ba4dd35b38570fd60092df9dae8b810a9aad4c2e7ccd30180cb1d9b`.
All three interpreters passed installation, manual export, four loopback
form tests, shipping invocation, reinstall, removal and both manual tests.

| CPython | pip | Export compared with the checkout |
| --- | --- | --- |
| 3.11.15 | 26.2.1 | 74 identical files |
| 3.14.10 | 26.3 | 74 identical files |
| 3.15.2 | 26.1.2 | 74 identical files |

Each export contained 70 HTML pages and four supporting files totaling
1,814,448 bytes. These results cover this host wheel only. They do not
establish compatibility with other platforms or a repaired manylinux wheel.

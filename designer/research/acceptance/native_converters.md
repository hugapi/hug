# Carry two converters from Qt to the browser

Change the labels on a spreadsheet converter and an image picker. See
what happens to the other inputs when one field fails. Check the same
results on the desktop and in a browser.

## Edit a copy

Use a [native installation](../../docs/native.md) with Pillow and packaging
installed beside hug. Copy both example directories into a disposable
folder. On a POSIX shell from the checkout root, run the following.

```sh
DEMO=$(mktemp -d)
cp -R examples/csv_tool examples/image_tool "$DEMO/"
(cd "$DEMO/csv_tool" && hug design --native spreadsheet_to_csv)
(cd "$DEMO/image_tool" && hug design --native upload_thumbnail)
```

For each copy, find the listed inputs in **Layers** and change each
**Label**. Select the existing result and change **Result label**.
Leave **Keep lines together** selected.

| Function | Input labels | Result label |
| --- | --- | --- |
| [spreadsheet_to_csv](../../../examples/csv_tool/app.py) | Change **Spreadsheet cells** to **Catalog rows** and **Trim surrounding spaces** to **Trim outer spaces**. | Converted catalog |
| [upload_thumbnail](../../../examples/image_tool/app.py) | Change **PNG file** to **Local icon** and **Size** to **Maximum side**. | Printable icon |

The spreadsheet preview should show **tab** input and **comma** output. The image
preview should show the 24,000-byte limit and `image/png`. Neither picker
button should open a file. Choose **Review changes**. Cancel once, check
that the settings still contain the old labels, then review again and
choose **Save changes**. Only the selected function's presentation in
`app.hug.toml` should change. Reopen each copy with `hug design --web`
and the same function name.

## Compare live results

Close the editors. Review the trusted examples before running Python.
In each copy run `hug ui --native` followed by the function name. Repeat
with `hug ui --web`. Use public or invented samples only.

- **Catalog.** Choose semicolon input, tab output and trimming. Submit
  `001;"Oak`. Return to the affected field and check the other choices.
  Replace the text with the [two catalog records](converters.md#edit-the-catalog-form).
  Convert once, then switch the output to comma and convert again.
  Check the quoted line break, leading zeros and literal `=1+2`. Opening
  data in a spreadsheet may evaluate formulas.
- **Icon.** Use the [public plus sign](png-picker.md#start-with-a-scratch-copy).
  A damaged file with a PNG extension should lead back to file selection.
  Choose the valid file, check **Invert** and try **81** for the maximum
  side. The size and checkbox should remain. Change the size to **5**,
  turn inversion off and select the file again. Expect four leading spaces
  on the short rows. Choose it again and invert. The middle row should
  be empty.

The native picker reads a bounded snapshot on selection. A 24,001-byte
replacement clears the old choice and fails immediately. In the browser,
submitting sends the filename and all file bytes including metadata to
the local server. That same oversized example receives HTTP 400. Both
interfaces require a fresh selection after each attempt.

## Repeat the installed check

Use the environment above with [Playwright and Chromium](../../benchmarks/browser.md).
For a separate browser interpreter, set `HUG_STUDIO_BROWSER_PYTHON` to
its absolute path. Both editors and both application runtimes still use
the wheels beside the Qt interpreter.

```sh
export QT_QPA_PLATFORM=offscreen GUIBUILDER_BROWSER=chromium
python -IB designer/research/acceptance/native_converters.py -v
```

The driver (`7d29a570:designer/research/acceptance/native_converters.py`) adds an import marker to each disposable
Python module while editing. It checks that neither editor triggers it
and that the changes preserve unrelated settings, including the pasted
image form. It restores and verifies the example bytes before invoking
the trusted applications.

The Qt observer (`7d29a570:designer/research/acceptance/native_converter_runtime.py`) runs in a separate
`hug ui --native` process. A temporary package initializer schedules
the keyboard exercise and re-exports the original converter. Both `app.py`
and `file.py` keep their original bytes. The test substitutes a
path for the OS chooser. It reads real files, replaces a valid image
on disk after selection and verifies that submission still renders the
chosen bytes. Clipboard checks use only the offscreen platform.

The [browser helper](native_converter_web.py) uses the local web editor
and turns JavaScript off for the live form. Each correction link must
focus its field. The test compares browser output to Qt's **Select All**
and **Copy**, allowing for HTML newline normalization. The native copy
must preserve CRLF between records and LF inside the quoted field.

## Recorded evidence

Both exercises passed on 25 December 2026 with Linux x86-64,
CPython 3.15.2, Qt and PySide6 6.11.2, packaging 26.2, Pillow 12.3.0
and protocol 25. Playwright 1.66.1 ran on CPython 3.12.16. Setting
`GUIBUILDER_BROWSER` to `chromium`, `firefox` and `webkit` exercised
Chromium 161.0.8219.4, Firefox 162.0.1 and WebKit 27.2.

| Installed wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `c1c85f83256021532fd8fdb0836bdb2bac547fc2be36bd7a04d943864a84495b` |
| hug-studio 0.1.0a1 | `26c5dd03708652f62fadcef509cb9ba6e7b5d9aa8bd65f201cb99888c3929e37` |

The first native preview used comma for both delimiters and omitted
the PNG limit and file type. A later build fixed both. On hug wheel
`04df2dd4`, the correction appeared on the file picker group, while the
focused **Choose file** button had a blank Qt accessible description.
On the recorded pair the test reads each correction from the focused
Qt accessible object, including **Choose file**. The original hint
returns after a successful correction.

This scripted exercise covers two standalone forms on Linux. It does
not exercise a system chooser, a screen reader, human performance or
other operating systems. The native preview has disabled controls.
The [illustrated preview states](converters.md#edit-the-image-form)
were exercised separately in the browser.

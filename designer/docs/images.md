# Give a mounted image a text alternative

Start with a trusted local project that already serves a directory of
public files. An image is a reference to an existing file.
**The page guard does not protect that directory.** Anyone who can
reach the mount can request a file directly. Keep private photos,
credentials and documents outside every public directory.

For a local example, put a public `desk.png` inside an otherwise empty
`assets` folder next to this `file.py`.

```python
import hug

hug.assets("/assets", directory="assets")


@hug.page("/")
def library():
    return hug.column(
        hug.heading("Library"),
    )
```

1. Run `hug design --web file.py` with the [paired wheels](../tools/README.md).
   Select the heading and choose **Insert component** → **Image**.
   Check **Asset mount** and enter `desk.png` for **Image file**.
   Use a path relative to the mount. Examples include `photos/desk.jpg`
   and `floor/entrance.webp`.
2. For a photo showing where to return a book, enter
   **Return slot below the counter** for **Text alternative**.
   Choose **Decorative image** only when removing the image would
   leave the meaning unchanged. That choice writes an empty alternative.
3. Choose **Review insertion**. Verify the path, text and audience.
   The preview uses a placeholder. It never opens the image, checks
   whether it exists or creates a public mount. Check the exact diff
   before saving. The new component should look like this.

```python
hug.image("/assets/desk.png", alt="Return slot below the counter")
```

4. Reopen and select the placeholder. **Edit image** can change the
   path or purpose. Check the result in the trusted running app at
   narrow and wide widths. Confirm the image loads and check its
   accessible name. Try a signed-out direct request for the image.

A draft added to an existing module can also insert **Image** from
the palette. A new standalone page has no mounts. If the editor cannot
verify the literal declarations, check the paths and overlapping routes
in Python. Supported paths end in PNG, JPEG, JPG, GIF or WebP.
See [the runtime contract](../../docs/routes.md#show-a-local-image).

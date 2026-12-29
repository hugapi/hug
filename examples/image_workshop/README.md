# Image workshop

In a fresh copy of this folder, install matching Hug and Hug Flutter wheels
and Pillow. Run either command for a private, local application.

```sh
hug ui workshop.py:compare
hug web workshop.py:compare
```

1. Choose **Compare versions**. The original is a 192 × 128 RGB sunset.
   The default square trims the sides, resizes to 96 × 96 and converts to
   grayscale (L). Both images appear in the app. They stack on narrow screens.
2. Try width 0, then correct it to 128. Choose **Banner** and **RGB**.
   Compare again for a 128 × 64 color crop. The Banner example supplies
   these values too. Previews leave the folder untouched.
3. Expand **Landscape proof and Python**. Copy the lines below Python into
   a script beside `workshop.py`. Running it recreates the same Pillow
   image and prints its dimensions and mode. It opens no viewer.
4. Turn on **Save landscape.png beside the app** and compare again.
   The full output goes beside the Python file on the machine running Hug.
   A second save refuses to overwrite it. Turn off Save to resume previews,
   or move the PNG before saving another version.

The **Portrait** option demonstrates a later change to the project. Its
3:4 crop adds a box to `FRAMES`, a choice to `compare` and a hint to the
settings. Older Banner examples and the default Square still work.
Try a 96 × 128 black and white print with mode 1.

## Text and sharing

The terminal and `hug web --html workshop.py:compare` keep text thumbnails,
dimensions, export status and Python. Negative checks the width error.

```sh
hug run workshop.py:compare --width 128 --frame Banner --mode RGB
hug run workshop.py:compare --frame Portrait --mode 1
hug test workshop.py:compare --example Negative
hug build workshop.py:compare --capability 'Create landscape.png on request'
```

Send `compare.hug` to someone with matching Hug and Pillow installed.
For visual forms they also need the paired Flutter wheel. On receipt,
inspect the source before installing into a new directory. Keep that
Python environment in place for the launcher.

```sh
hug install compare.hug --inspect
hug install compare.hug --to Workshop
./Workshop/launch run --width 128 --frame Banner --mode RGB
```

For a **movable Linux folder**, follow the runtime, review and licensing
steps in the checkout’s `examples/household_clock/README.md`.
Set `PILLOW` to the path of a Pillow wheel for the bundled Python version
and platform.

```sh
hug build workshop.py:compare --standalone --runtime "$RUNTIME" \
  --wheel "$CORE" --wheel "$FLUTTER" --wheel "$PILLOW" \
  --capability 'Create landscape.png on request' --output Workshop
```

Send the whole unused folder. The recipient can run the same launch
command above for a 128 × 64 RGB preview. Try
`./Workshop/launch run --frame Portrait --mode 1 --export` for a 96 × 128
PNG. Look in `Workshop/app` for the movable folder or directly in
`Workshop` for the source install. Omit `--export` to preview again.

If the first run reports `HUG-IMPORT-001`, check for Pillow in the
environment used by the launcher. For a movable folder, ask the sender
to rebuild with the matching Pillow wheel. Installing Pillow into the
recipient’s system Python won’t change the bundled runtime.

## Adding a preview to another form

Call `hug.preview_image(image, label="Original")` inside a trusted handler
with a Pillow `Image.Image` such as the result of `Image.new`, `copy` or
`resize`. Choose a short, nonblank label (up to 160 characters) and expose
only pixels appropriate for the person submitting the form. Return the
ordinary text result too. Previewing is optional and never saves a file.

Local Flutter forms show up to two pictures in call order on success.
Hug copies up to 16 million source pixels per picture, fits each preview
within 384 × 384 and strips metadata. Larger sources, unsupported types,
invalid labels and failed conversions are skipped. Protected pages,
record tables, shared sessions and other adapters keep their usual output.

For a chosen local file, see [Open a PNG](docs/FILES.md).

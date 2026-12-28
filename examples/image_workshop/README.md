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

Share the bundle with a recipient who has Hug and Pillow. Include the
matching Flutter wheel for visual forms. For an offline folder, include
Pillow with the wheels in the Household Clock guide (`examples/household_clock/README.md`).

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

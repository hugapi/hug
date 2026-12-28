# Compare a PNG you choose

Use the local Flutter forms with matching Hug and Hug Flutter wheels and
Pillow. The original `workshop.py:compare` command still creates its own
landscape. For your own small, non-sensitive sample, run either command
in this folder.

```sh
hug ui workshop.py:open_png
hug web workshop.py:open_png
```

1. Click **Choose file** and select a still PNG of at most 49,152 bytes and
   one megapixel. The picker takes a snapshot. **Clear** drops the selection.
2. Choose a width, crop and mode. **Full** retains the aspect ratio. Other
   options crop around the center. Very tall images may need a smaller width
   or another crop to stay within the 2048 pixel output height.
3. Press **Compare versions**. This sends the selected bytes, including
   embedded metadata, to the trusted local worker. Flutter sends no path
   or filename. The result shows the input and output dimensions and modes.
   The output flattens transparency onto white and omits source metadata.
4. Choose the file again after each submission, including a correction.
   Turn on **Save** before comparing to create `landscape.png` beside
   the application. A second save refuses to replace it. Move the earlier
   output or turn Save off to continue.

Expand **Image proof and Python**. Copy the lines below Python to
`replay.py` beside `workshop.py`. Run `python replay.py chosen.png`
with the same input. Use the same Pillow version for exact pixel comparisons.
The script reconstructs the Pillow image without writing a file.

The experimental `hug.preview_image` helper adds pictures to private
Flutter forms. With or without previews the operation returns the same
text proof, status and Python. Direct Python callers pass PNG bytes to
`open_png`. The file input requires a named form and has no CLI argument.

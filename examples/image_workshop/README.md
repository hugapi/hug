# Image workshop

Work in a fresh copy with Hug and Pillow installed. Open
`hug web --html workshop.py:compare` or `hug ui workshop.py:compare`.
The default proof compares a generated 192 × 128 RGB landscape with a
96 × 96 grayscale avatar. The two text thumbnails work in a terminal too.
For a full-color viewer, review the Python printed below the proof and run
it beside workshop.py on a desktop. Pillow's show opens a temporary image.

Try a wide banner and then change the same crop to a black and white print.

```sh
hug run workshop.py:compare --width 128 --frame Banner --mode RGB
hug run workshop.py:compare --width 128 --frame Banner --mode 1 --export
hug test workshop.py:compare --example Negative
```

Check the 128 × 64 output and open landscape.png. Export is opt-in and
refuses to replace a file. Move it before saving another version. Negative
checks that invalid width is rejected. Banner is a loadable starting point.

Share the code, settings and examples with
`hug build workshop.py:compare --capability 'Create landscape.png on request'`.
Include a matching Pillow wheel for an [offline folder](../household_clock/README.md).
The recipient needs Hug and Pillow to run the generated recipe locally.

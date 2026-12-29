# Low Tide

A read-only journal with two routes, shared navigation and a local stylesheet.
Install the templates extra from the Hug checkout root.

```sh
python -m pip install '.[templates]'
hug dev examples/blog/blog.py
```

Open the printed address. Each dated heading links to that day's note.
The About page reads the earliest date. Add an `Entry` for a new day in
`blog.py` and reload to see it in date order.

The page functions supply plain data. Jinja escapes entry text, and
`templates/base.html` owns the navigation. Only `assets/` is mounted as
static files. The illustrated header lives in `templates/inlet.html`.

## Add a photograph

Save a photo you want to share as `examples/blog/assets/inlet.jpg`.
Anyone who can reach the site can request that file directly, including
any location metadata it contains. Review the photo before adding it.

Add this component page to `blog.py` alongside the template pages. It
reuses the existing `hug.assets` mount. Change the alternative text to
describe your photograph.

```python
@hug.page("/photo")
def photo():
    return hug.column(
        hug.heading("At low tide"),
        hug.image("/assets/inlet.jpg", alt="A heron wading beside the pier"),
        hug.link("Back to the journal", "/"),
    )
```

Restart `hug dev examples/blog/blog.py` and open `/photo` at the printed
address. Use `alt=""` only if an image is purely decorative.

## Export Low Tide

Review `hug build . --static --plan` without executing the journal.
With the sites extra, run `hug build blog.py --static --base-url https://journal.example/repo/ --output stage/repo`.
Serve stage on loopback. The journal, about page and stylesheet all live
under /repo/. Try the shared layout and rebuild after editing a heading.

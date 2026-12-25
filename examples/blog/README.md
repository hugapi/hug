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

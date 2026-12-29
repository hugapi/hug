# Field notes

With the sites extra installed, inspect `hug build . --static --plan`.
Read app.py, content/tides.md and site.toml, then build with
`hug build . --static --base-url https://notes.example/repo/ --output stage/repo`.
Serve stage on loopback and open /repo/. Rename the post and rebuild.
The generated link follows the filename, and the old directory disappears.
Use `hug dev .` for browser reload while editing.

# Now hug it

A 56-second film, 1920×1080 at 60 fps. One box, one price, one function.
`scene.js` draws any moment from its time alone. `score.py` synthesizes the
music on the same 120 bpm grid. `render.py` captures the frames in Chromium
with motion blur and encodes them. No narration, stock media or network use.

With the environment from [the film guide](../README.md), run from here:

    python render.py /absolute/path/now-hug-it.mp4
    python render.py /absolute/path/stills.jpg --stills 2 14.6 30 41 49

What is shown: the two versions of the function and their $5 and $15 prices
come from `assets/changes.js`, recorded through CLI, HTTP and MCP. Rendering
stops if those values change. The screens are illustrated. Web, desktop and
text UI reuse the recorded price. The changed desktop window has not been run
natively. The separate Android calculation does not follow this edit, so the
film leaves it out and counts six views, not seven. The pile of files and the
approval button are illustrations.

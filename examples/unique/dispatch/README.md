# Dispatch

Copy the directory for each trial. Run `python app.py queue list`, then
`python app.py queue pack --limit 1`. Pipe stdout to a JSON consumer.
Progress stays on stderr. Switch the hub in dispatch.toml to BOS and list
again. This single-operator rehearsal marks local parcels packed.

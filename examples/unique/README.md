# Eight working directories

Copy each directory before experimenting. Use the development wheel.
For a graphical example, run `python design.py` to regenerate the public
document if needed. This is an explicit trusted authoring step. Run
`hug build . --platform web --output site`. Use a new directory each time.
Serve static apps on separate loopback origins with
`python -m http.server 8730 --bind 127.0.0.1 --directory site`. Avoid
sharing a service worker origin across applications. Ledger and Pulse
instead use `python app.py` with starlette and uvicorn installed.
Dispatch and Orbit have their own terminal instructions. Use synthetic data.

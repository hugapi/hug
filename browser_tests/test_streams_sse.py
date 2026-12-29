"""Read the stream tutorial with a browser's native EventSource parser."""

from pathlib import Path

from dev_server import DevServerTests


class ServerSentEvents(DevServerTests):
    def test_projected_messages(self):
        guide = Path(__file__).resolve().parents[1] / "docs/streams.md"
        example = (
            guide.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
        )
        source = example.replace(
            '@hug.stream("/events")',
            'app = hug.Group()\n@app.stream("/events", format="sse")',
        )
        self.start_dev(source + "\nhug.mount(app)\n")
        page = self.browser.new_page()
        # The docs page permits same-origin connections under its own CSP.
        page.goto(self.url.rstrip("/") + "/docs")
        events = page.evaluate(
            """() => new Promise((resolve, reject) => {
                const feed = new EventSource("/events?start=4");
                const updates = [];
                const fail = () => {
                    feed.close();
                    reject(new Error("Incomplete event stream"));
                };
                const timeout = setTimeout(fail, 5000);
                feed.onerror = fail;
                feed.onmessage = ({data}) => {
                    updates.push(JSON.parse(data));
                    if (updates.length === 3) {
                        clearTimeout(timeout);
                        feed.close();
                        resolve(updates);
                    }
                };
            })"""
        )
        self.assertEqual(events, [{"step": n, "label": "ready"} for n in (4, 5, 6)])

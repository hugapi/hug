"""Render the film: python render.py OUTPUT.mp4, or OUTPUT.jpg --stills 1 2.5 ..."""

import argparse
import base64
import functools
import json
import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ProcessPoolExecutor
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1]
SECONDS, FPS = 56, 60


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def captured():
    """The code on screen is the recorded source. Fail if a price changes."""
    text = (SITE / "assets/changes.js").read_text()
    data = json.loads(text.split(" = ", 1)[1].strip()[:-1])
    old, new = data[""], data["express"]
    assert old["rows"]["4"] == ["5.0", "5.0", '{"result": 5.0}']
    assert new["rows"]["4"] == old["rows"]["4"]
    assert new["rows"]["4+"] == ["15.0", "15.0", '{"result": 15.0}']
    return {"old": old["source"].splitlines(), "next": new["source"].splitlines()}


def shoot(jobs, samples):
    handler = functools.partial(Quiet, directory=SITE)
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), handler) as server,
        sync_playwright() as pw,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.on("pageerror", lambda error: print(error, flush=True))
        page.goto(f"http://127.0.0.1:{server.server_port}/film/hug-it/index.html")
        page.evaluate("v => ready(v)", captured())
        for time, path in jobs:
            shot = page.evaluate(
                "([t, fps, n]) => shoot(t, fps, n)", [time, FPS, samples]
            )
            Path(path).write_bytes(base64.b64decode(shot))
        browser.close()
        server.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--stills", type=float, nargs="+")
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory(dir=args.output.parent) as folder,
        ProcessPoolExecutor(args.workers) as pool,
    ):
        times = args.stills or [i / FPS for i in range(SECONDS * FPS)]
        jobs = [(t, f"{folder}/{i:05}.jpg") for i, t in enumerate(times)]
        size = -(-len(jobs) // args.workers)
        parts = [jobs[i : i + size] for i in range(0, len(jobs), size)]
        list(pool.map(shoot, parts, [1 if args.stills else 6] * len(parts)))
        if args.stills:
            subprocess.run(
                ["magick", "montage", *[p for _, p in jobs], "-tile", "3x"]
                + ["-geometry", "800x450+6+6", args.output],
                check=True,
            )
            return
        from score import write

        write(f"{folder}/score.wav")
        subprocess.run(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-y"]
            + ["-framerate", str(FPS), "-i", f"{folder}/%05d.jpg"]
            + ["-i", f"{folder}/score.wav"]
            + ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"]
            + ["-colorspace", "bt709", "-color_primaries", "bt709"]
            + ["-color_trc", "bt709", "-color_range", "tv"]
            + ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-threads", "12"]
            + ["-af", "volume=-2dB,alimiter=limit=0.7:level=false:latency=true"]
            + ["-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"]
            + [str(args.output)],
            check=True,
        )
    shutil.copyfile(HERE / "captions.vtt", args.output.with_suffix(".vtt"))


if __name__ == "__main__":
    main()

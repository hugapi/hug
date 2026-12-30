"""Decode every frame and audio stream. Check the timed text against the cut list."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from render import FPS, stamp
from story import EDITS


def audit(folder):
    for name in [*EDITS, "silent"]:
        path = folder / (name + ".mp4")
        base = "launch" if name == "silent" else name
        tracks = json.loads(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_streams", "-of", "json", path]
            )
        )["streams"]
        vid = tracks[0]
        assert (vid["width"], vid["height"], vid["codec_name"]) == (1920, 1080, "h264")
        captions = (folder / (base + ".vtt")).read_text().strip().split("\n\n")
        transcript = (folder / (base + ".txt")).read_text().strip().split("\n\n")
        assert captions.pop(0) == "WEBVTT"
        start = 0
        for (_, (duration, cap)), cue, para in zip(
            EDITS[base], captions, transcript, strict=True
        ):
            mark, words = cue.split("\n", 1)
            assert mark == stamp(start) + " --> " + stamp(start + duration)
            assert " ".join(words.split()) == " ".join(cap.split())
            assert para == stamp(start)[3:8] + "  " + cap
            start += duration
        assert int(vid["nb_frames"]) == start * FPS and float(vid["duration"]) == start
        cmd = ["ffmpeg", "-nostdin", "-xerror", "-threads", "2", "-i", path]
        if name != "silent":
            assert (
                tracks[1]["codec_name"] == "aac"
                and abs(float(tracks[1]["duration"]) - start) < 0.05
            )
            cmd += ["-af", "ebur128=peak=true"]
        else:
            assert len(tracks) == 1
        result = subprocess.run(
            [*cmd, "-f", "null", "-"], stderr=subprocess.PIPE, text=True, check=True
        )
        metrics = {}
        if name != "silent":
            stats = result.stderr.split("Summary:")[-1]
            metrics["LUFS"] = float(re.search(r"I:\s+(-?[.\d]+) LUFS", stats)[1])
            metrics["dBTP"] = float(re.search(r"Peak:\s+(-?[.\d]+) dBFS", stats)[1])
            assert -20 < metrics["LUFS"] < -16 and metrics["dBTP"] < 0, metrics
        print(
            json.dumps(
                dict(
                    file=path.name,
                    seconds=start,
                    frames=int(vid["nb_frames"]),
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    **metrics,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    audit(Path(sys.argv[1]))

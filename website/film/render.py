"""Run with a local output directory, then optional cut names."""

import subprocess
import sys
import textwrap
from pathlib import Path

from frames import H, W, frame
from score import write
from story import EDITS

FPS = 24


def stamp(n):
    return f"00:{n // 60:02}:{n % 60:02}.000"


def render(folder, name):
    shots = EDITS[name]
    audio = folder / (name + ".wav")
    write(shots, audio, name == "walkthrough")
    # Match the master and cutdowns at about -18 LUFS. Limit transients.
    gain = {"launch": 3.5, "social": 0.2, "walkthrough": 2.9}.get(name, -1.6)
    args = [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
        "-i",
        str(audio),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-threads",
        "4",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        "-af",
        f"volume={gain}dB,alimiter=limit=0.78:level=false:latency=true",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(folder / (name + ".mp4")),
    ]
    captions = ["WEBVTT\n"]
    transcript = []
    pos = 0
    with subprocess.Popen(args, stdin=subprocess.PIPE) as encoder:
        for key, (d, cap) in shots:
            print(name, pos, key, flush=True)
            transcript.append(stamp(pos)[3:8] + "  " + cap)
            captions.append(
                f"{stamp(pos)} --> {stamp(pos + d)}\n" + textwrap.fill(cap, 47) + "\n"
            )
            pos += d
            for i in range(FPS * d):
                encoder.stdin.write(
                    frame(key, i / FPS, d, folder.parent / "shots").tobytes()
                )
        encoder.stdin.close()
        assert encoder.wait() == 0
    (folder / (name + ".vtt")).write_text("\n".join(captions))
    (folder / (name + ".txt")).write_text("\n\n".join(transcript) + "\n")
    audio.unlink()
    if name == "launch":
        frame("end", 3, 6, folder.parent / "shots").save(
            folder / "poster.jpg", quality=95
        )
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-i",
                folder / "launch.mp4",
                "-c:v",
                "copy",
                "-an",
                "-movflags",
                "+faststart",
                folder / "silent.mp4",
            ],
            check=True,
        )


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    dest.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[2:] or EDITS:
        render(dest, name)

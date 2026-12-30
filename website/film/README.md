# One parcel. Two prices.

For the shorter, faster film see [Now hug it](hug-it/README.md).

All timings live in [story.py](story.py). The 100-second master holds the
actual diff from 00:40 to 00:50, then lets the viewer predict the result.
The opening is an illustration. The review is a scripted demonstration
with Chromium captures from the static export, not an agent session.
The site screenshots come from website/gallery.py. CLI, HTTP and MCP
text comes from website/record_changes.py. The Android form illustrates the experimental offline Python build.
The walkthrough is 31 ten-second chapters with open on-screen instructions
and optional descriptive captions. There is no voice-over.

## Local production

Use the environment in [the site guide](../README.md) from repository root.
Set D to a new directory outside Git. Use an export without media for capture.
Do not point a subsequent Hug build at a tree modified by assembly.
The site and command examples are trusted sources. No model is needed.
Set the media directory to D/media and its capture sibling to D/shots.

    mkdir -p "$D/proof"
    hug build website --static --output "$D/site"
    python website/film/capture.py "$D/site" "$D/shots"
    python website/film/render.py "$D/media"
    python website/film/hug-it/render.py "$D/media/now-hug-it.mp4"
    python website/film/audit.py "$D/media" > "$D/audit.jsonl"
    python website/film/assemble.py "$D/media" "$D/site"
    python website/film/playback.py "$D/site" "$D/proof"
    python -m http.server --bind 127.0.0.1 --directory "$D/site" 8843

Open /film/ on that loopback origin. The launch player loads on request.
Expand the other cuts for native controls, English WebVTT and transcript
links. The silent stream shares the launch captions. To render just one
cut append its name, e.g. launch, social, web-cut, web (the interface clip)
or walkthrough. Rendering launch also produces silent and poster.jpg.
If the edit list changes, refresh the launch transcript in the lightweight
export from launch.txt. Verify an assembly only after all encoders finish.

## Inputs and rights

Site source 20e7dac9c17adfaba1eb3404a0d38e77d9b1c56b plus the campaign
commit. The site provides the existing Hug logo, lettering and app captures.
Retain project attribution and brand rights. This work grants no new rights
in the marks. Python and motion sources follow the repository license.
Bundled Red Hat Display, Text and Mono use the SIL Open Font License in
[FONT-LICENSE](../FONT-LICENSE). The renderer expands local WOFF2 font
data in memory. No extracted font files or third-party footage are shipped.
[score.py](score.py) synthesizes the original plucked notes, bass, percussion,
paper taps, switch sounds and approval chimes at 48 kHz with fixed seeds.
No sampled recordings, external music, speech service or inference.

Tested with CPython 3.12.16, Pillow 13.0.0, fonttools 4.69.1, Brotli 1.2.1,
numpy 2.6.0, Playwright 1.56.0 and its Chromium, Chrome for H.264 playback,
FFmpeg/ffprobe 9.0.3 with libx264 and AAC. Frames are 1920×1080 at 24 fps.
Check [input hashes](inputs.sha256) from repository root with sha256sum -c.
Platform font rasterization and encoding builds can affect binary hashes.
The audit checks decoded frames, timing, captions, transcript, integrated
loudness and true peak. Inspect the render after changing type or timing.

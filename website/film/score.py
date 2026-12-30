"""Original offline instrumental score. Stereo PCM with shot-synced Foley."""

import wave

import numpy as np

RATE = 48000


def write(shots, path, quiet):
    length = sum(d for _, (d, _) in shots)
    mix = np.zeros((length * RATE, 2), dtype=np.float32)
    rng = np.random.default_rng(704)

    def sound(at, dur, gain, pan, freq, kind):
        offset = round(at * RATE)
        a = mix[offset : offset + int(dur * RATE)]
        x = np.arange(len(a)) / RATE
        phase = x * freq * (2 * np.pi)
        if kind == "tap":
            y = rng.standard_normal(len(x)) * np.exp(-x * 50) + np.sin(phase) * np.exp(
                -x * 25
            )
        elif kind == "air":
            y = (
                np.convolve(rng.standard_normal(len(x)), np.ones(24) / 24, "same")
                * np.sin(np.pi * x / dur) ** 2
            )
        elif kind == "bass":
            y = np.sin(phase + 0.22 * np.sin(phase * 2)) * np.exp(-x * 3)
        elif kind == "kick":
            y = np.sin(2 * np.pi * (48 * x + 2.7 * (1 - np.exp(-x * 24)))) * np.exp(
                -x * 13
            )
        else:
            y = (
                np.sin(phase)
                + 0.23 * np.sin(phase * 2.006) * np.exp(-x * 7)
                + 0.12 * np.sin(phase * 3.97)
            ) * np.exp(-x * 4)
        y *= np.minimum(1, x * 260) * np.minimum(1, (dur - x) * 45)
        a += gain * y[:, None] * np.array([1 - pan, 1 + pan])

    cursor = 0
    for k, (d, _) in shots:
        sound(cursor, 0.38, 0.09, 0.35, 0, "air")
        if k == "pile":
            for i in range(12):
                sound(
                    cursor + 0.4 + i * 0.37,
                    0.13,
                    0.066,
                    (-1) ** i * 0.45,
                    380 + i * 30,
                    "tap",
                )
        if k in ["cli", "request", "diff", "mcp", "http", "ordinary"]:
            for i in range(6):
                sound(cursor + 0.29 + 0.075 * i, 0.11, 0.028, 0.1, 770 + i * 70, "tap")
        if k == "approve":
            for i, n in enumerate([62, 66, 69, 73, 76, 81]):
                sound(
                    cursor + 0.34 + i * 0.18,
                    1,
                    0.08,
                    i * 0.24 - 0.6,
                    440 * 2 ** ((n - 69) / 12),
                    "bell",
                )
        if k == "end":
            sound(cursor + 1.1, 1.25, 0.11, 0, 587.33, "bell")
        cursor += d
    chords = [
        (50, 57, 64, 66),
        (47, 54, 62, 69),
        (43, 50, 59, 64),
        (45, 52, 61, 71),
        (54, 57, 64, 69),
        (43, 55, 62, 66),
        (40, 52, 59, 66),
        (45, 57, 62, 64),
    ]
    for bar in range((length + 1) // 2):
        start = bar * 2
        if path.stem == "launch" and 10 <= start < 15:
            continue
        chord = chords[bar % 8]
        level = 0.045 if quiet else 0.112
        if path.stem == "launch" and 40 <= start < 56:
            level *= 0.55
        for beat, n in enumerate(chord):
            sound(
                start + beat * 0.033,
                1.45,
                level * 0.39,
                (beat - 1.5) * 0.27,
                440 * 2 ** ((n - 69) / 12),
                "bell",
            )
        for beat in (0, 1.25):
            sound(
                start + beat, 0.7, level, 0, 440 * 2 ** ((chord[0] - 81) / 12), "bass"
            )
        if not quiet and bar % 8 != 7:
            for b in (0, 1):
                sound(start + b, 0.36, 0.088, 0, 0, "kick")
            for b in (0.5, 1.5):
                sound(start + b, 0.11, 0.027, -0.25, 230, "tap")
        if bar % 4 != 3 and (not quiet or bar % 4 == 0):
            for j, n in enumerate([[2, 3, 1, 2], [1, 3, 2, 1], [2, 1, 2, 3]][bar % 4]):
                sound(
                    start + [0.25, 0.75, 1, 1.625][j],
                    0.8,
                    level * 0.52,
                    (-1) ** j * 0.22,
                    440 * 2 ** ((chord[n] - 57) / 12),
                    "bell",
                )
    mix[-RATE:] *= np.linspace(1, 0, RATE)[:, None]
    mix *= 0.72 / np.max(np.abs(mix))
    with wave.open(str(path), "wb") as f:
        f.setparams((2, 2, RATE, 0, "NONE", "NONE"))
        for block in np.array_split(mix, length):
            f.writeframes((block * 32767).astype("<i2").tobytes())

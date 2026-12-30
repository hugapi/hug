"""An original 120 bpm score, synthesized offline and cut to scene.js."""

import wave

import numpy as np

RATE, SECONDS = 48000, 56
rng = np.random.default_rng(31)
# Two seconds each. Bm, G, D, A.
CHORDS = [(47, 62, 66, 69), (43, 62, 67, 71), (50, 62, 66, 69), (45, 61, 64, 69)]


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def write(path):
    n = SECONDS * RATE
    music, drums, hits = (np.zeros((n, 2), np.float32) for _ in range(3))

    def add(bus, at, y, gain, pan=0.0):
        i = round(at * RATE)
        y = y[: n - i] * gain
        bus[i : i + len(y)] += y[:, None] * np.array([1 - pan, 1 + pan])

    def clock(d):
        return np.arange(int(d * RATE)) / RATE

    def ends(y, a=0.003, b=0.01):
        i, j = int(a * RATE), int(b * RATE)
        y[:i] *= np.linspace(0, 1, i)
        y[-j:] *= np.linspace(1, 0, j)
        return y

    def band(y, low, high):
        f = np.fft.rfftfreq(len(y), 1 / RATE)
        shape = 1 / (1 + (f / high) ** 6)
        if low:
            shape /= 1 + (low / np.maximum(f, 1)) ** 6
        return np.fft.irfft(np.fft.rfft(y) * shape, len(y))

    def saw(note, d, cutoff):
        x = clock(d)
        y = sum(
            2 * ((x * hz(note) * (1 + k * 0.0035) + rng.random()) % 1) - 1
            for k in (-2, -1, 0, 1, 2)
        )
        return ends(band(y / 5, 0, cutoff), 0.01, 0.06)

    def pluck(note, d=0.5):
        x, f = clock(d), hz(note)
        y = sum(
            np.sin(2 * np.pi * f * k * x) * np.exp(-x * (6 + 5 * k)) / k
            for k in (1, 2, 3, 4)
        )
        return ends(y, 0.002, 0.05)

    def bell(note, d=1.3):
        x, f = clock(d), hz(note)
        y = np.sin(
            2 * np.pi * f * x + 1.6 * np.exp(-x * 8) * np.sin(2 * np.pi * f * 3.01 * x)
        )
        return ends(y * np.exp(-x * 4))

    x = clock(0.4)
    kick = ends(
        np.sin(2 * np.pi * (47 * x + 5.2 * (1 - np.exp(-x * 30)))) * np.exp(-x * 9),
        0.001,
    )
    x = clock(0.28)
    clap = ends(band(rng.standard_normal(len(x)), 900, 7500) * np.exp(-x * 20), 0.001)
    x = clock(0.07)
    hat = ends(band(rng.standard_normal(len(x)), 7000, 16000) * np.exp(-x * 65), 0.001)
    x = clock(1.8)
    boom = np.sin(2 * np.pi * (36 * x + 6 * (1 - np.exp(-x * 12)))) * np.exp(-x * 2.8)
    crash = band(rng.standard_normal(len(x)), 3000, 15000) * np.exp(-x * 2.6)
    impact = ends(boom + 0.35 * crash, 0.001, 0.1)

    def key(at, gain=0.16):
        y = rng.standard_normal(int(0.03 * RATE)) * np.exp(-clock(0.03) * 190)
        add(hits, at, y, gain, rng.uniform(-0.25, 0.25))

    def rise(a, b, gain=0.2):
        x = clock(b - a)
        u = x / (b - a)
        noise = rng.standard_normal(len(x))
        air = band(noise, 500, 2500) * (1 - u) + band(noise, 2500, 12000) * u
        tone = np.sin(2 * np.pi * np.cumsum(200 * 6**u) / RATE)
        add(hits, a, ends((air * 1.2 + 0.25 * tone) * u**2, 0.01, 0.015), gain)

    def whoosh(at, gain=0.15, pan=0.0):
        x = clock(0.55)
        y = band(rng.standard_normal(len(x)), 350, 4500) * np.sin(np.pi * x / 0.55) ** 3
        add(hits, at - 0.27, y, gain, pan)

    def roll(a, b):
        t = a
        while t < b - 0.01:
            u = (t - a) / (b - a)
            add(drums, t, clap, 0.04 + 0.14 * u)
            t += 0.25 if u < 0.5 else 0.125

    # Groove. Each section adds or removes one obvious layer.
    drops = [(18, 31), (44, 54)]
    for step in range(SECONDS * 8):
        t = step / 8
        if t >= 54:
            break
        chord = CHORDS[int(t // 2) % 4]
        full = any(a <= t < b for a, b in drops)
        on, off = step % 4 == 0, step % 4 == 2
        if full:
            if on:
                add(drums, t, kick, 0.62)
            if step % 8 == 4:
                add(drums, t, clap, 0.3)
            add(drums, t, hat, 0.16 if off else 0.05, 0.25)
            if step % 2 == 0:
                bass = band(
                    np.sign(np.sin(2 * np.pi * hz(chord[0] - 12) * clock(0.22))), 0, 420
                )
                add(music, t, ends(bass), 0.02 if on else 0.24)
            lead = [2, 3, 1, 3, 2, 1, 3, 2, 1, 2, 3, 1, 2, 3, 1, 3][step % 16]
            if step % 16 in (0, 3, 6, 8, 10, 11, 14):
                add(music, t, pluck(chord[lead] + 12), 0.17, 0.3 * (-1) ** step)
        elif 0.5 <= t < 8:
            if t >= 3 and on:
                add(drums, t, kick, 0.36)
            if t >= 4 and off:
                add(drums, t, hat, 0.12)
            if step % 2 == 0:
                add(
                    music,
                    t,
                    pluck(chord[1 + (step // 2) % 3]),
                    0.17,
                    0.25 * (-1) ** (step // 2),
                )
            if t >= 6 and step % 2:
                add(music, t, pluck(chord[1 + step % 3] + 12), 0.08)
        elif 10 <= t < 17.5 or 31.5 <= t < 43:
            if step % 4 == 0:
                add(
                    music,
                    t,
                    pluck(chord[1 + (step // 4) % 3] + 12, 0.9),
                    0.13,
                    0.3 * (-1) ** (step // 4),
                )
            if 35 <= t < 42 and on:
                add(drums, t, kick, 0.22)
        if step % 16 == 0 and (full or 10 <= t < 18 or 32 <= t < 44):
            for i, note in enumerate(chord[1:]):
                y = saw(note, 2, 4800 if full else 900)
                add(music, t, y, 0.13 if full else 0.075, (i - 1) * 0.5)

    # Foley, one sound for each thing that visibly happens.
    add(hits, 0.5, impact, 0.6)
    add(hits, 0.95, bell(78, 0.5), 0.1)
    for i, t in enumerate((4, 5, 6, 7)):
        add(hits, t, impact, 0.42)
        add(hits, t, pluck(59 + 2 * i), 0.24)
    for i in range(16):
        key(4.33 + i * 0.235, 0.3)
    whoosh(8.6, 0.42)
    add(hits, 9.5, impact, 0.2)
    for i in range(53):
        key(9.75 + i / 27)
    for t, note in zip((12.9, 13.12, 13.34, 13.56), (66, 69, 71, 74), strict=True):
        add(hits, t, bell(note, 0.6), 0.09)
    for note in (74, 78, 81):
        add(hits, 14, bell(note), 0.1)
    whoosh(15.3)
    add(hits, 17, kick, 0.5)
    rise(16, 17.9)
    roll(16, 17.9)
    for t in (18, 44):
        add(hits, t, impact, 0.75)
    for i, t in enumerate((18.25, 18.5, 18.75, 19, 28.5, 29)):
        add(hits, t, bell((74, 78, 81, 86, 83, 86)[i], 0.6), 0.09)
    for i, t in enumerate((20, 22, 24, 26)):
        whoosh(t, 0.24, (-1) ** i * 0.4)
        for j in range(10):
            key(t + 0.36 + j * 0.055, 0.12)
        add(hits, t + 0.95, bell(86), 0.12)
    whoosh(28.2, 0.24)
    whoosh(31.4, 0.2)
    add(hits, 31.75, bell(81, 0.5), 0.17)
    add(hits, 31.9, bell(86, 0.8), 0.17)
    for start in (35.2, 36.1):
        for j in range(18):
            key(start + j * 0.039)
    add(hits, 38.6, bell(78, 0.7), 0.13)
    add(hits, 39.8, bell(81, 0.7), 0.13)
    key(43, 0.6)
    for i, note in enumerate((74, 78, 81, 86)):
        add(hits, 43 + i * 0.07, bell(note), 0.11)
    rise(42.4, 43.95)
    roll(43, 43.95)
    for i, note in enumerate((74, 76, 78, 81, 83, 86)):
        t = 45 + i * 0.5
        add(hits, t, bell(note), 0.2, (-1) ** (i + 1) * 0.35)
        add(hits, t + 0.06, bell(note + 12, 0.6), 0.08)
    whoosh(50, 0.24)
    add(hits, 50, impact, 0.4)
    add(hits, 54, impact, 0.45)
    for i, note in enumerate((38, 50, 62, 66, 69, 74)):
        add(
            music,
            54,
            ends(saw(note, 2, 3000) * np.exp(-clock(2) * 1.3)),
            0.13,
            (i % 3 - 1) * 0.4,
        )
        add(hits, 54, bell(note + 12, 2), 0.06)

    # Duck the music under each full-section kick, then add a short echo.
    t = np.arange(n) / RATE
    beat = np.zeros(n, bool)
    for a, b in drops:
        beat |= (t >= a) & (t < b)
    music *= np.where(beat, 0.3 + 0.7 * np.minimum(1, (t % 0.5) / 0.26), 1)[:, None]
    wet = music + 0.6 * hits
    for delay, gain in ((0.031, 0.12), (0.047, 0.1), (0.25, 0.13), (0.5, 0.06)):
        d = int(delay * RATE)
        music[d:] += gain * wet[:-d, ::-1]
    # The hush before "Or…" and the breath before each drop are intentional.
    for a, b in ((8.0, 8.1), (17.9, 18), (43.93, 44)):
        music[int(a * RATE) : int(b * RATE)] *= 0.12
    out = np.tanh(1.15 * (music + drums + hits))
    fade = int(0.7 * RATE)
    out[-fade:] *= np.linspace(1, 0, fade)[:, None]
    out *= 0.8 / np.abs(out).max()
    with wave.open(str(path), "wb") as f:
        f.setparams((2, 2, RATE, 0, "NONE", "NONE"))
        f.writeframes((out * 32767).astype("<i2").tobytes())

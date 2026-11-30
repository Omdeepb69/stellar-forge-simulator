"""Scored sound for the opening cinematic.

Every chapter of the intro gets its own cue, synthesised with numpy (like the
game's music) and *scored to picture*: each hit, swell and silence lands on
the frame it belongs to. A cue has two stems so the player's sliders still
work: ``music`` (pads, choir, brass, drums) follows the Music volume and
``fx`` (impacts, engines, comms, the beam) follows the SFX volume.

Cues render on a background thread in chapter order while the intro plays;
a cue that is late simply starts part-way through, in sync with the picture.

The score has one motif - the Voyager theme, D A G A D' - heard as a celesta
when the worlds are born, as a brass fanfare when the Survey Corps rises,
and as a quiet string line when the pilot wakes.
"""
from __future__ import annotations

import threading

import numpy as np
import pygame

from .music import _lowpass, _note, _pad, _pluck

RATE = 22050
MOTIF = [62, 69, 67, 69, 74]                       # D A G A D'
CUE_LEN = {"cold": 6.0, "smiths": 20.0, "dravos": 14.0, "fall": 18.0, "swarm": 17.0, "corps": 17.0,
           "voyager": 18.0, "title": 9.0}       # the title's ring carries on under the mission card


# =============================================================================== DSP
def _n(d: float) -> int:
    return max(1, int(d * RATE))


def _t(d: float) -> np.ndarray:
    return np.arange(_n(d)) / RATE


def _osc(freq, d: float, wave: str = "sine") -> np.ndarray:
    n = _n(d)
    f = np.full(n, float(freq)) if np.ndim(freq) == 0 else np.asarray(freq, float)[:n]
    ph = np.cumsum(f) / RATE
    if wave == "saw":
        return 2 * (ph % 1) - 1
    if wave == "square":
        return np.sign(np.sin(2 * np.pi * ph))
    return np.sin(2 * np.pi * ph)


def _sweep(a: float, b: float, d: float) -> np.ndarray:
    return np.geomspace(a, b, _n(d))


def _hp(x, cutoff):
    return x - _lowpass(x, cutoff)


def _bp(x, lo, hi):
    return _lowpass(_hp(x, lo), hi)


def _noise(d, rng):
    return rng.uniform(-1, 1, _n(d))


def _decay(d, rate):
    return np.exp(-_t(d) * rate)


def _ar(d, a, r):
    t = _t(d)
    return np.clip(np.minimum(t / max(a, 1e-4), (d - t) / max(r, 1e-4)), 0, 1)


def _rise(d, power=2.5):
    return (_t(d) / d) ** power


def _sweep_noise(d, c0, c1, rng, bands=7):
    """Noise through a filter whose cutoff glides from c0 to c1 (cross-faded bands)."""
    x = _noise(d, rng)
    stack = np.stack([_lowpass(x, c) for c in np.geomspace(c0, c1, bands)])
    p = np.linspace(0, bands - 1, x.size)
    i = np.minimum(p.astype(int), bands - 2)
    f = p - i
    ar = np.arange(x.size)
    return stack[i, ar] * (1 - f) + stack[i + 1, ar] * f


def _delay(x, k):
    if k <= 0:
        return x.copy()
    y = np.zeros_like(x)
    y[k:] = x[:-k]
    return y


def _reverb(stereo, wet=0.3, size=1.0, cutoff=3500):
    """A small multi-tap room: dense early taps, darker longer tail, decorrelated L/R."""
    out = stereo.copy()
    for ch, base in ((0, (0.031, 0.043, 0.059, 0.071, 0.089)), (1, (0.037, 0.047, 0.061, 0.079, 0.097))):
        x = stereo[:, ch]
        acc = np.zeros_like(x)
        for d in base:
            k = int(d * size * RATE * 2.2)
            g = 0.62
            y = x
            for _ in range(5):
                y = _delay(y, k) * g
                acc += y
        out[:, ch] += _lowpass(acc, cutoff) * wet / len(base)
    return out


# ========================================================================= instruments
def boom(rng, size=1.0):
    d = 2.4 * size
    t = _t(d)
    body = _osc(38 + 70 * np.exp(-t * 18), d) * np.exp(-t * 2.2 / size)
    thump = _lowpass(_noise(d, rng), 500) * np.exp(-t * 9) * 1.6
    sub = _osc(_sweep(72, 24, d), d) * np.exp(-t * 1.3 / size) * 0.8
    return (body + thump + sub) * 0.6


def crash(rng, d=2.2):
    return _hp(_noise(d, rng), 3200) * _decay(d, 2.3) * 0.5


def metal(f, d=1.5, rng=None):
    t = _t(d)
    out = np.zeros(t.size)
    for k, (m, a, r) in enumerate(((1, 1.0, 2.0), (2.41, 0.6, 2.8), (3.87, 0.45, 3.6), (5.58, 0.3, 4.6),
                                   (7.12, 0.2, 6.0))):
        out += np.sin(2 * np.pi * f * m * t + k) * a * np.exp(-t * r)
    return out * np.minimum(1, t / 0.002) * 0.35


def impact(rng, size=1.0):
    b = boom(rng, size)
    c = crash(rng, 2.0 * size)
    m = metal(140, 2.0 * size)
    out = b.copy()
    out[:c.size] += c * 0.7
    out[:m.size] += m * 0.25
    return out


def sub_drop(d=2.0):
    return _osc(_sweep(95, 22, d), d) * _decay(d, 1.1) * 0.9


def riser(rng, d):
    n = _sweep_noise(d, 250, 7000, rng) * _rise(d, 2.2) * 0.9
    tone = _lowpass(_osc(_sweep(90, 720, d), d, "saw"), 2500) * _rise(d, 3.0) * 0.18
    return n + tone


def whoosh(rng, d, up=True):
    c0, c1 = (350, 3500) if up else (3500, 350)
    return _sweep_noise(d, c0, c1, rng) * np.sin(np.pi * _t(d) / d) ** 2 * 0.9


def reverse_swell(rng, d):
    x = _lowpass(_noise(d, rng), 2600) + _hp(_noise(d, rng), 4000) * 0.4
    return x * _rise(d, 4.0) * 0.8


def thump(rng, f=52, gain=1.0):
    d = 0.45
    t = _t(d)
    return (_osc(f * (1 + 0.6 * np.exp(-t * 40)), d) * np.exp(-t * 12)
            + _lowpass(_noise(d, rng), 140) * np.exp(-t * 30) * 0.7) * gain


def heartbeat(rng, gain=1.0):
    a = thump(rng, 54, 1.0)
    b = thump(rng, 50, 0.7)
    out = np.zeros(_n(0.7))
    out[:a.size] += a
    k = _n(0.2)
    out[k:k + b.size] += b[:out.size - k]
    return out * gain


def bell(f, d=3.0):
    t = _t(d)
    out = np.zeros(t.size)
    for m, a, r in ((1, 1.0, 1.1), (2.0, 0.55, 1.6), (2.76, 0.38, 2.2), (4.07, 0.22, 3.0), (5.4, 0.12, 3.8)):
        out += (np.sin(2 * np.pi * f * m * t) + 0.5 * np.sin(2 * np.pi * f * m * 1.0021 * t)) * a * np.exp(-t * r)
    return out * np.minimum(1, t / 0.003) * 0.3


def celesta(f, d=1.8):
    t = _t(d)
    sig = np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t) + 0.12 * np.sin(8 * np.pi * f * t)
    return sig * np.exp(-t * 2.6) * np.minimum(1, t / 0.004) * 0.45


def piano(f, d=2.4):
    return (_pluck(f, d, decay=1.4, harm=0.4) + 0.18 * _pluck(2 * f, d, decay=2.6, harm=0.1)) * 0.5


def _formant(fr):
    return (np.exp(-((fr - 700) / 190) ** 2) + 0.7 * np.exp(-((fr - 1150) / 230) ** 2)
            + 0.25 * np.exp(-((fr - 2800) / 420) ** 2) + 0.06)


def choir(notes, d, rng, attack=None, release=None):
    t = _t(d)
    out = np.zeros(t.size)
    voices = 0
    for p in notes:
        f0 = _note(p)
        for det in (-0.07, 0.06):
            vib = 1 + 0.0045 * np.sin(2 * np.pi * (5.0 + rng.uniform(-0.4, 0.4)) * t + rng.uniform(0, 6))
            f = f0 * 2 ** (det / 12) * vib
            k = 1
            while k * f0 < 3400:
                out += np.sin(2 * np.pi * np.cumsum(f * k) / RATE + rng.uniform(0, 6)) * _formant(k * f0) / k ** 0.3
                k += 1
            voices += 1
    env = _ar(d, attack if attack is not None else d * 0.35, release if release is not None else d * 0.4)
    return out * env / max(1, voices) * 0.35


def brass(notes, d, rng, attack=0.25, release=0.6, braam=False):
    """Detuned saws through a filter that opens (swell) or slams open then closes (BRAAM)."""
    t = _t(d)
    x = np.zeros(t.size)
    for p in notes:
        for det in (-0.1, 0.0, 0.11):
            x += _osc(_note(p) * 2 ** (det / 12), d, "saw")
    x /= len(notes) * 3
    dark, bright = _lowpass(x, 380), _lowpass(x, 2600)
    w = np.exp(-t * 1.1) if braam else np.clip(t / max(attack * 2, 1e-3), 0, 1)
    return (dark * (1 - w) + bright * w) * _ar(d, 0.04 if braam else attack, release) * 1.3


def strings(notes, d, rng, trem=0.0, attack=None, release=None, cutoff=1900):
    t = _t(d)
    x = np.zeros(t.size)
    for p in notes:
        for det in (-0.08, -0.02, 0.03, 0.09):
            x += _osc(_note(p) * 2 ** (det / 12), d, "saw")
    x = _lowpass(x / (len(notes) * 4), cutoff)
    if trem:
        x *= 0.55 + 0.45 * np.sin(2 * np.pi * trem * t) ** 2
    return x * _ar(d, attack if attack is not None else d * 0.3, release if release is not None else 0.8) * 1.1


def taiko(rng, f=68, gain=1.0):
    d = 0.9
    t = _t(d)
    body = _osc(f * (1 + 1.3 * np.exp(-t * 26)), d) * np.exp(-t * 6.5)
    skin = _lowpass(_noise(d, rng), 900) * np.exp(-t * 24) * 0.7
    return (body + skin) * gain


def snare(rng, gain=1.0):
    d = 0.3
    t = _t(d)
    return (_hp(_noise(d, rng), 1400) * np.exp(-t * 17) * 0.6 + _osc(185, d) * np.exp(-t * 22) * 0.3) * gain


def growl(rng, d, f0=55):
    t = _t(d)
    wob = 1 + 0.07 * np.sin(2 * np.pi * 7 * t) + 0.25 * _lowpass(_noise(d, rng), 18) * 3
    f = f0 * np.geomspace(1.35, 0.8, t.size) * wob
    x = _osc(np.abs(f), d, "saw") + _noise(d, rng) * 0.5
    return _bp(x, 110, 1500) * _ar(d, 0.12, d * 0.55) * 1.6


def static(rng, d):
    gate = np.clip(0.5 + _lowpass(_noise(d, rng), 35) * 9, 0, 1)
    return _bp(_noise(d, rng), 900, 4200) * gate * 0.5


def beep(f=1250, d=0.09):
    return _osc(f, d) * _ar(d, 0.004, 0.03) * 0.35


def comm_open():
    out = np.zeros(_n(0.26))
    a, b = beep(1050), beep(1575)
    out[:a.size] += a
    k = _n(0.11)
    out[k:k + b.size] += b
    return out


def wind(rng, d):
    gust = np.clip(0.55 + _lowpass(_noise(d, rng), 0.45) * 40, 0.15, 1.0)
    return (_lowpass(_noise(d, rng), 650) + _bp(_noise(d, rng), 1500, 3500) * 0.12) * gust * 0.9


def rumble(rng, d):
    return _lowpass(_noise(d, rng), 110) * 2.2 + _lowpass(_noise(d, rng), 420) * 0.4


def engine_roar(rng, d):
    return (_lowpass(_noise(d, rng), 320) * 1.6 + _lowpass(_noise(d, rng), 1300) * 0.35) * _rise(d, 0.8)


def whine(d):
    t = _t(d)
    rate = 4 + 26 * t / d
    x = _osc(_sweep(60, 720, d), d, "saw") * (0.6 + 0.4 * np.sin(2 * np.pi * np.cumsum(rate) / RATE))
    return _lowpass(x, 2400) * _rise(d, 1.2) * 0.35


def beam(rng, d):
    t = _t(d)
    x = sum(_osc(f, d, "saw") for f in (110, 165.4, 221.1)) / 3
    x = x * (0.7 + 0.3 * np.sin(2 * np.pi * 31 * t)) + _bp(_noise(d, rng), 600, 3000) * 0.4
    return _lowpass(x, 3200) * _ar(d, 0.03, 0.15) * 0.55


def tinnitus(d):
    return _osc(3400, d) * _decay(d, 0.9) * np.minimum(1, _t(d) / 0.3) * 0.25


def klaxon(d=0.5):
    half = d / 2
    x = np.concatenate([_osc(740, half, "square"), _osc(560, half, "square")])
    return _lowpass(x, 1800) * 0.18


def chitter(rng):
    d = 0.03
    return _bp(_noise(d, rng), 2000, 5500) * _decay(d, 140) * 0.8


def shing(rng):
    m = metal(2650, 1.6)
    w = whoosh(rng, 0.35)
    out = m * 0.6
    out[:w.size] += w * 0.5
    return out


def clang(rng):
    a, b = metal(520, 2.2), metal(1310, 1.3)
    out = a.copy()
    out[:b.size] += b * 0.6
    tr = _hp(_noise(0.04, rng), 2500) * _decay(0.04, 90)
    out[:tr.size] += tr
    return out * 1.3


def whistle(d=0.9, hi=1900, lo=450):
    t = _t(d)
    f = np.geomspace(hi, lo, t.size) * (1 + 0.01 * np.sin(2 * np.pi * 9 * t))
    return _osc(f, d) * _ar(d, 0.08, 0.2) * 0.22


def buzz(rng, d):
    x = _lowpass(_osc(100, d, "square"), 1600) * 0.4
    gate = (np.repeat(rng.random(int(d * 18) + 1), _n(1 / 18) + 1)[:_n(d)] > 0.45).astype(float)
    return x * _lowpass(gate, 60)


def hiss(rng, d):
    return _hp(_noise(d, rng), 2500) * _ar(d, 0.02, d * 0.8) * 0.4


# =============================================================================== cue
class Cue:
    """Two stereo stems on one timeline."""

    def __init__(self, d: float, seed: int):
        self.d = d
        self.rng = np.random.default_rng(seed)
        self.stems = {"music": np.zeros((_n(d), 2)), "fx": np.zeros((_n(d), 2))}

    def add(self, stem: str, sig: np.ndarray, at: float, gain: float = 1.0, pan: float = 0.5) -> None:
        buf = self.stems[stem]
        i = int(at * RATE)
        if i >= len(buf) or sig.size == 0:
            return
        j = min(len(buf), i + sig.size)
        s = sig[:j - i] * gain
        pan = min(1.0, max(0.0, pan))
        buf[i:j, 0] += s * min(1.0, 2 * (1 - pan))
        buf[i:j, 1] += s * min(1.0, 2 * pan)

    def m(self, sig, at, gain=1.0, pan=0.5):
        self.add("music", sig, at, gain, pan)

    def fx(self, sig, at, gain=1.0, pan=0.5):
        self.add("fx", sig, at, gain, pan)

    def pad(self, notes, at, d, gain=0.5, bright=0.25):
        self.m(_pad([_note(p) for p in notes], d, self.rng, bright), at, gain)

    def bass(self, note, at, d, gain=0.5):
        self.m(_pluck(_note(note), d, decay=0.9, harm=0.2), at, gain)

    def render(self) -> dict[str, np.ndarray]:
        out = {}
        for name, x in self.stems.items():
            x = _reverb(x, wet=0.38 if name == "music" else 0.22, size=1.3 if name == "music" else 0.9)
            k = _n(0.04)                                  # click-free edges
            x[:k] *= np.linspace(0, 1, k)[:, None]
            x[-k:] *= np.linspace(1, 0, k)[:, None]
            out[name] = np.tanh(x * 0.95)
        return out


def _ostinato(c: Cue, pattern, t0, t1, step, gain=0.32):
    k = 0
    t = t0
    while t < t1 - 0.05:
        p = pattern[k % len(pattern)]
        s = _lowpass(_pluck(_note(p), step * 2.5, decay=7, harm=0.9), 1400)
        c.m(s, t, gain, 0.45 if k % 2 else 0.55)
        t += step
        k += 1


def _drums(c: Cue, t0, t1, beat, gain=1.0, fill_every=8):
    b = 0
    t = t0
    while t < t1 - 0.05:
        if b % 2 == 0:
            c.m(taiko(c.rng, 62), t, 0.55 * gain)
        else:
            c.m(snare(c.rng), t, 0.35 * gain)
        c.m(_hp(_noise(0.04, c.rng), 6000) * _decay(0.04, 70), t + beat / 2, 0.08 * gain, 0.35 + 0.3 * (b % 2))
        if fill_every and b % fill_every == fill_every - 1:
            for k in range(3):
                c.m(taiko(c.rng, 90 - k * 12), t + beat * (0.25 + k * 0.25), 0.3 * gain, 0.3 + 0.2 * k)
        t += beat
        b += 1


def _motif(c: Cue, at, durs, instrument, gain, transpose=0, stem="music"):
    t = at
    for p, d in zip(MOTIF, durs):
        sig = instrument(p + transpose, d)
        c.add(stem, sig, t, gain)
        t += d


# ============================================================================ chapters
def cue_cold() -> Cue:
    c = Cue(CUE_LEN["cold"], 1)
    r = c.rng
    c.m(_osc(73.4, 6.0) * _ar(6.0, 3.0, 1.0) * 0.28 + _osc(110, 6.0) * _ar(6.0, 3.5, 1.0) * 0.1, 0)
    c.pad([50, 57, 62], 2.5, 3.5, 0.22, 0.08)
    for i, at in enumerate((1.1, 2.5, 3.9)):
        c.fx(heartbeat(r), at, (0.95, 0.8, 0.6)[i])
    c.fx(_osc(_sweep(180, 820, 1.2), 1.2) * _ar(1.2, 0.3, 0.4) * 0.2, 1.0)        # ORA powers on
    c.fx(bell(1568, 1.6), 2.15, 0.25)
    for k in range(42):                                                         # the status line types
        c.fx(beep(1700 + 200 * (k % 3), 0.012), 2.4 + k / 30, 0.18, 0.45 + 0.1 * (k % 2))
    c.fx(reverse_swell(r, 1.0), 5.0, 0.35)
    return c


def cue_smiths() -> Cue:
    c = Cue(CUE_LEN["smiths"], 2)
    r = c.rng
    prog = [([50, 57, 62, 66, 69], 38), ([47, 54, 59, 62, 66], 35), ([43, 50, 55, 59, 62], 31),
            ([45, 52, 57, 61, 64], 33)]
    for i, (ch, root) in enumerate(prog):
        c.pad(ch, i * 5.0, 6.0, 0.5, 0.22)
        c.bass(root, i * 5.0, 5.5, 0.45)
    for k in range(9):                                                          # the ring flies together
        c.fx(whoosh(r, 2.2), 0.2 + k * 0.15, 0.1, 0.2 + 0.07 * k)
        c.fx(metal(880 + 70 * k, 0.6), 2.4 + k * 0.15, 0.14, 0.2 + 0.07 * k)
    c.fx(reverse_swell(r, 1.0), 2.4, 0.3)
    c.fx(boom(r, 0.7), 3.4, 0.55)                                               # ...and locks
    c.m(bell(_note(62), 4.0), 3.4, 0.45)
    c.m(bell(_note(74), 3.0), 3.45, 0.25)
    xs = [-470, -340, 330, 470, -300, 300, 0]
    for i, p in enumerate([62, 66, 69, 71, 74, 78, 81]):                        # a note for every world
        at = 5.1 + i * 0.9
        c.m(celesta(_note(p)), at, 0.55, 0.5 + xs[i] / 1100)
        c.m(bell(_note(p + 12), 2.0), at, 0.12, 0.5 + xs[i] / 1100)
        c.fx(_hp(_noise(0.4, r), 5000) * _decay(0.4, 9), at - 0.55, 0.12, 0.5 + xs[i] / 1300)
    for i, p in enumerate([74, 78, 81]):                                        # three Keys
        at = 12.2 + i * 0.4
        c.m(bell(_note(p), 3.0), at, 0.4, 0.43 + 0.07 * i)
        c.m(celesta(_note(p + 12)), at + 0.06, 0.25, 0.43 + 0.07 * i)
    c.m(choir([62, 66, 69], 5.4, r), 12.0, 0.45)
    for k, x in enumerate([-300, 330, 470, -340, -470]):                        # the guardians stir
        at = 14.0 + k * 0.3
        c.fx(growl(r, 0.9, 50 + 9 * k), at, 0.4, 0.5 + x / 1100)
        c.m(taiko(r, 55), at, 0.35, 0.5 + x / 1100)
    c.m(choir([74, 78, 81], 3.0, r, 0.8, 1.2), 17.2, 0.5, 0.7)                  # the Makers leave
    c.fx(whoosh(r, 2.0), 17.7, 0.25, 0.85)
    c.m(bell(1760, 2.5), 17.8, 0.18, 0.8)
    return c


def cue_dravos() -> Cue:
    c = Cue(CUE_LEN["dravos"], 3)
    r = c.rng
    c.pad([50, 53, 57], 0, 7.5, 0.42, 0.15)
    c.pad([50, 53, 56], 7.0, 4.6, 0.42, 0.2)
    c.m(_osc(55, 9.0, "saw") * _ar(9.0, 1.0, 2.0) * 0.05, 0, 0.6, 0.4)          # the ship's hum
    beats = [0.4, 2.0, 3.6, 5.2, 6.6, 7.8, 8.8, 9.6, 10.2, 10.7]
    for i, at in enumerate(beats):                                              # a pulse, quickening
        c.fx(thump(r, 50, 0.6 + 0.04 * i), at)
    c.m(bell(_note(74), 4.0), 2.0, 0.4, 0.35)                                    # the Key wakes, wrong
    c.m(bell(_note(74) * 1.03, 4.0), 2.0, 0.3, 0.35)
    c.m(strings([62, 65, 68], 5.4, r, trem=11, attack=4.5, release=0.1), 5.6, 0.5)
    c.fx(_bp(_noise(3.0, r), 1800, 4000) * _ar(3.0, 1.2, 1.2) * (0.5 + 0.5 * np.sin(2 * np.pi * 6 * _t(3.0))),
         6.0, 0.12, 0.3)                                                        # listening...
    c.fx(riser(r, 3.6), 7.4, 0.55)
    c.fx(impact(r, 1.2), 11.4, 0.95)                                            # ...and something answers
    c.fx(sub_drop(2.4), 11.4, 0.6)
    c.fx(growl(r, 2.4, 44), 11.6, 0.5, 0.62)
    c.m(brass([38, 45, 50, 53], 2.6, r, braam=True), 11.4, 0.8)
    c.m(choir([50, 51, 57], 2.4, r, 0.4, 0.8), 11.6, 0.35)
    return c


def cue_fall() -> Cue:
    c = Cue(CUE_LEN["fall"], 4)
    r = c.rng
    t, gap = 0.2, 0.6                                                           # the Forge spins up
    while t < 3.0:
        c.m(taiko(r, 60), t, 0.5)
        t += gap
        gap = max(0.14, gap * 0.82)
    c.fx(whine(3.0), 0.0, 0.5, 0.3)
    _ostinato(c, [38, 38, 50, 38, 41, 38, 50, 40], 3.0, 9.0, 0.214)
    _drums(c, 3.0, 9.0, 0.428, 0.9)
    for at in (3.0, 4.71, 6.42):
        c.m(brass([38, 45, 50, 53], 1.2, r, braam=True), at, 0.55)
    c.m(strings([74, 77, 81, 80], 5.0, r, trem=13, attack=4.0, release=0.05), 4.0, 0.45)
    c.fx(impact(r, 0.6), 3.0, 0.5, 0.25)                                        # the beam fires
    c.fx(beam(r, 6.0), 3.0, 0.4, 0.55)
    for at in (3.1, 4.3, 5.5, 6.7, 7.9):
        c.fx(klaxon(), at, 0.35, 0.75)
    c.fx(comm_open(), 3.55, 0.5, 0.35)
    c.fx(static(r, 5.2), 3.6, 0.22, 0.35)
    c.fx(rumble(r, 5.0) * _rise(5.0, 1.6), 4.0, 0.6, 0.65)
    c.fx(impact(r, 1.7), 9.0, 1.0, 0.65)                                        # Earth-Prime breaks
    c.fx(crash(r, 3.0), 9.0, 0.6, 0.65)
    c.fx(rumble(r, 5.0) * _decay(5.0, 0.7), 9.0, 0.8, 0.65)
    c.fx(tinnitus(3.0), 9.05, 0.3)
    c.fx(boom(r, 0.8), 10.0, 0.6, 0.3)                                          # the Warlord speaks
    c.fx(growl(r, 3.0, 40), 10.0, 0.45, 0.3)
    c.m(brass([38, 41, 44, 50], 3.6, r, braam=True), 10.0, 0.85)
    c.m(choir([50, 53, 56], 3.6, r, 0.2, 1.0), 10.0, 0.35)
    for k in range(20):                                                         # the Sun Key escapes
        at = 13.8 + k * 0.12
        p = [62, 66, 69, 74][k % 4] + 12 * (k // 8)
        c.m(celesta(_note(p), 1.0), at, 0.22 + 0.01 * k, 0.2 + 0.4 * k / 20)
    c.fx(whoosh(r, 2.4), 13.8, 0.3, 0.45)
    for i, p in enumerate([62, 66, 69, 74]):
        c.m(bell(_note(p), 3.0), 16.2 + i * 0.03, 0.3, 0.6)
    c.pad([50, 53, 57], 16.3, 1.7, 0.35, 0.12)
    return c


def cue_swarm() -> Cue:
    c = Cue(CUE_LEN["swarm"], 5)
    r = c.rng
    c.fx(whoosh(r, 0.8), 0.6, 0.3, 0.5)                                         # the sword rises
    c.fx(shing(r), 1.45, 0.5)
    c.fx(boom(r, 0.9), 1.4, 0.7)
    beat = 0.435
    _drums(c, 1.4, 17.0, beat, 1.0)
    _ostinato(c, [38, 50, 38, 48, 38, 50, 41, 43], 1.4, 12.0, beat / 2, 0.3)
    for at in np.arange(1.4, 12.0, beat * 8):
        c.m(brass([38, 45, 50], 1.4, r, braam=True), at, 0.5)
    for _ in range(int(5.9 * 26)):                                              # the swarm chitters
        c.fx(chitter(r), r.uniform(1.5, 7.4), r.uniform(0.25, 0.6), r.uniform(0.1, 0.9))
    for i in range(6):                                                          # raiders scream out
        c.fx(whoosh(r, 1.2), 2.5 + i * 0.9, 0.22, 0.15 if i % 2 else 0.85)
    c.fx(wind(r, 9.0), 8.0, 0.25)
    c.fx(impact(r, 1.4), 12.0, 1.0)                                             # the Sand Wyrm erupts
    c.fx(rumble(r, 2.8) * _decay(2.8, 0.8), 12.0, 0.8)
    c.fx(growl(r, 2.6, 46), 12.15, 0.65)
    c.fx(_hp(_noise(1.6, r), 2000) * _decay(1.6, 1.8), 12.0, 0.3)
    c.m(brass([38, 45, 50, 53], 3.0, r, braam=True), 12.0, 0.75)
    c.m(choir([38 + 12, 45 + 12, 50 + 12], 5.0, r, 0.3, 1.2), 12.0, 0.4)
    for i, p in enumerate([50, 53, 57, 62]):                                     # the other guardians
        at = 13.8 + i * 0.45
        c.fx(growl(r, 0.8, 56 + 11 * i), at, 0.35, 0.2 + 0.2 * i)
        c.m(brass([p - 12, p], 0.6, r, braam=True), at, 0.45)
    return c


def cue_corps() -> Cue:
    c = Cue(CUE_LEN["corps"], 6)
    r = c.rng
    c.m(strings([50, 57, 62, 66], 5.2, r, attack=1.0, release=0.5), 0, 0.5)     # the Corps rises
    c.bass(38, 0.8, 4.0, 0.5)
    _motif(c, 0.8, [0.6, 0.6, 0.3, 0.3, 1.4], lambda p, d: brass([p - 12, p], d + 0.2, r, 0.05, 0.25), 0.55)
    for at in (0.8, 3.2):
        c.m(taiko(r, 58), at, 0.6)
    for k in range(int(1.5 / 0.06)):                                            # snare roll into battle
        c.m(snare(r, 0.3 + 0.7 * k / 25), 3.5 + k * 0.06, 0.4)
    c.fx(engine_roar(r, 3.2) * np.sin(np.pi * _t(3.2) / 3.2), 0.3, 0.35, 0.25)
    c.fx(whoosh(r, 2.0, False), 3.0, 0.3, 0.85)
    beat = 0.4
    _drums(c, 5.0, 12.8, beat, 1.0)
    _ostinato(c, [50, 50, 57, 50, 55, 50, 57, 52], 5.0, 8.8, beat / 2, 0.3)
    c.m(brass([50, 57, 62], 1.2, r, braam=True), 5.0, 0.5)
    for at in (6.5, 7.4, 8.1):                                                  # raiders fall: hope
        c.fx(boom(r, 0.5), at, 0.5, 0.75)
        c.fx(crash(r, 1.0), at, 0.25, 0.75)
    c.m(brass([38, 44, 50], 4.0, r, braam=True), 8.8, 0.95)                      # a dreadnought
    c.fx(rumble(r, 4.0), 8.8, 0.45, 0.85)
    for at in (9.0, 9.6, 10.2):
        c.fx(klaxon(), at, 0.3, 0.35)
    _ostinato(c, [50, 50, 53, 50, 56, 50, 53, 48], 8.8, 12.8, beat / 2, 0.3)
    c.m(choir([62, 65, 69], 2.4, r, 0.6, 0.6), 10.4, 0.35)
    for at in (10.8, 11.3, 11.7, 12.2, 12.6, 13.0, 13.3, 13.6):                 # and the Corps falls
        c.fx(boom(r, 0.55), at, 0.55, 0.4)
        c.fx(crash(r, 1.2), at, 0.25, 0.4)
    c.m(_osc(73.4, 1.8) * _ar(1.8, 0.05, 0.6) * 0.35, 12.8)                      # "They failed."
    c.fx(buzz(r, 1.0), 13.4, 0.4, 0.15)
    c.fx(comm_open(), 14.35, 0.5, 0.4)
    c.fx(static(r, 2.6), 14.4, 0.12, 0.4)
    c.pad([50, 53, 57], 14.3, 2.7, 0.3, 0.1)
    for i, p in enumerate([62, 65, 64, 62]):                                     # a lament
        c.m(piano(_note(p)), 14.6 + i * 0.6, 0.35)
    return c


def cue_voyager() -> Cue:
    c = Cue(CUE_LEN["voyager"], 7)
    r = c.rng
    c.fx(wind(r, 18.0), 0, 0.3)
    c.pad([50, 57, 62], 0, 8.6, 0.25, 0.08)
    for at, p in ((1.0, 74), (2.2, 69), (3.4, 71), (4.6, 66), (6.5, 69), (7.6, 62)):
        c.m(piano(_note(p), 3.0), at, 0.33)
    c.fx(engine_roar(r, 3.5), 0.5, 0.5)                                          # the pod comes down
    c.fx(boom(r, 0.5), 4.0, 0.55)                                               # ...and lands
    c.fx(_hp(_noise(0.3, r), 2500) * _decay(0.3, 12), 4.0, 0.3)
    c.fx(comm_open(), 4.55, 0.5, 0.45)
    c.fx(bell(1318, 1.5), 4.85, 0.2, 0.45)
    c.fx(hiss(r, 0.7), 8.25, 0.35, 0.62)                                        # the hatch
    c.pad([50, 57, 62, 66], 8.4, 3.6, 0.38, 0.2)
    c.m(strings([69, 70], 1.0, r, trem=14, attack=0.8, release=0.05), 10.0, 0.25)
    c.fx(_osc(_sweep(300, 950, 1.0), 1.0) * _rise(1.0, 2) * 0.2 + whoosh(r, 1.0) * 0.4, 10.0, 0.6, 0.85)
    c.fx(whoosh(r, 0.25), 10.85, 0.4, 0.62)
    c.fx(clang(r), 11.0, 0.75, 0.62)                                            # the parry
    c.fx(whistle(1.4, 1500, 420), 11.05, 0.6, 0.85)
    _motif(c, 12.4, [0.8, 0.8, 0.4, 0.4, 1.6],                                  # the Voyager's theme
           lambda p, d: strings([p], d + 0.5, r, attack=0.15, release=0.4, cutoff=2600), 0.55)
    _motif(c, 12.4, [0.8, 0.8, 0.4, 0.4, 1.6], lambda p, d: piano(_note(p + 12), d + 1.0), 0.18)
    for at, ch, root, d in ((12.4, [50, 57, 62, 66], 38, 2.4), (14.8, [47, 54, 59, 62], 35, 0.9),
                            (15.6, [45, 52, 57, 61, 64], 33, 2.4)):
        c.pad(ch, at, d + 0.5, 0.45, 0.25)
        c.bass(root, at, d + 0.4, 0.45)
    c.m(choir([62, 66, 69, 74], 2.4, r, 0.8, 0.05), 15.6, 0.5)                   # "That pilot is you."
    for k in range(int(2.3 / 0.07)):
        c.m(taiko(r, 58, 0.15 + 0.85 * (k / 33) ** 2), 15.6 + k * 0.07, 0.4)
    c.fx(riser(r, 2.0), 16.0, 0.5)
    return c


def cue_title() -> Cue:
    c = Cue(CUE_LEN["title"], 8)
    r = c.rng
    c.fx(reverse_swell(r, 0.35), 0.0, 0.6)
    c.fx(impact(r, 1.5), 0.35, 1.0)                                             # SLAM
    c.fx(crash(r, 3.5), 0.35, 0.6)
    c.m(brass([38, 50, 57, 62, 66], 5.5, r, braam=True), 0.35, 0.85)
    c.m(choir([62, 66, 69, 74], 7.5, r, 0.3, 3.5), 0.45, 0.45)
    c.m(bell(_note(74), 5.0), 0.4, 0.3, 0.4)
    c.m(bell(_note(78), 5.0), 0.42, 0.25, 0.6)
    c.bass(26 + 12, 0.35, 6.0, 0.55)
    return c


CUES = {"cold": cue_cold, "smiths": cue_smiths, "dravos": cue_dravos, "fall": cue_fall, "swarm": cue_swarm,
        "corps": cue_corps, "voyager": cue_voyager, "title": cue_title}


def render(name: str) -> dict[str, np.ndarray]:
    return CUES[name]().render()


_PCM: dict[str, dict[str, np.ndarray]] = {}      # rendered once per session (cues are deterministic)
_PCM_LOCK = threading.Lock()


# ============================================================================= player
class IntroScore:
    """Renders the cues in the background and plays each chapter's stems in sync."""

    MUSIC_CH, FX_CH = 2, 3                              # Music owns 0 and 1

    def __init__(self, game, order: list[str]):
        self.game = game
        self.order = [s for s in order if s in CUES]
        self.ready = _PCM
        self._lock = _PCM_LOCK
        self.playing: str | None = None
        self.want: str | None = None
        self.closed = False
        self.mono = pygame.mixer.get_init()[2] == 1
        pygame.mixer.set_reserved(4)
        self.ch = {"music": pygame.mixer.Channel(self.MUSIC_CH), "fx": pygame.mixer.Channel(self.FX_CH)}
        self._build_sfx()
        threading.Thread(target=self._render_all, daemon=True).start()

    def _build_sfx(self) -> None:
        """Small one-shots the intro triggers live (random meteors, laser fire)."""
        a = self.game.audio
        rng = np.random.default_rng(9)
        s = a.sounds
        s.setdefault("intro_pew_a", a._make(_lowpass(_osc(_sweep(1900, 700, 0.11), 0.11, "square"), 3500)
                                            * _ar(0.11, 0.003, 0.08) * 0.16))
        s.setdefault("intro_pew_r", a._make(_lowpass(_osc(_sweep(900, 260, 0.14), 0.14, "saw"), 2600)
                                            * _ar(0.14, 0.003, 0.1) * 0.16))
        s.setdefault("intro_whistle", a._make(whistle(0.8, 2200, 600)))
        s.setdefault("intro_thud", a._make(np.tanh(thump(rng, 60, 0.9) + _lowpass(_noise(0.45, rng), 900)
                                                   * _decay(0.45, 14) * 0.5)))

    def _next_job(self) -> str | None:
        """The chapter on screen first (the player may have skipped ahead), then the rest in order."""
        with self._lock:
            if self.want is not None and self.want not in self.ready:
                return self.want
            start = self.order.index(self.want) if self.want in self.order else 0
            for name in self.order[start:] + self.order[:start]:
                if name not in self.ready:
                    return name
        return None

    def _render_all(self) -> None:
        import time
        from .. import config
        while not self.closed:
            if config.IS_ANDROID:
                time.sleep(0.01)                     # phones: give the game's frames room
            name = self._next_job()
            if name is None:
                return
            try:
                from pathlib import Path
                from . import audio_cache
                fp = audio_cache.fingerprint(Path(__file__))
                pcm = {k: audio_cache.load(f"intro_{name}_{k}", fp) for k in ("music", "fx")}
                if any(v is None for v in pcm.values()):          # phones: rendered once, ever
                    stems = render(name)
                    pcm = {k: (np.clip(v, -1, 1) * 32767).astype(np.int16) for k, v in stems.items()}
                    for k, v in pcm.items():
                        audio_cache.save(f"intro_{name}_{k}", fp, v)
            except Exception as exc:  # pragma: no cover - never let sound break the intro
                print(f"[intro audio] {name}: {exc}")
                pcm = {}                                 # that chapter plays silent; the rest still render
            with self._lock:
                self.ready[name] = pcm

    def _volumes(self) -> dict[str, float]:
        return {"music": min(1.0, self.game.music.volume * 1.6), "fx": min(1.0, self.game.audio.volume * 1.6)}

    def play(self, name: str, offset: float = 0.0, keep_tail: bool = False) -> None:
        """Start chapter ``name`` (``offset`` seconds in). ``keep_tail`` lets the old cue ring out."""
        if self.closed:
            return
        if not keep_tail:
            for ch in self.ch.values():
                ch.fadeout(200)
        self.want = name if name in CUES else None
        self.playing = None
        if self.want is not None:
            self._start(offset)

    def update(self, lt: float) -> None:
        """Start a cue that finished rendering late, at the right point in the picture."""
        if not self.closed and self.want is not None and self.playing != self.want:
            if lt < CUE_LEN[self.want] - 0.5:
                self._start(lt)

    def _start(self, offset: float) -> None:
        with self._lock:
            stems = self.ready.get(self.want)
        if stems is None:
            return
        i = int(max(0.0, offset) * RATE)
        vols = self._volumes()
        for k, pcm in stems.items():
            part = pcm[i:]
            if part.shape[0] < RATE // 10:
                continue
            if self.mono:
                part = part.mean(axis=1).astype(np.int16)
            snd = pygame.sndarray.make_sound(np.ascontiguousarray(part))
            ch = self.ch[k]
            ch.stop()
            ch.set_volume(vols[k])
            ch.play(snd)
        self.playing = self.want

    def close(self, fade_ms: int = 600) -> None:
        if self.closed:
            return
        self.closed = True
        for ch in self.ch.values():
            ch.fadeout(fade_ms)
        try:
            pygame.mixer.set_reserved(2)
        except pygame.error:
            pass

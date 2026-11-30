"""Phones: keep synthesised audio on disk so it is only ever rendered once.

Music tracks and the intro score are generated with numpy at runtime. On a
phone that costs seconds of CPU and makes gameplay stutter whenever a track
first plays. After the first render the int16 PCM is saved in the app's
private storage and loaded instantly from then on. Each file is fingerprinted
with the generator's source, so changing the music invalidates the old cache.
Desktop builds don't use it (they render quickly).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from .. import config


def _dir() -> Path:
    return config.SAVE_FILE.parent / "audio_cache"


def fingerprint(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(Path(p).read_bytes() if isinstance(p, Path) else repr(p).encode())
    return h.hexdigest()[:12]


def load(name: str, fp: str) -> np.ndarray | None:
    if not config.IS_ANDROID:
        return None
    path = _dir() / f"{name}_{fp}.npy"
    try:
        return np.load(path) if path.exists() else None
    except Exception:
        return None


def save(name: str, fp: str, pcm: np.ndarray) -> None:
    if not config.IS_ANDROID:
        return
    try:
        d = _dir()
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob(f"{name}_*.npy"):          # drop stale renders of this track
            old.unlink()
        np.save(d / f"{name}_{fp}.npy", pcm)
    except Exception:
        pass

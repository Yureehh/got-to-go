import numpy as np, tempfile, wave
from pathlib import Path
from effects import EFFECTS, RANDOM

assert list(EFFECTS) == ["transmission", "crows", "dust", "smoke", "ragequit", "beam", "peaceout"]
assert RANDOM not in EFFECTS
live = np.full((72, 128, 3), 50, np.uint8)
bg = np.full((72, 128, 3), 200, np.uint8)
person = np.zeros((72, 128), np.float32); person[20:60, 40:90] = 1
for name, e in EFFECTS.items():
    for mask in (person, np.zeros_like(person), np.ones_like(person)):  # normal, nobody, full frame
        assert np.array_equal(e.fn(live, bg, mask, 0.0), live), name
        assert np.array_equal(e.fn(live, bg, mask, 1.0), bg), name
        for t in (0.1, 0.5, 0.9):
            out = e.fn(live, bg, mask, t)
            assert out.shape == live.shape and out.dtype == np.uint8, name
    assert 0.2 <= e.duration <= 1.0, name
    with tempfile.TemporaryDirectory() as d:
        e.sound(Path(d) / "s.wav")
        with wave.open(str(Path(d) / "s.wav")) as w:
            assert w.getframerate() == 44100 and w.getsampwidth() == 2 and w.getnframes() > 0, name
print("ok")

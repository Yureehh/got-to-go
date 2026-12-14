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

from g2g import Teleport, load_settings, can_toggle
tp = Teleport(np.random.default_rng(1))
used = tp.toggle(RANDOM, 0.0)
assert used in EFFECTS and tp.state == "VANISHING"
assert tp.toggle("crows", 0.01) is None                    # mid-animation: ignored
assert np.array_equal(tp.frame(live, bg, person, 5.0), bg) and tp.state == "INVISIBLE"
assert tp.toggle(RANDOM, 6.0) == used                      # comes back the same way
tp.frame(live, bg, person, 9.0)
assert tp.state == "VISIBLE"
assert np.array_equal(tp.frame(live, bg, person, 10.0), live)
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "s.json"; p.write_text('{"effect": "kamehameha"}')
    assert load_settings(p)["effect"] == "transmission"
assert can_toggle(None) and can_toggle(bg) is None
print("ok")

import cv2
import numpy as np

import tempfile
from pathlib import Path

from g2g import GestureArm, composite, gesture_fail, is_goku

# --- GestureArm: holding fires once, release + cooldown re-arms ---
arm = GestureArm()
fires = sum(arm.update(True, i / 30) for i in range(90))  # hold 3 s
assert fires == 1, fires
t = 3.0
assert not any(arm.update(False, t + i / 30) for i in range(5))  # brief release < 0.3 s
assert not any(arm.update(True, t + 0.2 + i / 30) for i in range(30))  # still locked
t = 4.5
for i in range(40):  # release 0.3 s + cooldown 0.5 s
    arm.update(False, t + i / 30)
assert sum(arm.update(True, 6.0 + i / 30) for i in range(30)) == 1

# --- grace: one dropped detection frame mid-hold doesn't reset it ---
arm = GestureArm()
seq = [True] * 8 + [False] + [True] * 10   # 0.63 s with a 1-frame gap
assert sum(arm.update(a, i / 30) for i, a in enumerate(seq)) == 1
arm = GestureArm()
seq = [True] * 8 + [False] * 9 + [True] * 10  # 0.3 s gap: hold restarts, too short to fire
assert sum(arm.update(a, i / 30) for i, a in enumerate(seq)) == 0

# --- is_goku: hand built around a face at x=200..300, y=100, eyes at y=150 ---
face = (200, 100, 100, 150)
pts = [(250, 300)] * 21                     # everything collapsed on the wrist = folded
pts[6], pts[8] = (245, 200), (245, 120)     # index extended, tip on forehead
pts[10], pts[12] = (260, 200), (262, 118)   # middle extended, close to index
pts[14], pts[16] = (270, 220), (268, 260)   # ring folded
pts[18], pts[20] = (280, 230), (278, 265)   # pinky folded
assert is_goku(pts, face)

far = list(pts); far[12] = (300, 118)                          # fingers apart
assert not is_goku(far, face)
ring_up = list(pts); ring_up[16] = (270, 110)                  # ring extended
assert not is_goku(ring_up, face)
low = [(x, y + 100) for x, y in pts]                           # touching the chin area
assert not is_goku(low, face)
high = [(x, y - 55) for x, y in pts]                           # tips at the hairline
assert is_goku(high, face)

# --- 3D: index pointing at the camera looks short in 2D but is straight in 3D ---
short = list(pts); short[8] = (245, 190)                       # 2D tip barely past PIP
short = [(x, y) for x, y in short]; short[12] = (247, 188)
assert gesture_fail(short, face) == "index not straight"
world = [(0, 0, 0)] * 21
world[6], world[8] = (0, -0.04, 0), (0, -0.05, -0.04)          # tip far away in depth
world[10], world[12] = (0.01, -0.04, 0), (0.01, -0.05, -0.04)
world[14], world[16] = (0.02, -0.04, 0), (0.02, -0.02, 0)      # ring folded
world[18], world[20] = (0.03, -0.035, 0), (0.03, -0.02, 0)     # pinky folded
short = [(x, y - 60) for x, y in short]                        # and on the forehead
assert gesture_fail(short, face, world) is None, gesture_fail(short, face, world)

# --- per-effect gestures on synthetic hands (pixels; world = same shape in meters) ---
from g2g import GestureReader

def hand(x, yw, up=("index", "middle"), spread=0.0, s=50, thumb_tip=None):
    """A hand with its wrist at (x, yw), palm length s, the `up` fingers straight up, the rest folded."""
    pts = [(x, yw)] * 21
    for (mcp, pip, tip), dx in zip(((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)), (-0.15, 0.05, 0.25, 0.45)):
        name = ("index", "middle", "ring", "pinky")[(mcp - 5) // 4]
        bx = x + dx * s
        pts[mcp] = (bx, yw - s)
        if name in up:
            fan = (-1 if name == "index" else 1) * spread * s
            pts[pip], pts[tip] = (bx + fan / 2, yw - 1.4 * s), (bx + fan, yw - 2 * s)
        else:
            pts[pip], pts[tip] = (bx, yw - 1.3 * s), (bx, yw - 0.8 * s)
    pts[1], pts[2], pts[3], pts[4] = (x - 0.3 * s, yw - 0.3 * s), (x - 0.5 * s, yw - 0.5 * s), (x - 0.7 * s, yw - 0.7 * s), thumb_tip or (x - 0.8 * s, yw - 0.9 * s)
    return pts, [(px / 1000, py / 1000, 0.0) for px, py in pts]

def read(hands, face=(200, 100, 100, 150), now=0.0, r=None):
    r = r or GestureReader()
    return r.read([h[0] for h in hands], [h[1] for h in hands], face, now)

assert read([hand(250, 220)]) == "transmission"                     # two fingers on the forehead
assert read([hand(250, 220, spread=0.05)]) == "transmission"        # ...a bit apart: still Goku
assert read([hand(250, 220, spread=0.6)]) == "peaceout"             # a V up by the forehead is a V (seen live as Goku)
assert read([hand(250, 290, spread=0.6)]) == "peaceout"             # ...and in front of the mouth, not Itachi
assert read([hand(250, 220, spread=0.12)]) is None                  # half-open: neither, so the two never flicker
assert read([hand(250, 290)]) == "crows"                            # ...in front of the mouth
assert read([hand(250, 400)]) == "beam"                             # ...on the chest
assert read([hand(295, 290)]) is None                               # ...resting on the cheek: nothing
assert read([hand(250, 300, spread=0.6)]) == "peaceout"             # V sign
assert read([hand(250, 300, spread=0.6)], face=None) == "peaceout"  # V needs no face
assert read([hand(120, 230, up=("index", "middle", "ring", "pinky")),
             hand(380, 230, up=("index", "middle", "ring", "pinky"))]) == "ragequit"   # both hands up
assert read([hand(120, 230, up=("index", "middle", "ring", "pinky"))]) is None           # one open hand: nothing
assert read([hand(120, 300, up=("index", "middle", "ring", "pinky")),
             hand(380, 300, up=("index", "middle", "ring", "pinky"))]) == "ragequit"   # hands up at face height is enough
assert read([hand(120, 420, up=("index", "middle", "ring", "pinky")),
             hand(380, 420, up=("index", "middle", "ring", "pinky"))]) is None          # open hands down low: nothing
assert read([hand(250, 300, up=())]) is None                         # a fist alone: nothing

r = GestureReader()                                                  # snap: thumb on middle tip, then middle folds
pinch = hand(250, 300, up=("index",))                               # middle bent down onto the thumb tip
pinch[0][12] = pinch[0][4] = (250 - 0.2 * 50, 300 - 1.2 * 50)
pinch = (pinch[0], [(px / 1000, py / 1000, 0.0) for px, py in pinch[0]])
assert read([pinch], now=1.0, r=r) is None
assert read([hand(250, 300, up=("index",))], now=1.2, r=r) == "dust"
r = GestureReader()                                                  # ...too slow is not a snap
read([pinch], now=1.0, r=r)
assert read([hand(250, 300, up=("index",))], now=1.8, r=r) is None

r = GestureReader()                                                  # smoke bomb: fist, then open hand lower down
assert read([hand(250, 250, up=())], now=2.0, r=r) is None
assert read([hand(250, 330, up=("index", "middle", "ring", "pinky"))], now=2.3, r=r) == "smoke"
r = GestureReader()                                                  # ...opening in place is not a throw
read([hand(250, 250, up=())], now=2.0, r=r)
assert read([hand(250, 255, up=("index", "middle", "ring", "pinky"))], now=2.3, r=r) is None

# --- GestureArm with gesture ids: a different gesture restarts the hold; instant ones fire at once ---
arm = GestureArm()
assert not any(arm.update("crows", i / 30) for i in range(10))      # 0.33 s of crows
assert not any(arm.update("peaceout", 0.34 + i / 30) for i in range(10))  # switch: hold restarts
assert arm.update("peaceout", 0.9) == "peaceout"
arm = GestureArm()                                                   # Goku flickering with Itachi 1 frame in 4 (seen live)
seq = ["transmission", "transmission", "transmission", "crows"] * 5
assert [f for i, g in enumerate(seq) if (f := arm.update(g, i / 30))] == ["transmission"]
arm = GestureArm()
assert arm.update("dust", 0.0, instant=True) == "dust"
assert not arm.update("dust", 0.1, instant=True)                     # locked until released

# --- fill_room: the room as seen so far, the never-seen spot (behind you) filled from around it ---
from g2g import fill_room
plate = np.full((180, 320, 3), 90, np.uint8); plate[:, 160:] = 30
seen = np.ones((180, 320), bool); seen[60:120, 140:180] = False; plate[~seen] = 255   # 255 = garbage where you sat
room = fill_room(plate, seen)
assert room.shape == plate.shape and (room[seen] == plate[seen]).all()
assert room[~seen].max() < 120, room[~seen].max()                                      # filled from the room, not you

live = np.full((72, 128, 3), 50, np.uint8)
bg = np.full((72, 128, 3), 200, np.uint8)

# --- composite: mask 1 = person, mask 0 = background image ---
person = np.zeros((36, 64, 1), np.float32); person[:, :32] = 1
c = composite(live, bg, person)
assert abs(int(c[36, 10, 0]) - 50) <= 1 and c[36, 120].tolist() == [200] * 3

# --- settings: defaults, corrupt file, unknown keys dropped, round trip ---
from g2g import DEFAULTS, load_settings, save_settings
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "settings.json"
    assert load_settings(p) == DEFAULTS                         # missing
    p.write_text("{nope")
    assert load_settings(p) == DEFAULTS                         # corrupt
    p.write_text('{"effect": "crows", "old_key": 1}')
    s = load_settings(p)
    assert s["effect"] == "crows" and "old_key" not in s and s["camera"] == 0
    save_settings({**DEFAULTS, "camera": 2}, p)
    assert load_settings(p)["camera"] == 2
    p.write_text('{"effect": []}')
    assert load_settings(p) == DEFAULTS                         # unhashable value

# --- Engine: a missing camera surfaces as error, stop is idempotent, restart works ---
import time
from g2g import Engine, DEFAULTS
e = Engine({**DEFAULTS, "camera": 99})
e.start()
for _ in range(600):  # 60 s: CI runners are slow
    if not e.running: break
    time.sleep(0.1)
assert e.error and "Camera 99" in e.error and not e.running, e.error
e.stop(); e.stop()               # stop twice: no exception
e.start()                        # restart after failure: same clean error, no hang
for _ in range(600):  # 60 s: CI runners are slow
    if e.error and not e.running: break
    time.sleep(0.1)
assert not e.running

# --- load_bg: garbage video/image raises a clear RuntimeError ---
from g2g import load_bg
with tempfile.TemporaryDirectory() as d:
    for name in ("junk.mov", "junk.png"):
        f = Path(d) / name
        f.write_bytes(b"not a real file")
        try:
            load_bg(f, (64, 36))
            raise AssertionError("expected RuntimeError")
        except RuntimeError as err:
            assert name in str(err)
    f = Path(d) / "café.png"                                     # non-ASCII path (Windows imread can't)
    cv2.imwrite(str(Path(d) / "x.png"), np.zeros((10, 20, 3), np.uint8))
    (Path(d) / "x.png").rename(f)
    assert load_bg(f, (64, 36))().shape == (36, 64, 3)

# --- cameras by name: OBS output hidden, duplicates kept apart, indexes looked up late ---
import g2g
class Dev:
    def __init__(self, i, n): self.cam_idx, self.cam_name = i, n
real_enum = cv2.videoio_registry.enumerateDevices
cv2.videoio_registry.enumerateDevices = lambda api: [Dev(0, "Juri Camera"), Dev(1, "OBS Virtual Camera"),
                                                     Dev(2, "FaceTime HD Camera"), Dev(3, "FaceTime HD Camera"), Dev(4, "")]
assert g2g.list_cameras() == {"Juri Camera": 0, "FaceTime HD Camera": 2, "FaceTime HD Camera (3)": 3, "Camera 4": 4}
assert g2g.camera_index("FaceTime HD Camera") == 2 and g2g.camera_index(7) == 7 and g2g.camera_index("Gone") is None

# --- GUI smoke: start, engine error resets the button (temp settings, never the real config) ---
import gui
gui.grab = lambda i: None   # never touch a real camera here
class Stub:
    def __init__(self, s, record=None): self.running, self.preview, self.status, self.error, self.calls = False, None, "", None, []
    def start(self): self.running = True
    def stop(self): self.running = False
    def __getattr__(self, n): return lambda *a: self.calls.append(n)
with tempfile.TemporaryDirectory() as d:   # one window per process, like the real app
    app = gui.App(engine_factory=Stub, settings_path=Path(d) / "settings.json")
    app.find_cameras()   # an old numeric setting -> the laptop's own camera, by name
    assert app.camera.get() == "FaceTime HD Camera" and app.s["camera"] == "FaceTime HD Camera", app.camera.get()
    assert "OBS Virtual Camera" not in app.camera.cget("values")
    app.camera.set("Juri Camera"); app.on_camera()
    assert load_settings(Path(d) / "settings.json")["camera"] == "Juri Camera"
    app.update()
    app.toggle_run(); assert app.engine.running
    app.engine.gesture, app.engine.state = "dust", "INVISIBLE"; app.poll()   # the seen gesture lights up
    assert app.chips["dust"].cget("bg") == gui.ACCENT and app.chips["beam"].cget("bg") == gui.SURFACE
    assert app.badge.cget("text") == "GONE"
    app.engine.error = "Camera 0 gave no picture."; app.poll()
    assert not app.engine.running and app.start_label() == "START"
    app.destroy()
cv2.videoio_registry.enumerateDevices = real_enum

print("ok")

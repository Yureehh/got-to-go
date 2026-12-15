"""Sorry, They Need Me: two fingers on your forehead -> you vanish from Teams via OBS Virtual Camera.

Usage: python g2g.py                    (the app window)
       python g2g.py --cams              (shows every camera with its name and number)
       python g2g.py N                   (uses camera N, or a name like "FaceTime HD Camera"; B captures the empty room)
       python g2g.py N --bg image.png    (replaces the background with an image, like Teams does)
       python g2g.py N --bg              (uses the config folder's backgrounds/ pool; N key = next)
       python g2g.py N --effect crows    (exit effect, or random; default from settings)
Keys (debug window focused): B = capture background, Space = manual teleport, N = next background, Q = quit.
Sound: config folder sounds/<effect>.mp3|m4a|wav if present, else generated on first use.
"""
import argparse
import collections
import contextlib
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import cv2
import numpy as np

from effects import EFFECTS, RANDOM

# --- calibration knobs (all distances relative to face width) ---
HOLD_S = 0.5          # gesture must be held this long
RELEASE_S = 0.3       # hand must leave the gesture this long to re-arm
COOLDOWN_S = 0.5      # extra wait after re-arm
TIPS_TOGETHER = 0.25  # Goku/Itachi/badge: index and middle tips at most this far apart, in hand sizes (wrist -> middle knuckle 2)
EXTENDED = 1.1        # tip farther from wrist than PIP by this factor
ZONE_SIDE = 0.3       # forehead zone extends this much beyond face box (temples)
ZONE_ABOVE = 0.7      # ...and this much above the face box top (BlazeFace's box starts near the eyebrows)
HOLD_SHARE = 0.7      # ...in this share of the frames (tracking blinks, border flicker)
CHIN = 1.3            # face zone (Itachi seal) ends this far below the face box top; the chest starts there
MOUTH_SIDE = 0.3      # Itachi seal: fingers within this of the face's middle (not resting on a cheek)
CHEST_SIDE = 1.0      # badge tap: fingers within this of the face's middle, sideways
# hand-relative knobs, in palm lengths (wrist -> middle knuckle)
V_SPREAD = 0.35       # V sign: tips at least this far apart, in hand sizes; between the two is no gesture, so they never mix
SNAP_PINCH = 0.25     # snap set-up: thumb tip this close to the middle tip
SNAP_OPEN = 0.5       # snap done: middle folded and its tip this far from the thumb tip
SNAP_S = 0.4          # ...within this long of the set-up
SMOKE_DROP = 1.0      # smoke bomb: fist, then an open hand this much lower...
SMOKE_S = 0.6         # ...within this long
MIN_CONF = 0.3        # MediaPipe confidence: lower = keeps tracking a hand that covers the face
DETECT_W = 640        # MediaPipe runs on frames this wide
BG_FRAMES = 30        # frames for the background median
BG_COUNTDOWN_S = 5
ROOM_MARGIN = np.ones((25, 25), np.uint8)  # pixels this close to you aren't trusted as room (segmentation halo)



def resource(rel):
    base = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).parent
    return base / rel


def config_dir():
    if sys.platform == "darwin":
        d = Path.home() / "Library/Application Support/g2g"
    elif sys.platform == "win32":
        d = Path(os.environ.get("APPDATA", Path.home())) / "g2g"
    else:
        d = Path.home() / ".config/g2g"
    for sub in ("backgrounds", "sounds"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


DEFAULTS = {"effect": "transmission", "camera": 0, "mode": "room", "bg": "", "sound": True}


def load_settings(path=None):
    try:
        saved = json.loads((path or config_dir() / "settings.json").read_text())
        s = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
        if s["effect"] not in EFFECTS and s["effect"] != RANDOM:
            s["effect"] = "transmission"
        return s
    except (OSError, ValueError, AttributeError, TypeError):  # missing, bad JSON, not an object, unhashable value
        return dict(DEFAULTS)


def save_settings(s, path=None):
    path = path or config_dir() / "settings.json"
    tmp = path.with_suffix(".tmp")  # write then rename, so a crash mid-write can't wipe the settings
    tmp.write_text(json.dumps(s, indent=2))
    os.replace(tmp, path)


MODELS = resource("models")
WRIST, INDEX_PIP, INDEX_TIP, MIDDLE_PIP, MIDDLE_TIP = 0, 6, 8, 10, 12
RING_PIP, RING_TIP, PINKY_PIP, PINKY_TIP = 14, 16, 18, 20
THUMB_TIP, MIDDLE_MCP = 4, 9
FINGERS = ((INDEX_TIP, INDEX_PIP), (MIDDLE_TIP, MIDDLE_PIP), (RING_TIP, RING_PIP), (PINKY_TIP, PINKY_PIP))
GESTURES = {  # effect id -> how to trigger it (shown in the app)
    "transmission": "two fingers on your forehead",
    "crows": "two fingers together, pointing up, in front of your mouth",
    "dust": "snap your fingers",
    "smoke": "make a fist, then throw it down and open your hand",
    "ragequit": "both hands up, open",
    "beam": "two fingers on your chest (the Star Trek badge)",
    "peaceout": "V sign",
}
INSTANT = {"dust", "smoke"}  # movements: fire when done, no hold


def gesture_fail(pts, face, world=None):
    """Why this hand is NOT the Goku gesture, or None if it is.
    pts: 21 (x, y) landmarks in pixels. face: (x, y, w, eye_y) in pixels.
    world: 21 (x, y, z) landmarks in meters; finger shape uses them so fingers
    pointing toward the camera aren't foreshortened into "folded"."""
    fx, fy, fw, eye_y = face
    shape = world or pts
    d = lambda a, b: math.dist(shape[a], shape[b])
    extended = lambda tip, pip: d(WRIST, tip) > d(WRIST, pip) * EXTENDED
    folded = lambda tip, pip: d(WRIST, tip) < d(WRIST, pip)
    if not extended(INDEX_TIP, INDEX_PIP):
        return "index not straight"
    if not extended(MIDDLE_TIP, MIDDLE_PIP):
        return "middle not straight"
    if not folded(RING_TIP, RING_PIP):
        return "ring not folded"
    if not folded(PINKY_TIP, PINKY_PIP):
        return "pinky not folded"
    if d(INDEX_TIP, MIDDLE_TIP) > TIPS_TOGETHER * d(WRIST, MIDDLE_PIP):  # hand-relative: was face-relative, too loose
        return "fingers apart"
    tx = (pts[INDEX_TIP][0] + pts[MIDDLE_TIP][0]) / 2
    ty = (pts[INDEX_TIP][1] + pts[MIDDLE_TIP][1]) / 2
    if not (fx - ZONE_SIDE * fw <= tx <= fx + fw + ZONE_SIDE * fw and fy - ZONE_ABOVE * fw <= ty <= eye_y):
        return "not on forehead"
    return None


def is_goku(pts, face, world=None):
    return gesture_fail(pts, face, world) is None


class GestureReader:
    """Which effect's gesture the hands show this frame, or None. Remembers the last
    snap set-up and fist for the two gestures that are movements."""

    def __init__(self):
        self.pinch_at = self.fist_at = -1e9
        self.fist_y = 0.0

    def read(self, hands, worlds, face, now):
        shapes = []
        for pts, world in zip(hands, worlds):
            sh = world or pts
            d = lambda a, b, sh=sh: math.dist(sh[a], sh[b])
            up = [d(WRIST, t) > d(WRIST, p) * EXTENDED for t, p in FINGERS]
            down = [d(WRIST, t) < d(WRIST, p) for t, p in FINGERS]
            shapes.append((pts, world, up, down, d, d(WRIST, MIDDLE_MCP)))

        # movements first: they happen in one frame and would be missed otherwise
        for pts, _, up, down, d, palm in shapes:
            if now - self.pinch_at <= SNAP_S and down[1] and d(THUMB_TIP, MIDDLE_TIP) > SNAP_OPEN * palm:
                self.pinch_at = -1e9
                return "dust"
            if d(THUMB_TIP, MIDDLE_TIP) < SNAP_PINCH * palm:
                self.pinch_at = now
            palm_px = math.dist(pts[WRIST], pts[MIDDLE_MCP])
            if all(up) and now - self.fist_at <= SMOKE_S and pts[WRIST][1] - self.fist_y > SMOKE_DROP * palm_px:
                self.fist_at = -1e9
                return "smoke"
            if all(down):
                self.fist_at, self.fist_y = now, pts[WRIST][1]

        # both open hands up, fingertips above the bottom of the face (was: above the eyes; a laptop
        # camera cuts off hands raised over your head)
        if face and len(shapes) == 2 and all(all(up) and pts[MIDDLE_TIP][1] <= face[1] + face[2] for pts, _, up, *_ in shapes):
            return "ragequit"
        for pts, world, up, down, d, palm in shapes:
            two = up[0] and up[1] and down[2] and down[3]
            pointing_up = pts[INDEX_TIP][1] < pts[INDEX_PIP][1] and pts[MIDDLE_TIP][1] < pts[MIDDLE_PIP][1]
            # a place (forehead, mouth, chest) beats the V: fingers a bit apart on the forehead
            # are still Goku, and flipping between the two would restart the hold forever
            why = gesture_fail(pts, face, world) if face else None
            if face and why is None:
                return "transmission"
            if why == "not on forehead":
                fx, fy, fw, _ = face
                tx = (pts[INDEX_TIP][0] + pts[MIDDLE_TIP][0]) / 2
                ty = (pts[INDEX_TIP][1] + pts[MIDDLE_TIP][1]) / 2
                mid = fx + fw / 2
                if pointing_up and ty <= fy + CHIN * fw and abs(tx - mid) <= MOUTH_SIDE * fw:
                    return "crows"
                if ty > fy + CHIN * fw and abs(tx - mid) <= CHEST_SIDE * fw:
                    return "beam"
            if two and pointing_up and d(INDEX_TIP, MIDDLE_TIP) > V_SPREAD * d(WRIST, MIDDLE_PIP):
                return "peaceout"
        return None


class GestureArm:
    """Fires once per gesture: hold -> fire -> lock until released for RELEASE_S -> cooldown.
    `active` is the gesture seen (an effect id, or True), falsy for none; update returns what fired.
    Held = the same gesture in HOLD_SHARE of the frames over the last HOLD_S: a vote, so tracking
    blinks and a hand on the border between two zones (forehead / mouth) don't restart the count."""

    def __init__(self):
        self.hist = collections.deque()  # (time, gesture) over the last HOLD_S
        self.released_since = None
        self.locked = False
        self.ready_at = 0.0

    def reset(self):
        self.hist.clear()

    def _vote(self, now):
        seen = [a for _, a in self.hist if a]
        if not seen:
            return None, 0.0
        best = max(set(seen), key=seen.count)
        span = min(1.0, (now - self.hist[0][0]) / (HOLD_S * 0.9))  # how full the window is
        return best, span * seen.count(best) / len(self.hist)

    def update(self, active, now, instant=False):
        if self.locked:
            if active:
                self.released_since = None
            elif self.released_since is None:
                self.released_since = now
            elif now - self.released_since >= RELEASE_S:
                self.locked, self.ready_at = False, now + COOLDOWN_S
            return False
        if now < self.ready_at:
            self.hist.clear()
            return False
        if active and instant:  # a movement (snap, throw): it already happened, no hold
            self.locked, self.released_since = True, None
            self.hist.clear()
            return active
        self.hist.append((now, active))
        while now - self.hist[0][0] > HOLD_S:
            self.hist.popleft()
        best, score = self._vote(now)
        if best and score >= HOLD_SHARE:
            self.locked, self.released_since = True, None
            self.hist.clear()
            return best
        return False

    def progress(self, now):
        return min(1.0, self._vote(now)[1] / HOLD_SHARE)


def composite(frame, bg, person):
    """person: 0..1 float mask at any size. Returns the person over bg, soft edges."""
    m = cv2.resize(np.squeeze(person), frame.shape[1::-1])
    m = cv2.GaussianBlur(m, (15, 15), 0)
    return cv2.blendLinear(frame, bg, m, 1 - m)  # ~7x faster than numpy float math at 720p


def sound_path(effect_id):
    """Your own mp3/m4a/wav in config_dir()/sounds wins; else the effect's generated wav."""
    d = config_dir() / "sounds"
    for ext in ("mp3", "m4a", "wav"):
        if (d / f"{effect_id}.{ext}").exists():
            return d / f"{effect_id}.{ext}"
    EFFECTS[effect_id].sound(d / f"{effect_id}.wav")
    return d / f"{effect_id}.wav"


def play_sound(path):
    """Plays on your speakers; the call hears it only if your mic picks it up."""
    if sys.platform == "darwin":
        subprocess.Popen(["afplay", str(path)])
    elif sys.platform == "win32":
        import ctypes  # MCI ships with Windows and plays both wav and mp3, no installs
        mci = ctypes.windll.winmm.mciSendStringW
        mci("close teleport", None, 0, None)
        mci(f'open "{path}" type mpegvideo alias teleport', None, 0, None)
        mci("play teleport", None, 0, None)
    elif shutil.which("paplay"):
        subprocess.Popen(["paplay", str(path)])


def fill_room(plate, seen):
    """The room as far as the camera has seen it; the spot never seen (behind you) is
    inpainted from around it. Rough there, but needs no "leave the frame" step."""
    room = plate.copy()
    if seen.all():
        return room
    h, w = plate.shape[:2]
    sw, sh = 320, 320 * h // w  # inpainting is slow at full size, and the fill is blurry anyway
    hole = cv2.resize((~seen).astype(np.uint8) * 255, (sw, sh), interpolation=cv2.INTER_NEAREST)
    filled = cv2.resize(cv2.inpaint(cv2.resize(plate, (sw, sh)), hole, 5, cv2.INPAINT_TELEA), (w, h))
    room[~seen] = filled[~seen]
    return room


def can_toggle(bg):
    return None if bg is not None else "No empty room yet: click Capture room (B), then step out of the frame."


class Teleport:
    """VISIBLE -> VANISHING -> INVISIBLE -> APPEARING -> VISIBLE, driven by toggle() and frame()."""

    def __init__(self, rng=None):
        self.rng = rng or np.random.default_rng()
        self.state, self.used, self.t0 = "VISIBLE", None, 0.0

    def toggle(self, effect_id, now):
        if self.state not in ("VISIBLE", "INVISIBLE"):
            return None
        if self.state == "VISIBLE":
            self.used = effect_id if effect_id != RANDOM else str(self.rng.choice(list(EFFECTS)))
            self.state = "VANISHING"
        else:
            self.state = "APPEARING"
        self.t0 = now
        return self.used

    def frame(self, live, bg, mask, now):
        if self.state == "VISIBLE":
            return live
        if self.state == "INVISIBLE":
            return bg
        fx = EFFECTS[self.used]
        t = min(1.0, (now - self.t0) / fx.duration)
        vanishing = self.state == "VANISHING"
        out = fx.fn(live, bg, mask, t if vanishing else 1 - t)
        if t >= 1:
            self.state = "INVISIBLE" if vanishing else "VISIBLE"
        return out


CAM_HELP = ("Check that g2g (or, from source, your terminal) has camera access (macOS: Privacy & Security -> Camera; "
                   "Windows: Settings -> Privacy -> Camera) and that nothing else is using the camera.")
BG_EXT = {".png", ".jpg", ".jpeg", ".mp4", ".mov"}


def load_bg(path, size):
    """Returns a function giving the next background frame; videos loop."""
    if path.suffix.lower() in (".mp4", ".mov"):
        cap = cv2.VideoCapture(str(path))
        ok, last = cap.read() if cap.isOpened() else (False, None)
        if not ok:
            raise RuntimeError(f"Can't read background video (unsupported codec?): {path}")

        def next_frame():
            nonlocal last
            ok, f = cap.read()
            if not ok:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, f = cap.read()
            if ok:
                last = f  # else keep the last good frame
            return cv2.resize(last, size)  # one video frame per camera frame, so speed follows our fps
        return next_frame
    try:  # imdecode, not imread: imread can't open non-ASCII paths on Windows
        pic = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    except (OSError, ValueError):
        pic = None
    if pic is None:
        raise RuntimeError(f"Can't read background image: {path}")
    pic = cv2.resize(pic, size)  # non-16:9 images get stretched
    return lambda: pic


@contextlib.contextmanager
def quiet_stderr():
    """MediaPipe's C++ logs ignore env vars; mute fd 2 while models load."""
    try:
        saved = os.dup(2)
    except OSError:  # windowed Windows build: no stderr to mute
        yield
        return
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 2)
    os.close(null)
    try:
        yield
    finally:
        os.dup2(saved, 2)
        os.close(saved)


def window_closed(name):
    try:
        return cv2.getWindowProperty(name, cv2.WND_PROP_VISIBLE) < 1
    except cv2.error:  # Cocoa destroys the window on the red button
        return True


# The default Windows backend (MSMF) can take 10+ s to open; DirectShow is instant.
CAM_API = {"win32": cv2.CAP_DSHOW, "darwin": cv2.CAP_AVFOUNDATION}.get(sys.platform, cv2.CAP_ANY)


def open_camera(index):
    cap = cv2.VideoCapture(index, CAM_API)
    if sys.platform == "win32":  # most USB webcams only do 720p at 30 fps compressed
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    return cap


def list_cameras():
    """{name: index}, without the OBS Virtual Camera (that's g2g's own output). Indexes shift
    when a camera comes or goes (an iPhone via Continuity, a USB webcam), so the app keeps the
    name and looks the index up right before opening. Needs no camera permission."""
    found = {}
    for d in cv2.videoio_registry.enumerateDevices(CAM_API):
        name = d.cam_name or f"Camera {d.cam_idx}"
        if "OBS Virtual Camera" not in name:
            found[name if name not in found else f"{name} ({d.cam_idx})"] = d.cam_idx
    return found


def camera_index(cam):
    """cam is an index (CLI, old settings) or a name from list_cameras(); None if not connected."""
    return cam if isinstance(cam, int) else list_cameras().get(cam)


def grab(index):
    """One frame from camera index, or None."""
    cap = open_camera(index)
    ok, f = cap.read()
    cap.release()
    return f if ok else None


def show_cams():
    shots = []
    for name, i in list_cameras().items():
        if (f := grab(i)) is not None:
            f = cv2.resize(f, (426, 240))
            cv2.putText(f, f"{i}: {name}", (10, 35), 0, 0.8, (0, 255, 0), 2)
            shots.append(f)
    if not shots:
        raise SystemExit("No cameras readable. " + CAM_HELP)
    name = "pick a camera, then: python g2g.py N   (any key closes)"
    cv2.imshow(name, np.hstack(shots))
    while cv2.waitKey(100) == -1 and not window_closed(name):
        pass


class Engine:
    """Camera -> detection -> teleport -> virtual cam, on a daemon worker thread.
    The UI reads preview/status/error/running and calls the command methods from its own thread."""

    def __init__(self, settings, record=None):
        self.settings, self.record = dict(settings), record
        self.running, self.preview, self.status, self.error = False, None, "", None
        self.gesture, self.state = None, "VISIBLE"  # for the UI: what the hands show, and whether you're on camera
        self.text_overlay = True  # the GUI says it in its own widgets, the CLI window draws it on the frame
        self._q, self._stop, self._thread = queue.Queue(), threading.Event(), None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self.running, self.error, self._stop = True, None, threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(3)

    def trigger(self): self._q.put(("trigger", None))
    def capture_room(self): self._q.put(("capture_room", None))
    def next_bg(self): self._q.put(("next_bg", None))
    def set_effect(self, effect_id): self._q.put(("effect", effect_id))
    def set_sound(self, on): self._q.put(("sound", bool(on)))

    def _run(self, stop):
        try:
            with contextlib.ExitStack() as cleanup:
                self._loop(stop, cleanup)
        except Exception as e:  # camera, model or background failure
            self.error = str(e) or type(e).__name__
        finally:
            self.running = False

    def _loop(self, stop, cleanup):
        s, camera = self.settings, self.settings["camera"]
        label = camera if isinstance(camera, str) else f"Camera {camera}"

        def open_cap():  # looks the index up again each time: it shifts when cameras come and go
            index = camera_index(camera)
            if index is None:
                raise RuntimeError(f"{label} isn't connected. Pick another camera.")
            c = open_camera(index)
            c.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            c.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            c.set(cv2.CAP_PROP_FPS, 30)
            return c
        cap = open_cap()
        cleanup.callback(lambda: cap.release())  # late-bound: releases whichever cap is current
        ok, frame = cap.read()
        if not ok:
            raise RuntimeError(f"{label} gave no picture. " + CAM_HELP)
        H, W = frame.shape[:2]
        # mediapipe's unused drawing helpers import matplotlib, which rebuilds its font cache
        # (~20 s) on every launch of the frozen app: hand it an empty module instead
        for m in ("matplotlib", "matplotlib.pyplot"):
            sys.modules.setdefault(m, types.ModuleType(m))
        import mediapipe as mp  # after the camera check: a cold first import takes seconds
        import pyvirtualcam
        from mediapipe.tasks.python import BaseOptions, vision

        pool, pick, next_bg = [], 0, None
        if s["mode"] == "bg":
            p = Path(s["bg"] or config_dir() / "backgrounds")
            pool = sorted(f for f in p.iterdir() if f.suffix.lower() in BG_EXT) if p.is_dir() else [p]
            if not pool or not pool[0].exists():
                raise RuntimeError(f"No images or videos in {p}")
            next_bg = load_bg(pool[0], (W, H))
            print(f"Background: {pool[0].name}" + (f"  (N = next, {len(pool)} in pool)" if len(pool) > 1 else ""))

        video = vision.RunningMode.VIDEO
        print("Loading models...")
        with quiet_stderr():
            segmenter = cleanup.enter_context(vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
                base_options=BaseOptions(model_asset_buffer=(MODELS / "selfie_segmenter.tflite").read_bytes()),
                running_mode=video, output_confidence_masks=True)))
            hands = cleanup.enter_context(vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=(MODELS / "hand_landmarker.task").read_bytes()),
                running_mode=video, num_hands=2, min_hand_detection_confidence=MIN_CONF,
                min_hand_presence_confidence=MIN_CONF, min_tracking_confidence=MIN_CONF)))
            faces = cleanup.enter_context(vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(
                base_options=BaseOptions(model_asset_buffer=(MODELS / "blaze_face_short_range.tflite").read_bytes()),
                running_mode=video, min_detection_confidence=MIN_CONF)))
        for effect_id in EFFECTS:  # generate missing sounds now, so the first teleport doesn't stutter
            sound_path(effect_id)

        cam_err = ""
        try:
            cam = pyvirtualcam.Camera(W, H, 30, fmt=pyvirtualcam.PixelFormat.BGR)
            cleanup.callback(cam.close)
            print(f"Sending {W}x{H} to {cam.device}")
        except RuntimeError as e:
            cam = None
            print(f"No virtual camera ({e}). Preview only.")
            cam_err = "No virtual camera: install OBS and start its Virtual Camera once"

        rec = None
        if self.record:  # written at a nominal 20 fps; the real rate is printed on exit
            mp4 = cv2.VideoWriter_fourcc(*"mp4v")
            rec = [cv2.VideoWriter(f"{self.record}-clean.mp4", mp4, 20, (W, H)),
                   cv2.VideoWriter(f"{self.record}-debug.mp4", mp4, 20, (DETECT_W, DETECT_W * H // W))]
            rec_n, rec_t = 0, time.monotonic()

            def saved():
                for r in rec:
                    r.release()
                secs = time.monotonic() - rec_t
                print(f"Saved {rec_n} frames over {secs:.1f} s ({rec_n / max(secs, 1e-6):.1f} fps real)")
            cleanup.callback(saved)
            print(f"Recording to {self.record}-clean.mp4 / {self.record}-debug.mp4: quit to save")

        arm, reader, seen = GestureArm(), GestureReader(), None
        blocked, blocked_until = "", 0.0
        bg = None  # the room from Capture room (B): exact
        plate = seen_px = auto_room = None  # ...or built on the fly from what you don't cover
        bg_at, samples, bg_err = None, [], ""
        tp = Teleport()
        face = None
        start = time.monotonic()
        last_ts = -1
        fps, last = 0.0, start
        dh = DETECT_W * H // W

        while not stop.is_set():
            ok, frame = cap.read()
            if not ok:  # reopen once: macOS cameras can drop after a pause, USB ones hiccup
                cap.release()
                cap = open_cap()
                ok, frame = cap.read()
            if not ok:
                raise RuntimeError(f"{label} stopped giving pictures. " + CAM_HELP)
            now = time.monotonic()
            fps, last = 0.9 * fps + 0.1 / max(now - last, 1e-6), now

            # background capture (you should be out of frame by now)
            if bg_at is not None and now >= bg_at:
                samples.append(frame)
                if len(samples) >= BG_FRAMES:
                    bg = np.median(np.stack(samples), axis=0).astype(np.uint8)
                    bg_at, samples = None, []

            # detection and segmentation on a downscaled frame
            small = cv2.resize(frame, (DETECT_W, dh))
            ts = max(int((now - start) * 1000), last_ts + 1)
            last_ts = ts
            img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
            det = faces.detect_for_video(img, ts).detections
            if det:
                best = max(det, key=lambda d: d.bounding_box.width)
                b, kp = best.bounding_box, best.keypoints
                eye_y = (kp[0].y + kp[1].y) / 2 * dh
                face = (b.origin_x, b.origin_y, b.width, eye_y)  # kept when the hand hides the face
            # mid-effect a toggle is ignored anyway: skip the hand model (~14 ms) to make room for the effect
            busy = tp.state in ("VANISHING", "APPEARING")
            hand_pts, hand_3d = [], []
            if not busy:
                hr = hands.detect_for_video(img, ts)
                hand_pts = [[(l.x * DETECT_W, l.y * dh) for l in hl] for hl in hr.hand_landmarks]
                hand_3d = [[(l.x, l.y, l.z) for l in hl] for hl in hr.hand_world_landmarks]
            gesture = reader.read(hand_pts, hand_3d, face, now) if not busy else None
            active = gesture is not None
            why = (EFFECTS[gesture].name if active else
                   "no hand" if not hand_pts else "no face" if face is None else "no gesture")
            if gesture != seen and not busy:  # log changes only: the terminal (or a log file) shows what it saw
                seen = gesture
                print(f"{now - start:7.1f}s sees {gesture or why}")
            if busy:
                why = "teleporting"
            mask = cv2.resize(np.squeeze(segmenter.segment_for_video(img, ts).confidence_masks[0].numpy_view()),
                              (W, H)).astype(np.float32)
            mask = np.clip((mask - 0.1) / 0.8, 0, 1).astype(np.float32)  # crush the faint halo
            if not next_bg and bg is None and bg_at is None and tp.state == "VISIBLE":
                free = cv2.erode((mask < 0.1).astype(np.uint8), ROOM_MARGIN) > 0  # keep clear of your outline
                if plate is None:
                    plate, seen_px = frame.copy(), free
                else:
                    np.copyto(plate, frame, where=free[..., None])
                    seen_px |= free
            live = frame
            if next_bg:
                bg = next_bg()
                live = composite(frame, bg, mask)

            # commands from the UI, then the gesture
            # frozen mid-effect, so a held gesture stays locked
            fire = not busy and arm.update(gesture, now, instant=gesture in INSTANT)
            toggle = fire  # the gesture's own effect; Space and the button use the dropdown's
            while True:
                try:
                    cmd, arg = self._q.get_nowait()
                except queue.Empty:
                    break
                if cmd == "trigger":
                    toggle = toggle or s["effect"]
                elif cmd == "capture_room" and not next_bg:
                    bg_at, samples = now + BG_COUNTDOWN_S, []
                elif cmd == "next_bg" and len(pool) > 1:
                    nxt = (pick + 1) % len(pool)
                    try:
                        next_bg = load_bg(pool[nxt], (W, H))
                        pick, bg_err = nxt, ""
                        print(f"Background: {pool[pick].name}")
                    except RuntimeError as e:  # keep the current background
                        bg_err = str(e)
                        print(bg_err)
                elif cmd == "effect":
                    s["effect"] = arg
                elif cmd == "sound":
                    s["sound"] = arg
            if toggle:
                arm.reset()  # a half-held gesture shouldn't fire right after the effect
                if bg is None and plate is not None and tp.state == "VISIBLE":
                    auto_room = fill_room(plate, seen_px)  # the room as of now, for this vanish
                room = bg if bg is not None else auto_room
                if (msg := can_toggle(room)):
                    print(msg)
                    blocked, blocked_until = msg, now + 4  # shown in the window too, not just the terminal
                elif (used := tp.toggle(toggle, now)):
                    if s["sound"]:
                        # own thread: Windows MCI open blocks long enough to eat a short effect
                        threading.Thread(target=play_sound, args=(sound_path(used),), daemon=True).start()
                    print(f"{now - start:7.1f}s {tp.state} {used} ({'gesture' if fire else 'key'})")

            # output frame
            out = tp.frame(live, bg if bg is not None else auto_room, mask, now)
            if cam:
                cam.send(out)

            # preview (never sent to the call)
            dbg = cv2.resize(out, (DETECT_W, dh))  # what the call sees, plus overlays
            for p in hand_pts:
                for x, y in p:
                    cv2.circle(dbg, (int(x), int(y)), 3, (0, 255, 0) if active else (0, 200, 255), -1)
            if face:
                fx, fy, fw, ey = face
                cv2.rectangle(dbg, (int(fx - ZONE_SIDE * fw), int(fy - ZONE_ABOVE * fw)),
                              (int(fx + fw + ZONE_SIDE * fw), int(ey)), (255, 0, 255), 1)
            dbg = cv2.flip(dbg, 1)
            if bg_at is not None:
                left = bg_at - now
                msg = f"Leave the frame! {left:.1f}s" if left > 0 else f"Capturing {len(samples)}/{BG_FRAMES}"
            else:
                msg = "B: capture the room for a cleaner vanish" if bg is None else "Space / gesture: teleport"
            if self.text_overlay:
                cv2.putText(dbg, f"{tp.state}  {fps:.0f} fps  {'cam' if cam else 'NO CAM'}", (10, 25), 0, 0.6, (255, 255, 255), 2)
                cv2.putText(dbg, msg, (10, 50), 0, 0.6, (255, 255, 255), 2)
                cv2.putText(dbg, why, (220, dh - 10), 0, 0.6, (0, 255, 0) if active else (0, 200, 255), 2)
            cv2.rectangle(dbg, (10, dh - 20), (10 + int(200 * arm.progress(now)), dh - 10), (0, 255, 0), -1)
            self.preview, self.gesture, self.state = dbg, gesture, tp.state
            if now < blocked_until:
                self.status = blocked
            else:
                self.status = f"{tp.state} · {fps:.0f} fps · {why}" + (f" · {msg}" if bg_at is not None or bg is None else "") + (f" · {bg_err}" if bg_err else "") + (f" · {cam_err}" if cam_err else "")
            if rec:
                rec[0].write(out)
                rec[1].write(dbg)
                rec_n += 1


KEYS = {ord(" "): "trigger", ord("b"): "capture_room", ord("n"): "next_bg"}


def run_headless(settings, record=None):
    """Engine on its worker, cv2 window on this (main) thread."""
    e = Engine(settings, record)
    e.start()
    shown = False
    try:
        while e.running:
            if e.preview is not None:
                cv2.imshow("g2g", e.preview)
                shown = True
            key = cv2.waitKey(15) & 0xFF
            if key == ord("q") or (shown and window_closed("g2g")):
                break
            if key in KEYS:
                getattr(e, KEYS[key])()
    finally:
        e.stop()
        cv2.destroyAllWindows()
    if e.error:
        print(e.error)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        import gui
        gui.main()
        sys.exit()
    ap = argparse.ArgumentParser()
    ap.add_argument("camera", nargs="?", help="number or name, see --cams")
    ap.add_argument("--cams", action="store_true", help="show every camera with its name and number")
    ap.add_argument("--bg", nargs="?", const="",
                    help="background image/video, or a folder (default: the config folder's backgrounds/); N cycles")
    ap.add_argument("--effect", choices=[*EFFECTS, RANDOM])
    ap.add_argument("--record", metavar="NAME", help="also save NAME-clean.mp4 (what the call sees) and NAME-debug.mp4")
    args = ap.parse_args()
    if args.cams:
        show_cams()
        sys.exit()
    s = load_settings()  # CLI values override, but aren't saved
    if args.camera is not None:
        s["camera"] = int(args.camera) if args.camera.isdigit() else args.camera
    if args.effect:
        s["effect"] = args.effect
    s["mode"], s["bg"] = ("bg" if args.bg is not None else "room"), args.bg or ""  # not inherited from the GUI
    try:
        run_headless(s, args.record)
    except KeyboardInterrupt:
        os._exit(0)  # Ctrl+C: skip MediaPipe's slow cleanup; the OS releases the cameras

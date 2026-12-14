# g2g revamp: design

## Intent
"Sorry, They Need Me" becomes **g2g** (got to go). It's still a joke tool for leaving video calls in style, but with a pool of exit animations and a small app instead of a terminal script. Success: someone on Mac or Windows double-clicks g2g, picks an effect from a dropdown, presses Start, and vanishes from Teams with a good-looking animation and sound.

## Goals
- Rename to g2g everywhere: script, window titles, README. The user renames the GitHub repo themselves.
- Seven exit effects, picked from a dropdown. The last pick is remembered and preselected on the next launch.
- A small, good-looking desktop window: Start/Stop, effect, camera, background mode, sound toggle, live preview.
- Double-clickable builds: `g2g.app` (macOS, Apple Silicon) and `g2g.exe` (Windows), produced by CI.
- Each effect gets its own generated sound.

## Non-goals
- A different gesture per effect. One trigger (forehead gesture, or Space) fires whichever effect is selected.
- Routing the sound into the call (BlackHole / VB-Cable).
- Code signing or notarization. The builds will show the Gatekeeper / SmartScreen warning on first launch; the README says how to get past it.
- Linux builds. The script keeps working there as it does today.

## Anti-goals
- Copyrighted art, audio or character likenesses in the repo. Every effect and sound is generated in code; character names appear only as nicknames in the effect list.
- A heavy UI stack. No Electron, Qt or web server.
- Breaking the CLI. `python g2g.py 1 --bg` keeps working, with a new `--effect NAME` option.

## Effects
All effects work on the person mask, so only the person animates and the room or background stays still. Each one is a function `f(live, bg, mask, t) -> frame`. `t` runs from 0 (fully visible) to 1 (gone). Coming back plays the same effect with `t` running from 1 to 0. `t=0` must return `live` and `t=1` must return `bg` exactly; the tests check this.

| id | Name in dropdown | Look | Sound |
|---|---|---|---|
| `transmission` | Instant Transmission (Goku) | Today's wave warp and white streaks, now limited to the person | Today's rising zip and air puff |
| `crows` | Murder of Crows (Itachi) | The silhouette breaks into black crow and feather shapes, drawn with cv2 polygons, that scatter outward and fly off | Wing flaps |
| `dust` | Dust (the Snap) | The person crumbles into particles that drift sideways and fade, sweeping across the body | Sandy whisper |
| `smoke` | Smoke Bomb | A grey puff grows from the body, covers it, and clears to an empty frame | "Poof" |
| `ragequit` | Rage Quit | RGB channel split and scanlines, then a CRT-style collapse to a horizontal line and a dot | Static and a click |
| `beam` | Beam Me Up | Sparkle columns wipe the person away from top to bottom | Rising shimmer |
| `peaceout` | Peace Out | The person cutout spins and shrinks off toward a top corner, ending in a twinkle star | A whoosh, then a "ping" |
| `random` | Random | Picks one of the above each time | — |

**Sound override** (my call): your own `<effect-id>.mp3`, `.m4a` or `.wav` in the config folder's `sounds/` wins over the generated sound. Generated wavs are written there too, because the bundle is read-only. **Random** comes back with the same effect it left with, played in reverse. In room mode the frame ends exactly on the captured empty room at `t=1`.

Effect length goes from 0.25 s to about 0.6–0.8 s, because crows, dust and smoke need longer to read. Each effect sets its own length.

### Required change: always segment
Today the segmenter only runs in `--bg` mode. Person-only effects need the mask in room mode too, so the segmenter runs on every frame. The empty-room capture (B) is still required in room mode.

## App (GUI)
- **Tkinter** (built into Python), dark theme with ttk styling. Layout:

```
┌─ g2g ─────────────────────────────┐
│ [ live preview, ~480 px wide     ] │
│  status: VISIBLE · 28 fps · why    │
│ Effect  [ Murder of Crows    ▾ ]   │
│ Camera  [ Camera 1           ▾ ]   │
│ Mode    (•) Real room ( ) Virtual bg│
│ Background [ beach.jpg ] [Choose…] │
│ [♪ Sound]  [Capture room (B)]      │
│          [  ▶ START  ]             │
└────────────────────────────────────┘
```

- The preview replaces the current cv2 "goku debug" window and keeps its overlays: landmarks, forehead zone, hold bar, and why the gesture isn't firing. The cv2 window goes away.
- The engine (camera, MediaPipe, virtual cam) runs in a worker thread. Tk stays on the main thread, which macOS requires. The worker hands over the latest preview frame; Tk polls it every ~33 ms. Frames are encoded as PNG with `cv2.imencode` and shown with `tk.PhotoImage(data=...)`, so no Pillow.
- **Camera dropdown** (my call): lists the indexes 0–4 that open, as "Camera N". OpenCV can't give device names without per-OS code, and the live preview already shows you which camera it is.
- **Backgrounds** (my call): a "Choose…" button picks an image, a video or a folder. It defaults to `backgrounds/` in the config folder, created on first run, and the choice is remembered. N still cycles through a folder. Nothing is bundled, because the Teams images aren't ours to ship.
- The keys still work while the window has focus: Space, B, N, Q.
- Settings (effect, camera, mode, sound on/off) are saved to a small JSON file in the user's config folder and restored on launch.
- `python g2g.py` with no arguments opens the GUI. Any CLI argument runs headless as today, with the preview in a plain cv2 window.

## Files
- `g2g.py`: the engine (today's `goku.py`, renamed and turned into a start/stop-able loop), the CLI and the GUI.
- `effects.py`: the seven effects, their sounds, and a registry dict of `id -> (name, fn, duration, sound)`.
- `test_gesture.py`: also checks every effect's endpoints and output shape, and that every sound is a valid wav.
- `g2g.spec`, or PyInstaller flags in CI: bundles `models/`, sets `NSCameraUsageDescription` in the mac Info.plist, and adds an app icon.
- `.github/workflows/build.yml`: builds both platforms on tag push and attaches the zips to a GitHub Release.

## Constraints
- The bundle will be about 150–250 MB because of MediaPipe and OpenCV. The window itself is light.
- macOS: the `.app` asks for camera access on first launch; OBS's camera extension still has to be approved once.
- Windows: only one app can hold the webcam.
- It still needs about 25+ fps on a laptop with segmentation always on. If it doesn't, run the segmenter every other frame.

## Approaches considered
- **Tkinter window + PyInstaller (picked).** Nothing extra to install, it looks the same on both platforms, and it has room for the preview.
- **Menu-bar/tray app (pystray).** Lighter feel, but no preview, which you need to check the gesture and capture the room.
- **pywebview with an HTML UI.** Prettiest, but it adds a dependency and a second language for a five-control window.

## Left to the builder
- The exact visuals, particle counts and timing per effect, within the look described above.
- Sound synthesis details.
- The theme colors and icon design.
- Whether the GUI code lives in `g2g.py` or a separate `gui.py`, if `g2g.py` gets too long.

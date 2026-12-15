<div align="center">

# g2g

**Got to go. Leave meetings with style.**

<a href="https://giphy.com/gifs/goku-VIZi1DWTuZUcw"><img src="https://media.giphy.com/media/VIZi1DWTuZUcw/giphy.gif" width="520" alt="Goku in a suit teleporting out of a job interview"></a>

![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![MediaPipe](https://img.shields.io/badge/MediaPipe-hands%20%2B%20face%20%2B%20segmentation-0097A7?logo=google&logoColor=white)
![macOS | Windows](https://img.shields.io/badge/macOS%20%7C%20Windows-OBS%20Virtual%20Camera-555555?logo=obsstudio&logoColor=white)
[![tests](https://github.com/Yureehh/got-to-go/actions/workflows/test.yml/badge.svg)](https://github.com/Yureehh/got-to-go/actions/workflows/test.yml)
![Runs locally](https://img.shields.io/badge/runs-100%25%20locally-2ea44f)

</div>

Put two fingers on your forehead in a video call and vanish. Your coworkers see you leave in style and then an empty room. Do it again and you're back, as if nothing happened.

It won't get you out of the meeting. It will make leaving it a lot more memorable.

## Effects

Every effect has its own gesture, and all of them are always on: the gesture you make picks the exit. Space uses the effect card you clicked (outlined in orange).

| Effect | Gesture | What they see |
|---|---|---|
| Instant Transmission (Goku) | two fingers on your forehead | A wave warp and white streaks, then nothing |
| Murder of Crows (Itachi) | two fingers together, pointing up, in front of your mouth | You break into black crows and feathers that scatter and fly off |
| Dust (the Snap) | snap your fingers | You crumble into particles that drift away |
| Smoke Bomb | make a fist, then throw it down and open your hand | A grey puff covers you and clears to an empty room |
| Rage Quit | both hands up, open | RGB split and scanlines, then an old-TV collapse to a dot |
| Beam Me Up | two fingers on your chest (the Star Trek badge) | Sparkle columns wipe you away, top to bottom |
| Peace Out | V sign | You spin and shrink off into a corner, ending in a twinkle |
| Random | Space only (click its card) | One of the above, picked each time |

Held gestures need half a second; the snap and the smoke-bomb throw fire as soon as the move is done.

Every effect has its own sound. Only you animate; the room stays still.

## Download

Grab the zip for your OS from [Releases](https://github.com/Yureehh/got-to-go/releases), unzip, run. The app isn't signed, so the first launch needs one extra click:

- **macOS:** open it once and let it fail. Then System Settings → Privacy & Security → **Open Anyway** (older macOS: right-click → **Open**). Or skip the clicking: `xattr -dr com.apple.quarantine g2g.app`. Then allow camera access.
- **Windows:** "Windows protected your PC" → **More info** → **Run anyway**.

You still need [OBS Studio](https://obsproject.com) for its virtual camera (see [Setup](#setup)). It doesn't have to be running.

## Run from source

You need Python 3.12.

**macOS**

```bash
brew install python-tk@3.12   # Homebrew's Python has no Tk (Linux: python3-tk)
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python g2g.py
```

**Windows**

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python g2g.py
```

## Setup

**OBS.** macOS: `brew install --cask obs`. Windows: `winget install OBSProject.OBSStudio`.

On macOS, open OBS once and click **Start Virtual Camera**. macOS asks you to approve a camera extension (System Settings → General → Login Items & Extensions → Camera Extensions). Running from source, also give your terminal camera access in Privacy & Security → Camera. On Windows the OBS installer sets up the virtual camera, so there's nothing to approve.

**Both:** turn off any camera effects the OS adds on top (macOS Video Effects, Windows Studio Effects). macOS Reactions in particular read the pose as a peace sign and throw balloons at you.

## Usage

Open g2g, pick your camera (listed by name, e.g. *FaceTime HD Camera*; g2g's own OBS output is left out) and a mode, and press **START**. Then in Teams (or Zoom, or Meet): pick **OBS Virtual Camera** as your camera and set background effects to **None**. Don't pick your real webcam in the call too: on Windows only one app can use it at a time, and it has to be this one.

The preview shows exactly what the call gets, plus your hand landmarks, the forehead zone and a hold bar. On the right, the effect cards: each says its gesture, and the one the camera sees **lights up orange**. A badge on the preview says whether you're on camera or gone. None of the overlay reaches the call.

| Key | Does |
|---|---|
| gesture | vanish / come back, with that gesture's effect |
| Space | same, with the clicked card's effect, for when your hands are busy |
| B | capture the empty room (5 s countdown, get out of the shot) for a cleaner vanish |
| N | next background (virtual background mode) |
| Q | quit |

Your choices are saved and come back next launch.

### Two ways to vanish

| Mode | What's behind you | What people see when you vanish |
|---|---|---|
| Real room | your real room | your room. g2g builds it from whatever you're not covering, so it works right away; the spot right behind you, which it never saw, is filled in roughly. Press **B** and step out for 5 s once to get it exact |
| Virtual bg | a background image or looping video | just the background |

In virtual background mode the app cuts you out itself, which is why the call's own background must be **off**. Two programs doing segmentation on top of each other just gives you a flickering ghost.

### The config folder

Settings, backgrounds and sounds live here:

- macOS: `~/Library/Application Support/g2g`
- Windows: `%APPDATA%\g2g`
- Linux: `~/.config/g2g`

### Backgrounds

Use the **File…** or **Folder…** button, or drop images and `.mp4`/`.mov` files in `backgrounds/` in the config folder (videos loop). They're sorted by name, so prefix them `1-`, `2-`... to pick the order. If you want to steal the ones Teams uses:

- macOS: `~/Library/Containers/com.microsoft.teams2/Data/Library/Application Support/Microsoft/MSTeams/Backgrounds/`
- Windows: `%LOCALAPPDATA%\Packages\MSTeams_8wekyb3d8bbwe\LocalCache\Microsoft\MSTeams\Backgrounds\`

None ship with the app. Those images aren't mine to redistribute.

### Sound

Each effect generates its own sound the first time. They're fine. If you have a better clip, save it as `sounds/<effect>.mp3` (or `.m4a`, `.wav`) in the config folder and it wins. The effect names are `transmission`, `crows`, `dust`, `smoke`, `ragequit`, `beam` and `peaceout`.

The sound plays on **your speakers**. Others hear it only if your mic picks it up. Routing it straight into the call needs a virtual audio device (BlackHole on macOS, VB-Cable on Windows), which I didn't set up.

### CLI

Any argument skips the window and runs with a plain preview window instead.

```bash
python g2g.py --cams                  # shows every camera with its name and number
python g2g.py "FaceTime HD Camera"    # real room mode, camera by name (numbers shift when an iPhone or USB camera comes and goes)
python g2g.py 1                       # or by number
python g2g.py 1 --effect crows        # any effect id, or random
python g2g.py 1 --bg                  # virtual backgrounds from the config folder
python g2g.py 1 --bg ~/Pictures/beach.jpg
```

Coming from `goku.py`: move the old repo-root `teleport.mp3` to `<config folder>/sounds/transmission.mp3`, and the old repo-root `backgrounds/` to `<config folder>/backgrounds/` (or use the File…/Folder… buttons).

Add `--record demo` to also save `demo-clean.mp4` (what the call sees) and `demo-debug.mp4` (with landmarks), for bragging purposes. CLI choices aren't saved. Mode and background always come from the flags (no `--bg` = real room); effect and camera fall back to the window's saved ones.

## How it works

```
webcam ──► g2g ──► OBS Virtual Camera ──► Teams
             │
             ├─ MediaPipe Hand Landmarker  → 21 points per hand (2D + 3D)
             ├─ MediaPipe BlazeFace        → where your forehead is
             ├─ MediaPipe Selfie Segmenter → you vs. the room
             └─ a few lines of geometry    → "is that the Goku pose?"
```

There's no custom ML here. Three pre-trained Google models run locally, and the gesture is plain geometry on top of them.

<img align="right" src="https://media.giphy.com/media/cW55zyF7dJAf6/giphy.gif" width="260" alt="Super Saiyan Goku doing Instant Transmission">

The reference pose is on the right. In geometry:

1. Index and middle finger straight (checked in 3D, so fingers pointing at the camera still count).
2. Ring finger and pinky folded.
3. Index and middle tips close together.
4. Tips somewhere on your forehead or temple.
5. All of the above held for 0.5 s.

Where your hand is counts relative to your face width, and how far apart your fingers are relative to your hand size, so it works whether you're leaning in or slouching back. Fingers together (Goku, Itachi, badge) and spread (V) have a dead zone between them, so the two never flicker into each other.
<br clear="right">

Once it fires, it **locks** until you drop your hand. Holding the pose doesn't strobe you in and out of existence. The half second is a vote: the gesture has to be seen in most frames, so a tracking blink or your hand slipping from forehead to mouth for a frame doesn't restart the countdown.

Then the effect plays, 0.25 to 0.8 s depending on which one. Only you animate: the room stays put. While you're invisible the camera keeps watching, so any gesture brings you back, with the same effect in reverse.

The Goku rules above are the template for the rest: Itachi's seal and the Beam Me Up badge are the same two-finger shape in front of your mouth or on your chest, the V sign is those fingers spread, and Rage Quit is both open hands above your eyes. The snap and the smoke bomb are movements: the thumb and middle fingertip touch and then the middle finger folds within 0.4 s, or a fist turns into an open hand lower down within 0.6 s. Every threshold is a named knob at the top of `g2g.py`.

## Credits

Hand, face and segmentation models: [Google MediaPipe](https://ai.google.dev/edge/mediapipe) (Apache 2.0). Virtual camera: [pyvirtualcam](https://github.com/letmaik/pyvirtualcam) + [OBS](https://obsproject.com). The GIFs are embedded from GIPHY and aren't stored in this repo; Dragon Ball belongs to Toei Animation and Bird Studio. The effects and their sounds are original, drawn and synthesized in code; the character names in the list are just nicknames. The idea: Goku, who never once said goodbye before leaving.

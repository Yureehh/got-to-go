"""The g2g window: preview, settings and a big START button around g2g.Engine."""
import base64
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

import cv2

from effects import EFFECTS, RANDOM, RANDOM_NAME
from g2g import Engine, config_dir, grab, list_cameras, load_settings, save_settings

BG, SURFACE, RAISED, TEXT, MUTED = "#0f0f14", "#1c1c26", "#2a2a38", "#ececf4", "#80809a"
ACCENT, ACCENT_HOVER, GREEN, STOP = "#ff5c39", "#ff7a5c", "#2fbf71", "#2a2a38"
PREVIEW_W, PREVIEW_H = 512, 288
FONT = "TkDefaultFont"
CHIPS = {"transmission": "Two fingers on forehead", "crows": "Two fingers at mouth", "beam": "Two fingers on chest",
         "peaceout": "V sign", "dust": "Snap your fingers", "smoke": "Fist, throw it down",
         "ragequit": "Both hands up", RANDOM: "Space: a surprise"}  # card subtitles
NAMES = {**{k: e.name for k, e in EFFECTS.items()}, RANDOM: RANDOM_NAME}  # id -> card title


class App(tk.Tk):
    def __init__(self, engine_factory=Engine, settings_path=None):
        super().__init__()
        self.factory, self.path = engine_factory, settings_path
        self.s = load_settings(settings_path)
        self.engine, self.on, self.shown, self.cams = None, False, None, []
        self.title("g2g")
        self.resizable(False, False)
        self.configure(bg=BG)
        self._style()
        self._build()
        for k, cmd in {"space": "trigger", "b": "capture_room", "n": "next_bg"}.items():
            self.bind(f"<{k}>", lambda e, c=cmd: self.engine and self.on and getattr(self.engine, c)())
            if k != "space":
                self.bind(f"<{k.upper()}>", lambda e, c=cmd: self.engine and self.on and getattr(self.engine, c)())
        self.bind("<q>", lambda e: self.close())
        self.bind("<Q>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self.find_cameras)  # main thread on purpose: macOS only asks for camera access from there
        self.after(33, self.poll)

    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=TEXT, fieldbackground=RAISED, bordercolor=RAISED,
                     lightcolor=RAISED, darkcolor=RAISED, troughcolor=RAISED, focuscolor=BG, arrowcolor=TEXT)
        st.configure("Card.TFrame", background=SURFACE)
        st.configure("Card.TLabel", background=SURFACE, foreground=MUTED)
        st.configure("Muted.TLabel", foreground=MUTED)
        st.configure("Field.TLabel", background=RAISED, padding=(8, 5))
        st.configure("TCombobox", padding=(8, 5), background=RAISED, selectbackground=RAISED, selectforeground=TEXT)
        st.map("TCombobox", fieldbackground=[("readonly", RAISED), ("disabled", SURFACE)],
               foreground=[("disabled", MUTED)], arrowcolor=[("disabled", MUTED)],
               selectbackground=[("readonly", RAISED)], selectforeground=[("readonly", TEXT)])
        self.option_add("*TCombobox*Listbox.background", RAISED)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "white")
        st.configure("TButton", background=RAISED, foreground=TEXT, padding=(10, 5), relief="flat", borderwidth=0)
        st.map("TButton", background=[("disabled", SURFACE), ("active", "#38384a")], foreground=[("disabled", MUTED)])
        for name, color, hover in (("Start", ACCENT, ACCENT_HOVER), ("Stop", STOP, "#38384a")):
            st.configure(f"{name}.TButton", background=color, foreground="white", padding=(0, 12),
                         font=(FONT, 15, "bold"), borderwidth=0)
            st.map(f"{name}.TButton", background=[("active", hover)])
        # segmented buttons (mode, sound): flat, the chosen one raised and orange
        st.configure("Toolbutton", background=SURFACE, foreground=MUTED, padding=(12, 5), borderwidth=0, relief="flat")
        st.map("Toolbutton", background=[("selected", RAISED), ("active", RAISED)],
               foreground=[("disabled", "#55556a"), ("selected", TEXT)])

    def _build(self):
        f = ttk.Frame(self, padding=(20, 16, 20, 14))
        f.pack()

        head = ttk.Frame(f)
        head.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        tk.Label(head, text="g2g", bg=BG, fg=ACCENT, font=(FONT, 22, "bold")).pack(side="left")
        tk.Label(head, text="got to go", bg=BG, fg=MUTED, font=(FONT, 13)).pack(side="left", padx=(8, 0), pady=(6, 0))
        self.sound = tk.BooleanVar(value=self.s["sound"])
        ttk.Checkbutton(head, text="♪ Sound", variable=self.sound, command=self.on_sound,
                        style="Toolbutton", takefocus=0).pack(side="right")

        self.blank = tk.PhotoImage(width=PREVIEW_W, height=PREVIEW_H)
        # left: what the call sees, and the big button; right: effects and settings
        left, right = ttk.Frame(f), ttk.Frame(f)
        left.grid(row=1, column=0, sticky="n")
        right.grid(row=1, column=1, sticky="n", padx=(20, 0))
        self.preview = tk.Label(left, image=self.blank, text="Press START to see your camera", compound="center",
                                bg=SURFACE, fg=MUTED, bd=0, font=(FONT, 13))
        self.preview.pack()
        self.badge = tk.Label(self.preview, font=(FONT, 11, "bold"), padx=10, pady=3, fg="white")
        self.status = ttk.Label(left, text="", style="Muted.TLabel", wraplength=PREVIEW_W)
        self.status.pack(anchor="w", pady=(8, 0))

        # one card per effect: click = what Space does; the gesture the camera sees lights up (all always on)
        tk.Label(right, text="EFFECTS  ·  all gestures on, click one for Space", bg=BG, fg=MUTED,
                 font=(FONT, 10, "bold")).pack(anchor="w", pady=(0, 6))
        grid = tk.Frame(right, bg=BG)
        grid.pack(fill="x")
        self.chips, self.titles = {}, {}
        for i, (k, sub) in enumerate(CHIPS.items()):
            c = tk.Frame(grid, bg=SURFACE, highlightthickness=2, highlightbackground=SURFACE, padx=10, pady=4,
                         cursor="hand2")
            c.grid(row=i, column=0, sticky="ew", pady=(0, 4))
            t = tk.Label(c, text=NAMES[k], bg=SURFACE, fg=TEXT, font=(FONT, 12, "bold"), anchor="w")
            t.pack(fill="x")
            tk.Label(c, text=sub, bg=SURFACE, fg=MUTED, font=(FONT, 11), anchor="w").pack(fill="x")
            for w in (c, *c.winfo_children()):
                w.bind("<Button-1>", lambda e, k=k: self.pick(k))
            self.chips[k], self.titles[k] = c, t
        grid.columnconfigure(0, weight=1, minsize=340)
        self.paint_cards()

        box = ttk.Frame(left, style="Card.TFrame", padding=(12, 8))
        box.pack(fill="x", pady=(12, 0))
        box.columnconfigure(1, weight=1)

        def row(r, label):
            ttk.Label(box, text=label, style="Card.TLabel").grid(row=r, column=0, sticky="w", padx=(0, 12), pady=4)

        row(0, "Camera")
        self.camera = ttk.Combobox(box, state="disabled", values=[], takefocus=0, postcommand=self.refresh_cameras)
        self.camera.set("Looking for cameras…")
        self.camera.configure(width=22)
        self.camera.bind("<<ComboboxSelected>>", self.on_camera)
        self.camera.grid(row=0, column=1, sticky="ew", pady=4)

        row(1, "Behind you")
        modes = ttk.Frame(box, style="Card.TFrame")
        modes.grid(row=1, column=1, sticky="ew", pady=4)
        self.mode = tk.StringVar(value=self.s["mode"])
        self.radios = [ttk.Radiobutton(modes, text=t, value=v, variable=self.mode, command=self.on_mode,
                                       style="Toolbutton", takefocus=0)
                       for t, v in (("Real room", "room"), ("Virtual background", "bg"))]
        for r in self.radios:
            r.pack(side="left", padx=(0, 4))
        self.capture = ttk.Button(modes, text="Capture room (B)", takefocus=0,
                                  command=lambda: self.engine and self.on and self.engine.capture_room())

        self.bgrow = ttk.Frame(box, style="Card.TFrame")
        self.bgrow.grid(row=2, column=1, sticky="ew", pady=4)
        self.bgrow.columnconfigure(0, weight=1)
        self.bg_label = ttk.Label(self.bgrow, style="Field.TLabel", width=20)
        self.bg_label.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.bg_buttons = [ttk.Button(self.bgrow, text=t, command=c, takefocus=0, width=7)
                           for t, c in (("File…", self.pick_file), ("Folder…", self.pick_folder))]
        for i, b in enumerate(self.bg_buttons):
            b.grid(row=0, column=1 + i, padx=(0 if i == 0 else 6, 0))
        self.show_bg()
        self.sync_capture()

        self.button = ttk.Button(left, style="Start.TButton", command=self.toggle_run, takefocus=0)
        self.button.pack(fill="x", pady=(14, 8))
        tk.Label(left, text="Space  vanish / come back     B  capture room     N  next background     Q  quit",
                 bg=BG, fg="#55556a", font=(FONT, 10)).pack()
        self.set_running(False)

    # --- settings, each saved the moment it changes ---
    def save(self):
        save_settings(self.s, self.path)

    def pick(self, k):
        self.s["effect"] = k
        self.save()
        self.paint_cards()
        if self.engine and self.on:
            self.engine.set_effect(k)

    def paint_cards(self, seen=None):
        """Orange outline: what Space does. Orange fill: the gesture the camera sees right now."""
        for k, c in self.chips.items():
            bg = ACCENT if k == seen else SURFACE
            c.configure(bg=bg, highlightbackground=ACCENT if k == self.s["effect"] else bg)
            for w in c.winfo_children():
                w.configure(bg=bg, fg="white" if k == seen else (TEXT if w is self.titles[k] else MUTED))

    def on_camera(self, _=None):
        self.s["camera"] = self.camera.get()  # by name: indexes shift when an iPhone or USB camera comes and goes
        self.save()
        self.focus_set()

    def on_mode(self):
        self.s["mode"] = self.mode.get()
        self.save()
        self.sync_capture()

    def sync_capture(self):  # room mode: the capture button; bg mode: the background picker
        if self.mode.get() == "bg":
            self.capture.pack_forget()
            self.bgrow.grid()
        else:
            self.bgrow.grid_remove()
            self.capture.pack(side="right")

    def on_sound(self):
        self.s["sound"] = self.sound.get()
        self.save()
        if self.engine and self.on:
            self.engine.set_sound(self.s["sound"])

    def pick_file(self):
        p = filedialog.askopenfilename(parent=self, initialdir=self._bg_dir(), filetypes=[
            ("Images and videos", "*.png *.jpg *.jpeg *.mp4 *.mov"), ("All files", "*")])
        self._set_bg(p)

    def pick_folder(self):
        self._set_bg(filedialog.askdirectory(parent=self, initialdir=self._bg_dir()))

    def _bg_dir(self):
        p = Path(self.s["bg"]) if self.s["bg"] else config_dir() / "backgrounds"
        return str(p if p.is_dir() else p.parent)

    def _set_bg(self, p):
        if p:  # empty = dialog cancelled
            self.s["bg"], self.s["mode"] = p, "bg"
            self.mode.set("bg")
            self.sync_capture()
            self.save()
            self.show_bg()

    def show_bg(self):
        self.bg_label.configure(text=Path(self.s["bg"]).name if self.s["bg"] else "backgrounds/ (config folder)")

    def find_cameras(self):
        if self.on:  # don't fight the running engine for the camera; look again after STOP
            self.after(3000, self.find_cameras)
            return
        cams = list_cameras()
        if not cams:
            self.camera.set("No camera found")
            self.say("No camera found. Plug one in; still looking…", error=True)
            self.after(3000, self.find_cameras)
            return
        self.refresh_cameras(cams)
        self.set_running(self.on)
        self.say("")
        # one frame on this (main) thread: macOS only shows its camera-access prompt from here
        grab(cams[self.camera.get()])

    def refresh_cameras(self, cams=None):
        """Fill the dropdown by name; also runs each time it opens, so a new camera shows up."""
        if self.on:
            return
        cams = cams or list_cameras()
        self.cams = list(cams)
        self.camera.configure(values=self.cams)
        if self.s["camera"] in cams:
            self.camera.set(self.s["camera"])
        elif self.cams:  # saved camera missing (or an old number): the laptop's own if there is one, not saved
            self.camera.set(next((n for n in self.cams if "FaceTime" in n or "Integrated" in n), self.cams[0]))
            self.s["camera"] = self.camera.get()

    # --- run state ---
    def start_label(self):
        return self.button.cget("text").strip("▶■ ")

    def set_running(self, on):
        self.on = on
        if not on:
            self.badge.place_forget()
            self.paint_cards()
        self.button.configure(text="■  STOP" if on else "▶  START", style="Stop.TButton" if on else "Start.TButton")
        state = "disabled" if on else "!disabled"
        for w in (*self.radios, *self.bg_buttons):
            w.state([state])
        self.camera.configure(state="disabled" if on or not self.cams else "readonly")

    def say(self, text, error=False):
        self.status.configure(text=text, foreground=ACCENT if error else MUTED)

    def toggle_run(self):
        if self.on:
            self.engine.stop()
            self.set_running(False)
            self.say("Stopped.")
            return
        if self.engine and self.engine.running:  # the last worker outlived stop()'s 3 s wait
            self.say("Still stopping, try again", error=True)
            return
        self.engine = self.factory(dict(self.s))
        self.engine.text_overlay = False  # the badge, chips and status line say it
        self.engine.start()
        if not self.engine.running:
            self.say("Still stopping, try again", error=True)
            return
        self.set_running(True)
        self.say("Starting…")

    def poll(self):
        e = self.engine
        if e and self.on:
            if e.error or not e.running:
                e.stop()
                self.set_running(False)
                self.say(e.error or "Stopped.", error=bool(e.error))
            else:
                if e.status:  # the badge already says VISIBLE / INVISIBLE
                    self.say(e.status.split(" · ", 1)[-1] if e.status.split(" · ")[0] in ("VISIBLE", "INVISIBLE") else e.status)
                self.show_live(getattr(e, "gesture", None), getattr(e, "state", "VISIBLE"))
                if e.preview is not None and e.preview is not self.shown:
                    self.shown = e.preview
                    h, w = e.preview.shape[:2]
                    small = cv2.resize(e.preview, (PREVIEW_W, PREVIEW_W * h // w), interpolation=cv2.INTER_AREA)
                    self.photo = tk.PhotoImage(data=base64.b64encode(cv2.imencode(".png", small)[1]).decode())
                    self.preview.configure(image=self.photo, text="")
        self.after(33, self.poll)

    def show_live(self, gesture, state):
        if gesture != getattr(self, "seen", None):
            self.seen = gesture
            self.paint_cards(gesture)
        text, color = {"VISIBLE": ("● ON CAMERA", GREEN), "INVISIBLE": ("GONE", ACCENT)}.get(state, ("…", RAISED))
        self.badge.configure(text=text, bg=color)
        self.badge.place(x=10, y=10)

    def close(self):
        if self.engine:
            self.engine.stop()
        self.destroy()


def main():
    app = App()
    app.mainloop()
    if app.engine and app.engine._thread and app.engine._thread.is_alive():
        os._exit(0)  # worker still in MediaPipe after stop()'s 3 s wait: a normal exit can hang


if __name__ == "__main__":
    main()

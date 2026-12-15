"""The g2g window: preview, settings and a big START button around g2g.Engine."""
import base64
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2

from effects import EFFECTS, RANDOM, RANDOM_NAME
from g2g import GESTURES, Engine, config_dir, grab, list_cameras, load_settings, save_settings

BG, SURFACE, TEXT, MUTED, ACCENT, STOP = "#16161d", "#22222c", "#e8e8f0", "#8a8a9a", "#ff5c39", "#3a3a48"
PREVIEW_W, PREVIEW_H = 480, 270
NAMES = {**{k: e.name for k, e in EFFECTS.items()}, RANDOM: RANDOM_NAME}  # id -> dropdown text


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
        st.configure(".", background=BG, foreground=TEXT, fieldbackground=SURFACE, bordercolor=SURFACE,
                     lightcolor=SURFACE, darkcolor=SURFACE, troughcolor=SURFACE, focuscolor=BG, arrowcolor=TEXT)
        st.configure("Muted.TLabel", foreground=MUTED)
        st.configure("Field.TLabel", background=SURFACE, padding=(8, 4))
        st.configure("TCombobox", padding=(8, 4), background=SURFACE, selectbackground=SURFACE, selectforeground=TEXT)
        st.map("TCombobox", fieldbackground=[("readonly", SURFACE), ("disabled", BG)],
               foreground=[("disabled", MUTED)], arrowcolor=[("disabled", MUTED)],
               selectbackground=[("readonly", SURFACE)], selectforeground=[("readonly", TEXT)])
        self.option_add("*TCombobox*Listbox.background", SURFACE)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "white")
        st.configure("TButton", background=SURFACE, foreground=TEXT, padding=(10, 4), relief="flat")
        st.map("TButton", background=[("disabled", SURFACE), ("active", STOP)], foreground=[("disabled", MUTED)])
        for name, color, hover in (("Start", ACCENT, "#ff7a5c"), ("Stop", STOP, "#4a4a5a")):
            st.configure(f"{name}.TButton", background=color, foreground="white", padding=(0, 10),
                         font=("TkDefaultFont", 14, "bold"))
            st.map(f"{name}.TButton", background=[("active", hover)])
        st.configure("Toolbutton", background=BG, foreground=MUTED, padding=(10, 4), bordercolor=SURFACE,
                     lightcolor=BG, darkcolor=BG, relief="solid", borderwidth=1)
        st.map("Toolbutton", background=[("selected", SURFACE), ("active", SURFACE)],
               foreground=[("selected", ACCENT)], relief=[("selected", "solid")])
        for w in ("TRadiobutton",):
            st.configure(w, background=BG, foreground=TEXT, indicatorbackground=SURFACE, indicatorforeground=ACCENT,
                         indicatorrelief="flat", upperbordercolor=SURFACE, lowerbordercolor=SURFACE)
            st.map(w, background=[("active", BG)], foreground=[("disabled", MUTED)],
                   indicatorbackground=[("selected", SURFACE), ("disabled", BG)])

    def _build(self):
        f = ttk.Frame(self, padding=16)
        f.pack()
        f.columnconfigure(1, weight=1)
        self.blank = tk.PhotoImage(width=PREVIEW_W, height=PREVIEW_H)
        self.preview = tk.Label(f, image=self.blank, text="Press START to see your camera", compound="center",
                                bg=SURFACE, fg=MUTED, bd=0)
        self.preview.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.status = ttk.Label(f, text="", style="Muted.TLabel", wraplength=PREVIEW_W)
        self.status.grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 12))

        def row(r, label):
            ttk.Label(f, text=label, style="Muted.TLabel").grid(row=r, column=0, sticky="w", padx=(0, 12), pady=4)

        row(2, "Effect")
        self.effect = ttk.Combobox(f, state="readonly", values=list(NAMES.values()), takefocus=0)
        self.effect.set(NAMES[self.s["effect"]])
        self.effect.bind("<<ComboboxSelected>>", self.on_effect)
        self.effect.grid(row=2, column=1, sticky="ew", pady=4)

        row(3, "Camera")
        self.camera = ttk.Combobox(f, state="disabled", values=[], takefocus=0, postcommand=self.refresh_cameras)
        self.camera.set("Looking for cameras…")
        self.camera.bind("<<ComboboxSelected>>", self.on_camera)
        self.camera.grid(row=3, column=1, sticky="ew", pady=4)

        row(4, "Mode")
        modes = ttk.Frame(f)
        modes.grid(row=4, column=1, sticky="w", pady=4)
        self.mode = tk.StringVar(value=self.s["mode"])
        self.radios = [ttk.Radiobutton(modes, text=t, value=v, variable=self.mode, command=self.on_mode, takefocus=0)
                       for t, v in (("Real room", "room"), ("Virtual bg", "bg"))]
        for i, r in enumerate(self.radios):
            r.grid(row=0, column=i, padx=(0, 16))

        row(5, "Background")
        bgrow = ttk.Frame(f)
        bgrow.grid(row=5, column=1, sticky="ew", pady=4)
        bgrow.columnconfigure(0, weight=1)
        self.bg_label = ttk.Label(bgrow, style="Field.TLabel", width=24)
        self.bg_label.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.bg_buttons = [ttk.Button(bgrow, text=t, command=c, takefocus=0, width=7)
                           for t, c in (("File…", self.pick_file), ("Folder…", self.pick_folder))]
        for i, b in enumerate(self.bg_buttons):
            b.grid(row=0, column=1 + i, padx=(0 if i == 0 else 6, 0))
        self.show_bg()

        extras = ttk.Frame(f)
        extras.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        self.sound = tk.BooleanVar(value=self.s["sound"])
        ttk.Checkbutton(extras, text="♪ Sound", variable=self.sound, command=self.on_sound,
                        style="Toolbutton", takefocus=0).pack(side="left")
        ttk.Button(extras, text="Gestures", takefocus=0, command=lambda: messagebox.showinfo(
            "Gestures", "\n".join(f"{EFFECTS[k].name}: {g}" for k, g in GESTURES.items()) +
            "\n\nHold for half a second (the snap and the throw fire at once). The same or any gesture "
            "brings you back.\nIn Real room mode, Capture room first.", parent=self)).pack(side="left", padx=(6, 0))
        self.capture = ttk.Button(extras, text="Capture room (B)", takefocus=0,
                                  command=lambda: self.engine and self.on and self.engine.capture_room())
        self.capture.pack(side="right")
        self.sync_capture()

        self.button = ttk.Button(f, style="Start.TButton", command=self.toggle_run, takefocus=0)
        self.button.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        self.set_running(False)

    # --- settings, each saved the moment it changes ---
    def save(self):
        save_settings(self.s, self.path)

    def on_effect(self, _=None):
        self.s["effect"] = next(k for k, n in NAMES.items() if n == self.effect.get())
        self.save()
        if self.engine and self.on:
            self.engine.set_effect(self.s["effect"])
        self.focus_set()  # so Space/B/N reach the window again

    def on_camera(self, _=None):
        self.s["camera"] = self.camera.get()  # by name: indexes shift when an iPhone or USB camera comes and goes
        self.save()
        self.focus_set()

    def on_mode(self):
        self.s["mode"] = self.mode.get()
        self.save()
        self.sync_capture()

    def sync_capture(self):  # the engine ignores B in bg mode too
        self.capture.state(["disabled" if self.mode.get() == "bg" else "!disabled"])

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
                if e.status:
                    self.say(e.status)
                if e.preview is not None and e.preview is not self.shown:
                    self.shown = e.preview
                    h, w = e.preview.shape[:2]
                    small = cv2.resize(e.preview, (PREVIEW_W, PREVIEW_W * h // w), interpolation=cv2.INTER_AREA)
                    self.photo = tk.PhotoImage(data=base64.b64encode(cv2.imencode(".png", small)[1]).decode())
                    self.preview.configure(image=self.photo, text="")
        self.after(33, self.poll)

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

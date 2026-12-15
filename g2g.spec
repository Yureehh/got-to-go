# pyinstaller g2g.spec  (run make_icon.py first)
import os
import sys

from PyInstaller.utils.hooks import collect_data_files

VERSION = os.environ["GITHUB_REF_NAME"].lstrip("v") if os.environ.get("GITHUB_REF_TYPE") == "tag" else "0.0.0"

a = Analysis(
    ["g2g.py"],
    datas=[("models", "models")] + collect_data_files("mediapipe"),
    excludes=["matplotlib"],  # only mediapipe's unused drawing helpers want it; g2g.py stubs it
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="g2g",
    console=False,
    icon="icon.icns" if sys.platform == "darwin" else "icon.ico",
)
coll = COLLECT(exe, a.binaries, a.datas, name="g2g")
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="g2g.app",
        icon="icon.icns",
        bundle_identifier="com.yureehh.g2g",
        info_plist={
            "NSCameraUsageDescription": "g2g needs your camera to make you vanish.",
            "CFBundleShortVersionString": VERSION,
        },
    )

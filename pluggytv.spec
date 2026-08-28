# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller-Bauanleitung fuer PluggyTV.

Anders als im Vorgaengerprojekt muessen hier Dateien mitgepackt werden: die
Oberflaeche liegt nicht mehr als Zeichenkette in der Python-Datei, sondern in
templates/, static/ und data/. Genau dafuer ist "datas" da.

Bauen:
    pyinstaller pluggytv.spec

Ergebnis: dist/PluggyTV.exe - eine einzelne Datei. Die config.json legt sich
beim ersten Start daneben an, nicht in den Entpackordner (siehe config.app_dir).
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

projekt = Path(SPECPATH)
paket = projekt / "pluggytv"

# Die Oberflaeche und die Senderliste gehoeren mit in die .exe.
datas = [
    (str(paket / "web" / "templates"), "pluggytv/web/templates"),
    (str(paket / "web" / "static"), "pluggytv/web/static"),
    (str(paket / "data"), "pluggytv/data"),
]

# PyInstaller findet Importe nicht, die erst zur Laufzeit passieren - und
# genau so werden die Backends geladen (siehe inputs/__init__.py und
# grabbers.py). Ohne diese Liste fehlen sie in der fertigen Datei.
hiddenimports = [
    "pluggytv.inputs.win32",
    "zeroconf",         # fester Name im Netz, erst zur Laufzeit geladen
    "pluggytv.inputs.portable",
    "mss",
    "tkinter",          # schwebender Umschaltknopf
    "PIL._tkinter_finder",
]
try:
    import dxcam  # noqa: F401
    hiddenimports += collect_submodules("dxcam")
except ImportError:
    pass

# Was sicher nicht gebraucht wird. Spart in der Summe erheblich Platz.
#
# tkinter steht hier bewusst NICHT: der schwebende Umschaltknopf
# (floating.py) baut darauf auf. Ohne tkinter startet die .exe zwar, aber der
# Knopf oben in der Ecke fehlt ersatzlos.
excludes = [
    "unittest", "pydoc", "doctest", "test",
    "matplotlib", "scipy", "pandas", "IPython",
    "PIL.ImageQt", "PyQt5", "PySide2",
    # OpenCV wird nur von dxcams Farbumwandlung angefasst; wir nehmen BGRA
    # und kommen deshalb ohne aus.
    "cv2",
]

a = Analysis(
    ["run.py"],
    pathex=[str(projekt)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PluggyTV",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    # Konsole bleibt sichtbar: dort stehen PIN, Adresse und QR-Code.
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=["app.ico"] if (projekt / "app.ico").exists() else None,
)

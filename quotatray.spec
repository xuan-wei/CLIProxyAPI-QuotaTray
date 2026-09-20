# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — run on Windows: ``pyinstaller --noconfirm --clean quotatray.spec``.

Produces a single-file, windowed (no console) ``dist/QuotaTray.exe``.
"""

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

# keyring discovers its built-in backends through its own entry points, which
# need the package metadata present in the bundle; the Windows backend also
# pulls in pywin32-ctypes lazily.
hiddenimports = collect_submodules("keyring.backends") + [
    "win32ctypes.pywin32",
    "win32ctypes.pywin32.pywintypes",
    "win32ctypes.pywin32.win32cred",
]
datas = [("assets", "assets")] + copy_metadata("keyring")

a = Analysis(
    ["launcher.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtMultimedia",
        "PySide6.Qt3DCore",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="QuotaTray",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon="assets/quotatray.ico",
)

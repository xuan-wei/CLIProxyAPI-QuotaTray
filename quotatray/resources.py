"""Locating bundled assets both from source and from a PyInstaller bundle."""

from __future__ import annotations

import sys
from pathlib import Path


def assets_dir() -> Path:
    frozen_base = getattr(sys, "_MEIPASS", None)
    if frozen_base:
        return Path(frozen_base) / "assets"
    return Path(__file__).resolve().parent.parent / "assets"


def asset_path(name: str) -> Path:
    return assets_dir() / name


def app_icon():
    """QIcon for the tray/window; falls back to a stock icon if assets are missing."""
    from PySide6.QtGui import QIcon

    icon = QIcon()
    for name in ("icon_16.png", "icon_32.png", "icon_256.png"):
        p = asset_path(name)
        if p.exists():
            icon.addFile(str(p))
    if icon.isNull():
        from PySide6.QtWidgets import QApplication, QStyle

        app = QApplication.instance()
        if app is not None:
            return app.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
    return icon

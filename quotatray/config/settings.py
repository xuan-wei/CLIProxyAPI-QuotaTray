"""Local (non-secret) settings persisted as JSON.

Mirrors what QuotaMenu keeps in UserDefaults: sites, current site, refresh
interval, alert threshold, hidden accounts, account order, panel size. The
management key itself is NOT stored here — see :mod:`quotatray.config.secrets`
(except as a last-resort fallback when no OS credential store is usable).
"""

from __future__ import annotations

import json
import logging
import os
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger(__name__)

APP_NAME = "QuotaTray"
SETTINGS_FILENAME = "config.json"


def config_dir() -> Path:
    """Per-user config directory, created on demand.

    Windows: %APPDATA%\\QuotaTray   macOS: ~/Library/Application Support/QuotaTray
    Linux:   $XDG_CONFIG_HOME/QuotaTray (default ~/.config/QuotaTray)
    """
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def normalize_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url and "://" not in url:
        url = "http://" + url
    return url


@dataclass
class Site:
    id: str
    name: str
    url: str

    @classmethod
    def create(cls, name: str, url: str) -> "Site":
        return cls(id=uuid.uuid4().hex, name=name.strip(), url=normalize_url(url))

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "url": self.url}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Site":
        return cls(
            id=str(d.get("id") or uuid.uuid4().hex),
            name=str(d.get("name") or ""),
            url=normalize_url(str(d.get("url") or "")),
        )


def _clamp_int(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


@dataclass
class Settings:
    sites: list[Site] = field(default_factory=list)
    current_site_id: Optional[str] = None
    refresh_interval_minutes: int = 5
    alert_enabled: bool = True
    alert_threshold: int = 20
    hidden_accounts: list[str] = field(default_factory=list)
    account_order: list[str] = field(default_factory=list)
    panel_width: int = 380
    panel_height: int = 520
    # Last-resort key storage when no OS credential store is available.
    fallback_keys: dict[str, str] = field(default_factory=dict)
    # Where this settings object is persisted (not serialized).
    path: Optional[Path] = field(default=None, repr=False, compare=False)

    # -- sites -------------------------------------------------------------

    def current_site(self) -> Optional[Site]:
        for s in self.sites:
            if s.id == self.current_site_id:
                return s
        return self.sites[0] if self.sites else None

    def site_by_id(self, site_id: str) -> Optional[Site]:
        for s in self.sites:
            if s.id == site_id:
                return s
        return None

    def remove_site(self, site_id: str) -> None:
        self.sites = [s for s in self.sites if s.id != site_id]
        self.fallback_keys.pop(site_id, None)
        if self.current_site_id == site_id:
            self.current_site_id = self.sites[0].id if self.sites else None

    # -- (de)serialization ------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "sites": [s.to_dict() for s in self.sites],
            "current_site_id": self.current_site_id,
            "refresh_interval_minutes": self.refresh_interval_minutes,
            "alert_enabled": self.alert_enabled,
            "alert_threshold": self.alert_threshold,
            "hidden_accounts": list(self.hidden_accounts),
            "account_order": list(self.account_order),
            "panel_width": self.panel_width,
            "panel_height": self.panel_height,
            "fallback_keys": dict(self.fallback_keys),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any], path: Optional[Path] = None) -> "Settings":
        sites = [Site.from_dict(s) for s in (d.get("sites") or []) if isinstance(s, dict)]
        return cls(
            sites=sites,
            current_site_id=d.get("current_site_id"),
            refresh_interval_minutes=_clamp_int(d.get("refresh_interval_minutes"), 5, 1, 1440),
            alert_enabled=bool(d.get("alert_enabled", True)),
            alert_threshold=_clamp_int(d.get("alert_threshold"), 20, 1, 99),
            hidden_accounts=[str(x) for x in (d.get("hidden_accounts") or [])],
            account_order=[str(x) for x in (d.get("account_order") or [])],
            panel_width=_clamp_int(d.get("panel_width"), 380, 280, 1200),
            panel_height=_clamp_int(d.get("panel_height"), 520, 240, 1600),
            fallback_keys={str(k): str(v) for k, v in (d.get("fallback_keys") or {}).items()},
            path=path,
        )

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "Settings":
        path = Path(path) if path else config_dir() / SETTINGS_FILENAME
        if path.exists():
            try:
                return cls.from_dict(json.loads(path.read_text("utf-8")), path)
            except Exception:
                log.exception("Failed to read settings at %s; starting with defaults", path)
        return cls(path=path)

    def save(self) -> None:
        path = self.path or (config_dir() / SETTINGS_FILENAME)
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), "utf-8")
        os.replace(tmp, path)

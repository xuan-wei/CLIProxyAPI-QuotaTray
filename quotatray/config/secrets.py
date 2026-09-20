"""Management-key storage (the QuotaMenu Keychain equivalent).

Uses the OS credential store through ``keyring``:

* Windows -> Credential Manager (``WinVaultKeyring``)
* macOS   -> Keychain
* Linux   -> SecretService / KWallet if available

The backend is selected explicitly on Windows/macOS rather than through
keyring's entry-point discovery, because entry points are fragile inside a
PyInstaller-frozen executable. If no usable backend exists (or it errors), keys
fall back to the plain settings file so the app still works; the UI surfaces
which mode is active.
"""

from __future__ import annotations

import logging
import sys
from typing import Optional

from .settings import Settings

log = logging.getLogger(__name__)

SERVICE_NAME = "QuotaTray"


class SecretStore:
    def __init__(self, settings: Settings, keyring_module=None):
        self._settings = settings
        self._backend_name: Optional[str] = None
        self._keyring = keyring_module if keyring_module is not None else self._init_keyring()

    # -- backend selection --------------------------------------------------

    def _init_keyring(self):
        try:
            import keyring

            if sys.platform == "win32":
                from keyring.backends.Windows import WinVaultKeyring

                keyring.set_keyring(WinVaultKeyring())
            elif sys.platform == "darwin":
                from keyring.backends.macOS import Keyring

                keyring.set_keyring(Keyring())
            backend = keyring.get_keyring()
            name = type(backend).__name__
            # keyring's "fail" backend raises on every call; treat it as absent.
            if name.lower().startswith("fail") or "null" in name.lower():
                log.warning("No usable keyring backend (%s); using settings-file fallback", name)
                return None
            self._backend_name = name
            log.info("Using credential backend: %s", name)
            return keyring
        except Exception:
            log.exception("keyring unavailable; using settings-file fallback")
            return None

    @property
    def backend_name(self) -> str:
        return self._backend_name or "settings-file (fallback)"

    @property
    def uses_os_store(self) -> bool:
        return self._keyring is not None

    # -- API ----------------------------------------------------------------

    def get(self, site_id: str) -> Optional[str]:
        if self._keyring is not None:
            try:
                value = self._keyring.get_password(SERVICE_NAME, site_id)
                if value:
                    return value
            except Exception:
                log.exception("keyring get failed for site %s", site_id)
        return self._settings.fallback_keys.get(site_id)

    def set(self, site_id: str, key: str) -> None:
        key = (key or "").strip()
        if not key:
            self.delete(site_id)
            return
        if self._keyring is not None:
            try:
                self._keyring.set_password(SERVICE_NAME, site_id, key)
                # Don't leave a stale plaintext copy around.
                if self._settings.fallback_keys.pop(site_id, None) is not None:
                    self._settings.save()
                return
            except Exception:
                log.exception("keyring set failed for site %s; falling back to settings file", site_id)
        self._settings.fallback_keys[site_id] = key
        self._settings.save()

    def delete(self, site_id: str) -> None:
        if self._keyring is not None:
            try:
                self._keyring.delete_password(SERVICE_NAME, site_id)
            except Exception:
                # Missing entries raise in most backends; nothing to do.
                log.debug("keyring delete no-op for site %s", site_id)
        if self._settings.fallback_keys.pop(site_id, None) is not None:
            self._settings.save()

    def has_key(self, site_id: str) -> bool:
        return bool(self.get(site_id))

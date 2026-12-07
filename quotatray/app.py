"""QuotaTray entry point: tray icon, popup panel, menu, notifications.

Modes:
  quotatray                  normal run
  quotatray --demo           canned data, no CLIProxyAPI needed (UI development)
  quotatray --smoke [out.png]
      Headless self-check used by CI on the frozen Windows build: builds every
      widget with demo data, renders the panel to ``out.png``, round-trips the
      credential store, then exits 0 (non-zero on any failure).
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import tempfile
import sys
import time
from pathlib import Path

from . import __version__
from .config import APP_NAME, SecretStore, Settings, config_dir

log = logging.getLogger(__name__)


# -- bootstrap ---------------------------------------------------------------------


def setup_logging() -> Path:
    log_path = config_dir() / "quotatray.log"
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fh = logging.handlers.RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if not getattr(sys, "frozen", False):
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)
    return log_path


def parse_args(argv):
    p = argparse.ArgumentParser(prog="quotatray")
    p.add_argument("--demo", action="store_true", help="use canned data instead of CLIProxyAPI")
    p.add_argument("--smoke", nargs="?", const="", metavar="PNG", help="headless self-check; optional screenshot path")
    p.add_argument("--visual-check", metavar="DIR", help="exercise demo widgets, save screenshot set, and exit")
    p.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    return p.parse_args(argv)


# -- the application -----------------------------------------------------------------


class TrayApp:
    def __init__(self, qapp, settings: Settings, secrets: SecretStore, demo: bool, smoke: bool = False):
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QMenu, QSystemTrayIcon

        from .resources import app_icon
        from .ui.panel import QuotaPanel
        from .viewmodel import QuotaViewModel

        self.qapp = qapp
        self.settings = settings
        self.secrets = secrets
        self.demo = demo
        self.smoke = smoke

        factory = None
        if demo:
            from .demo import DemoFetcher

            factory = lambda url, key, ttl: DemoFetcher()  # noqa: E731
            if not settings.sites:
                from .config import Site

                settings.sites.append(Site.create("Demo", "http://demo.invalid"))
                settings.current_site_id = settings.sites[0].id
            secrets.set(settings.current_site_id, "demo-key")

        self.vm = QuotaViewModel(settings, secrets, fetcher_factory=factory)
        self.panel = QuotaPanel(self.vm, settings)
        self.panel.settings_requested.connect(self.open_settings)

        icon = app_icon()
        qapp.setWindowIcon(icon)
        from .tray_icon import tray_icon
        self.tray = QSystemTrayIcon(tray_icon(), qapp)
        self.tray.setToolTip(APP_NAME)
        self.tray.activated.connect(self._on_tray_activated)

        self.menu = QMenu()
        self.menu.addAction("打开面板", self.toggle_panel)
        self.menu.addAction("刷新", lambda: self.vm.refresh(force=True))
        self.menu.addAction("设置…", self.open_settings)
        self.startup_action = QAction("开机自动启动", self.menu)
        self.startup_action.setCheckable(True)
        self.startup_action.triggered.connect(self._toggle_startup)
        self.menu.addAction(self.startup_action)
        self.menu.addSeparator()
        self.menu.addAction("打开日志目录", self._open_log_dir)
        about = self.menu.addAction(f"{APP_NAME} {__version__}")
        about.setEnabled(False)
        self.menu.addSeparator()
        self.menu.addAction("退出", qapp.quit)
        self.menu.aboutToShow.connect(self._sync_startup_action)
        if sys.platform != "darwin":
            # Windows/Linux: Qt shows the context menu on right-click natively.
            self.tray.setContextMenu(self.menu)

        self.vm.alert_raised.connect(self._notify)
        self.vm.items_changed.connect(self._update_tooltip)
        self._sync_startup_action()

        t0 = time.monotonic()
        self.tray.show()
        log.info("tray shown in %.0f ms", (time.monotonic() - t0) * 1000)
        QTimer.singleShot(200, self._after_start)

    # -- startup ---------------------------------------------------------------

    def _after_start(self) -> None:
        if self.demo and not self.smoke:
            self.panel.show_near(self.tray.geometry())
        site = self.settings.current_site()
        if site is None or not self.secrets.has_key(site.id):
            self.open_settings()
        else:
            self.vm.refresh(force=False)

    # -- tray interactions -----------------------------------------------------

    def _on_tray_activated(self, reason) -> None:
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QSystemTrayIcon

        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_panel()
        elif reason == QSystemTrayIcon.ActivationReason.Context and sys.platform == "darwin":
            self.menu.exec(QCursor.pos())

    def toggle_panel(self) -> None:
        if self.panel.isVisible():
            self.panel.hide()
            return
        if self.panel.recently_hidden():
            return
        self.panel.show_near(self.tray.geometry())

    def open_settings(self) -> None:
        from PySide6.QtWidgets import QDialog

        from .ui.settings_dialog import SettingsDialog

        self.panel.hide()
        dlg = SettingsDialog(self.settings, self.secrets, self.vm)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.vm.apply_settings()
            self.vm.refresh(force=True)
        else:
            # Cancel discards in-memory edits to the JSON-backed fields.
            fresh = Settings.load(self.settings.path)
            self.settings.__dict__.update(fresh.__dict__)
            self.vm.apply_settings()

    def _toggle_startup(self, checked: bool) -> None:
        from .system import startup

        if not startup.set_enabled(checked):
            self.startup_action.setChecked(startup.is_enabled())

    def _sync_startup_action(self) -> None:
        from .system import startup

        self.startup_action.setEnabled(startup.is_supported() and not self.demo)
        self.startup_action.setChecked(startup.is_enabled() if not self.demo else False)

    def _open_log_dir(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(config_dir())))

    # -- feedback ------------------------------------------------------------------

    def _notify(self, title: str, body: str) -> None:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QSystemTrayIcon

        log.info("alert: %s — %s", title, body)
        if self.smoke or self.demo:
            # Previews must not display real account notifications.
            return
        # Deferred so a slow/blocked toast can never hold up the panel update
        # that follows the alert in the same result handler.
        QTimer.singleShot(
            0, lambda: self.tray.showMessage(title, body, QSystemTrayIcon.MessageIcon.Warning, 8000)
        )

    def _update_tooltip(self) -> None:
        worst = self.vm.min_remaining()
        if worst is None:
            self.tray.setToolTip(f"{APP_NAME} · {self.vm.site_name}")
        else:
            pct, item = worst
            self.tray.setToolTip(f"{APP_NAME} · 最低剩余 {pct:.0f}% ({item.provider_name} {item.account})")


# -- smoke test ------------------------------------------------------------------------


def _run_smoke(qapp, app: TrayApp, png_path: str) -> int:
    """Exercise everything headlessly; returns a process exit code."""
    from PySide6.QtCore import QTimer

    state = {"code": 3, "rendered": False}
    started = time.monotonic()

    def on_items():
        if state["rendered"] or not app.vm.items:
            return
        state["rendered"] = True
        try:
            app.panel.show_near(None)
            qapp.processEvents()
            if png_path:
                pix = app.panel.grab()
                if not pix.save(png_path):
                    raise RuntimeError(f"could not save screenshot to {png_path}")
                log.info("smoke: screenshot saved to %s (%dx%d)", png_path, pix.width(), pix.height())
            from .ui.rows import AccountRow

            n_rows = len(app.panel.findChildren(AccountRow))
            if n_rows == 0:
                raise RuntimeError("panel rendered no account rows")
            # Credential store round-trip (validates the frozen keyring backend).
            probe_id = "smoke-probe"
            app.secrets.set(probe_id, "smoke-value")
            got = app.secrets.get(probe_id)
            app.secrets.delete(probe_id)
            if got != "smoke-value":
                raise RuntimeError(f"secret round-trip failed (backend={app.secrets.backend_name})")
            log.info("smoke: OK — %d rows, secrets backend=%s, os_store=%s",
                     n_rows, app.secrets.backend_name, app.secrets.uses_os_store)
            state["code"] = 0
        except Exception:
            log.exception("smoke: FAILED")
            state["code"] = 1
        finally:
            QTimer.singleShot(50, qapp.quit)

    def watchdog():
        if not state["rendered"] and time.monotonic() - started > 60:
            log.error("smoke: timed out waiting for data")
            state["code"] = 2
            qapp.quit()

    app.vm.items_changed.connect(on_items)
    wd = QTimer()
    wd.timeout.connect(watchdog)
    wd.start(500)
    app.vm.refresh(force=True)
    qapp.exec()
    return state["code"]


# -- main ----------------------------------------------------------------------------------


def main(argv=None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    log_path = setup_logging()
    log.info("%s %s starting (python %s, frozen=%s)", APP_NAME, __version__, sys.version.split()[0], getattr(sys, "frozen", False))

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

    qapp = QApplication(sys.argv)
    qapp.setApplicationName(APP_NAME)
    qapp.setApplicationVersion(__version__)
    qapp.setQuitOnLastWindowClosed(False)

    smoke = args.smoke is not None
    preview = args.demo or smoke or bool(args.visual_check)
    lock = QLockFile(str(config_dir() / ("quotatray-preview.lock" if preview else "quotatray.lock")))
    if not (smoke or args.visual_check) and not lock.tryLock(100):
        QMessageBox.information(None, APP_NAME, f"{APP_NAME} 已经在运行（托盘区）。")
        return 0

    if not (smoke or args.visual_check) and not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, APP_NAME, "当前系统没有可用的系统托盘，无法运行。")
        return 1

    # Keep the TemporaryDirectory alive for the entire preview session. A demo
    # must never load production sites or replace a real site's saved secret.
    preview_dir = None
    if preview:
        preview_dir = tempfile.TemporaryDirectory(prefix="quotatray-preview-")
        settings = Settings(path=Path(preview_dir.name) / "config.json", alert_enabled=False)
    else:
        settings = Settings.load()
    if preview and not smoke:
        from .demo import MemoryKeyring
        secrets = SecretStore(settings, keyring_module=MemoryKeyring())
        secrets._backend_name = "Demo memory (no saved credentials)"
    else:
        secrets = SecretStore(settings)
    log.info("config: %s | log: %s | secrets backend: %s", settings.path, log_path, secrets.backend_name)

    app = TrayApp(qapp, settings, secrets, demo=preview, smoke=smoke or bool(args.visual_check))
    if args.visual_check:
        from .visual_check import run_visual_check
        return run_visual_check(qapp, app, args.visual_check)
    if smoke:
        return _run_smoke(qapp, app, args.smoke)
    return qapp.exec()


if __name__ == "__main__":
    raise SystemExit(main())

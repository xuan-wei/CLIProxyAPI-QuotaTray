"""Drive the actual demo UI and capture comparable Mac/Windows screenshots."""
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox


def run_visual_check(qapp, app, directory):
    output = Path(directory)
    output.mkdir(parents=True, exist_ok=True)
    result = {"code": 2, "started": False}

    def save(widget, name):
        qapp.processEvents()
        if not widget.grab().save(str(output / name)):
            raise RuntimeError(f"Could not save {name}")

    def capture():
        if result["started"] or not app.vm.items:
            return
        result["started"] = True
        try:
            panel = app.panel
            panel.resize(420, 640)
            panel.show_near(None)
            save(panel, "panel-top.png")
            bar = panel._scroll.verticalScrollBar()
            bar.setValue(bar.maximum())
            save(panel, "panel-bottom.png")
            bar.setValue(0)
            panel.resize(320, 520)
            save(panel, "panel-narrow.png")
            panel.hide()

            from .ui.settings_dialog import SettingsDialog, SiteDialog
            settings = SettingsDialog(app.settings, app.secrets, app.vm)
            settings.show()
            save(settings, "settings.png")
            site = SiteDialog(app.secrets, None, settings)
            site.show()
            save(site, "add-site.png")
            buttons = site.findChild(QDialogButtonBox)
            QTest.mouseClick(buttons.button(QDialogButtonBox.StandardButton.Cancel), Qt.MouseButton.LeftButton)
            assert site.result() == QDialog.DialogCode.Rejected
            settings.close()

            key = app.vm.visible_items()[0].key
            app.vm.hide_account(key)
            assert key not in [item.key for item in app.vm.visible_items()]
            app.vm.unhide_account(key)
            assert key in [item.key for item in app.vm.visible_items()]
            result["code"] = 0
            print(f"VISUAL_CHECK_PASS: screenshots saved to {output}", flush=True)
        except Exception:
            import traceback
            traceback.print_exc()
            result["code"] = 1
        finally:
            QTimer.singleShot(50, qapp.quit)

    app.vm.items_changed.connect(capture)
    QTimer.singleShot(30000, qapp.quit)
    app.vm.refresh(force=True)
    qapp.exec()
    return result["code"]

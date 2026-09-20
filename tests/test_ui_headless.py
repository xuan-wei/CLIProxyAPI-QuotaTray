"""Headless widget construction test: every UI class builds without a display."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from quotatray.config import SecretStore, Settings, Site  # noqa: E402
from quotatray.core.models import QuotaItem  # noqa: E402
from quotatray.demo import _SAMPLE  # noqa: E402
from quotatray.ui.panel import QuotaPanel  # noqa: E402
from quotatray.ui.rows import AccountRow  # noqa: E402
from quotatray.ui.settings_dialog import SettingsDialog, SiteDialog  # noqa: E402
from quotatray.viewmodel import QuotaViewModel  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class _NoKeyring:
    def get_password(self, *a):
        return None

    def set_password(self, *a):
        pass

    def delete_password(self, *a):
        pass


def _vm(tmp_path):
    settings = Settings(path=tmp_path / "c.json")
    site = Site.create("Test", "http://t")
    settings.sites = [site]
    settings.current_site_id = site.id
    secrets = SecretStore(settings, keyring_module=_NoKeyring())
    vm = QuotaViewModel(settings, secrets, fetcher_factory=lambda *a: None)
    vm._items = [QuotaItem.from_dict(q) for q in _SAMPLE]
    return settings, secrets, vm


def test_panel_renders_demo_rows(qapp, tmp_path):
    settings, secrets, vm = _vm(tmp_path)
    panel = QuotaPanel(vm, settings)
    panel.rebuild()
    rows = panel.findChildren(AccountRow)
    assert len(rows) == len(_SAMPLE)
    pix = panel.grab()
    assert not pix.isNull()

    vm.hide_account(rows[0].item.key)
    assert len(vm.visible_items()) == len(_SAMPLE) - 1


def test_settings_and_site_dialogs_build(qapp, tmp_path):
    settings, secrets, vm = _vm(tmp_path)
    dlg = SettingsDialog(settings, secrets, vm)
    assert dlg.site_list.count() == 1
    site_dlg = SiteDialog(secrets, settings.sites[0])
    assert site_dlg.url_edit.text() == "http://t"

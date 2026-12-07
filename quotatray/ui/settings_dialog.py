"""Settings window (SettingsView port): sites & keys, refresh, alerts, startup, hidden accounts."""

from __future__ import annotations

import logging
from typing import Optional

import httpx
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import SecretStore, Settings, Site
from ..config.settings import normalize_url
from ..system import startup
from ..viewmodel import QuotaViewModel
from ..worker import BackgroundTask

log = logging.getLogger(__name__)


def _probe_site(url: str, key: str) -> str:
    """Synchronous connectivity check; returns a human-readable message."""
    resp = httpx.get(
        f"{url}/v0/management/auth-files",
        headers={"Authorization": f"Bearer {key}"},
        timeout=10.0,
    )
    if resp.status_code == 401 or resp.status_code == 403:
        return f"管理密钥无效 (HTTP {resp.status_code})"
    if resp.status_code != 200:
        return f"服务器返回 HTTP {resp.status_code}"
    try:
        files = resp.json().get("files", [])
    except ValueError:
        return "连接成功，但响应不是 JSON（地址是否指向 CLIProxyAPI？）"
    return f"连接成功，发现 {len(files)} 个账号文件"


class SiteDialog(QDialog):
    def __init__(self, secrets: SecretStore, site: Optional[Site] = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("编辑站点" if site else "添加站点")
        self.setModal(True)
        self._secrets = secrets
        self._site = site
        self._task: Optional[BackgroundTask] = None

        form = QFormLayout()
        self.name_edit = QLineEdit(site.name if site else "")
        self.name_edit.setPlaceholderText("例如：家里的服务器")
        self.url_edit = QLineEdit(site.url if site else "")
        self.url_edit.setPlaceholderText("http://127.0.0.1:8317")
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        if site and secrets.has_key(site.id):
            self.key_edit.setPlaceholderText("（已保存，留空则不修改）")
        else:
            self.key_edit.setPlaceholderText("CLIProxyAPI management key")
        form.addRow("名称", self.name_edit)
        form.addRow("地址", self.url_edit)
        form.addRow("管理密钥", self.key_edit)

        store_hint = QLabel(f"密钥存储: {secrets.backend_name}")
        store_hint.setStyleSheet("color: gray; font-size: 11px;")
        form.addRow("", store_hint)

        test_row = QHBoxLayout()
        self.test_btn = QPushButton("测试连接")
        self.test_btn.clicked.connect(self._test)
        if secrets.backend_name.startswith("Demo memory"):
            self.test_btn.setEnabled(False)
            self.test_btn.setToolTip("Demo 使用模拟数据，不连接真实服务")
        self.test_label = QLabel("")
        self.test_label.setWordWrap(True)
        test_row.addWidget(self.test_btn)
        test_row.addWidget(self.test_label, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(test_row)
        layout.addWidget(buttons)
        self.resize(440, self.sizeHint().height())

    def _effective_key(self) -> str:
        typed = self.key_edit.text().strip()
        if typed:
            return typed
        if self._site:
            return self._secrets.get(self._site.id) or ""
        return ""

    def _test(self) -> None:
        url = normalize_url(self.url_edit.text())
        key = self._effective_key()
        if not url or not key:
            self.test_label.setText("请先填写地址和管理密钥")
            return
        self.test_btn.setEnabled(False)
        self.test_label.setText("测试中…")
        self._task = BackgroundTask(lambda: _probe_site(url, key), parent=self)
        self._task.done.connect(self._on_test_done)
        self._task.failed.connect(self._on_test_done)
        self._task.start()

    def _on_test_done(self, message) -> None:
        self.test_btn.setEnabled(True)
        self.test_label.setText(str(message))

    def _accept(self) -> None:
        name = self.name_edit.text().strip()
        url = normalize_url(self.url_edit.text())
        if not url:
            QMessageBox.warning(self, "缺少地址", "请填写 CLIProxyAPI 地址。")
            return
        if not name:
            name = url
        if self._site is None:
            self._site = Site.create(name, url)
        else:
            self._site.name = name
            self._site.url = url
        typed = self.key_edit.text().strip()
        if typed:
            self._secrets.set(self._site.id, typed)
        elif not self._secrets.has_key(self._site.id):
            QMessageBox.warning(self, "缺少管理密钥", "请填写 management key。")
            return
        self.accept()

    @property
    def site(self) -> Optional[Site]:
        return self._site


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, secrets: SecretStore, vm: QuotaViewModel, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("QuotaTray 设置")
        self.setModal(True)
        self.settings = settings
        self.secrets = secrets
        self.vm = vm
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        layout = QVBoxLayout(self)

        # -- Sites -------------------------------------------------------------
        sites_box = QGroupBox("站点（CLIProxyAPI）")
        sites_layout = QVBoxLayout(sites_box)
        self.site_list = QListWidget()
        self.site_list.itemDoubleClicked.connect(lambda _: self._edit_site())
        sites_layout.addWidget(self.site_list)
        site_btns = QHBoxLayout()
        for text, slot in (
            ("添加", self._add_site),
            ("编辑", self._edit_site),
            ("删除", self._remove_site),
            ("设为当前", self._set_current),
        ):
            b = QPushButton(text)
            b.clicked.connect(slot)
            site_btns.addWidget(b)
        site_btns.addStretch(1)
        sites_layout.addLayout(site_btns)
        layout.addWidget(sites_box)

        # -- Refresh & alerts ------------------------------------------------------
        general = QGroupBox("刷新与提醒")
        form = QFormLayout(general)
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 1440)
        self.interval_spin.setSuffix(" 分钟")
        self.interval_spin.setValue(settings.refresh_interval_minutes)
        form.addRow("自动刷新间隔", self.interval_spin)

        self.alert_check = QCheckBox("剩余额度低于阈值时通知")
        self.alert_check.setChecked(settings.alert_enabled)
        form.addRow("", self.alert_check)
        self.threshold_spin = QSpinBox()
        self.threshold_spin.setRange(1, 99)
        self.threshold_spin.setSuffix(" %")
        self.threshold_spin.setValue(settings.alert_threshold)
        form.addRow("提醒阈值（剩余）", self.threshold_spin)

        self.startup_check = QCheckBox("开机自动启动")
        if startup.is_supported() and not secrets.backend_name.startswith("Demo memory"):
            self.startup_check.setChecked(startup.is_enabled())
        else:
            self.startup_check.setEnabled(False)
            self.startup_check.setToolTip("仅 Windows 支持")
        form.addRow("", self.startup_check)
        layout.addWidget(general)

        # -- Hidden accounts -------------------------------------------------------
        hidden_box = QGroupBox("已隐藏的账号")
        hidden_layout = QHBoxLayout(hidden_box)
        self.hidden_list = QListWidget()
        hidden_layout.addWidget(self.hidden_list, 1)
        unhide = QPushButton("恢复显示")
        unhide.clicked.connect(self._unhide)
        hidden_layout.addWidget(unhide, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(hidden_box)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._reload_sites()
        self._reload_hidden()
        self.resize(520, 600)

    # -- sites -----------------------------------------------------------------

    def _reload_sites(self) -> None:
        self.site_list.clear()
        for s in self.settings.sites:
            marker = "●  " if s.id == self.settings.current_site_id else "○  "
            keyed = "" if self.secrets.has_key(s.id) else "  （无密钥）"
            item = QListWidgetItem(f"{marker}{s.name}  —  {s.url}{keyed}")
            item.setData(Qt.ItemDataRole.UserRole, s.id)
            self.site_list.addItem(item)

    def _selected_site(self) -> Optional[Site]:
        item = self.site_list.currentItem()
        if item is None:
            return None
        return self.settings.site_by_id(item.data(Qt.ItemDataRole.UserRole))

    def _add_site(self) -> None:
        dlg = SiteDialog(self.secrets, None, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.site:
            self.settings.sites.append(dlg.site)
            if self.settings.current_site_id is None:
                self.settings.current_site_id = dlg.site.id
            self._reload_sites()

    def _edit_site(self) -> None:
        site = self._selected_site()
        if site is None:
            return
        dlg = SiteDialog(self.secrets, site, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._reload_sites()

    def _remove_site(self) -> None:
        site = self._selected_site()
        if site is None:
            return
        if QMessageBox.question(self, "删除站点", f"删除「{site.name}」及其保存的密钥？") != QMessageBox.StandardButton.Yes:
            return
        self.secrets.delete(site.id)
        self.settings.remove_site(site.id)
        self._reload_sites()

    def _set_current(self) -> None:
        site = self._selected_site()
        if site is None:
            return
        self.settings.current_site_id = site.id
        self._reload_sites()

    # -- hidden accounts ---------------------------------------------------------

    def _reload_hidden(self) -> None:
        self.hidden_list.clear()
        known = {it.key: it for it in self.vm.items}
        for key in self.settings.hidden_accounts:
            it = known.get(key)
            text = f"{it.provider_name} · {it.account}" if it else key
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.hidden_list.addItem(item)

    def _unhide(self) -> None:
        item = self.hidden_list.currentItem()
        if item is None:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key in self.settings.hidden_accounts:
            self.settings.hidden_accounts.remove(key)
        self._reload_hidden()

    # -- save ------------------------------------------------------------------------

    def _save(self) -> None:
        self.settings.refresh_interval_minutes = self.interval_spin.value()
        self.settings.alert_enabled = self.alert_check.isChecked()
        self.settings.alert_threshold = self.threshold_spin.value()
        if startup.is_supported() and self.startup_check.isEnabled():
            if not startup.set_enabled(self.startup_check.isChecked()):
                QMessageBox.warning(self, "开机启动", "写入注册表失败，请查看日志。")
        self.settings.save()
        self.accept()

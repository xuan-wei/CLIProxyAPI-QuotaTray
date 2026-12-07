"""The frameless popup anchored to the tray icon (PanelManager + QuotaMenuView port)."""

from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..config import Settings
from ..viewmodel import QuotaViewModel
from .rows import AccountRow
from .styles import panel_qss
from .icons import configure_button

# Clicking the tray icon while the panel is open deactivates (hides) the panel
# and then delivers the click; ignore "show" requests this soon after a hide.
_REOPEN_GUARD_SECONDS = 0.35


class QuotaPanel(QWidget):
    settings_requested = Signal()

    def __init__(self, vm: QuotaViewModel, settings: Settings):
        super().__init__(
            None,
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.vm = vm
        self.settings = settings
        self._hidden_at = 0.0
        self.setObjectName("QuotaPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(panel_qss())
        self.resize(settings.panel_width, settings.panel_height)
        self.setMinimumSize(280, 240)

        root = QVBoxLayout(self)
        root.setSizeConstraint(QVBoxLayout.SizeConstraint.SetNoConstraint)
        root.setContentsMargins(12, 12, 12, 6)
        root.setSpacing(10)

        # Header: site name + status on the left, actions on the right.
        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self._title = QLabel(vm.site_name)
        self._title.setObjectName("PanelTitle")
        self._status = QLabel(vm.status_text)
        self._status.setObjectName("PanelStatus")
        self._status.setWordWrap(True)
        titles.addWidget(self._title)
        titles.addWidget(self._status)
        header.addLayout(titles, 1)

        self._refresh_btn = QToolButton()
        configure_button(self._refresh_btn, "refresh", "强制刷新全部")
        self._refresh_btn.clicked.connect(lambda: vm.refresh(force=True))
        header.addWidget(self._refresh_btn)

        settings_btn = QToolButton()
        configure_button(settings_btn, "settings", "设置")
        self._settings_btn = settings_btn
        settings_btn.clicked.connect(self.settings_requested.emit)
        header.addWidget(settings_btn)
        root.addLayout(header)

        # Scrollable account list.
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._container = QWidget()
        self._container.setObjectName("AccountList")
        self._list = QVBoxLayout(self._container)
        self._list.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinAndMaxSize)
        self._list.setContentsMargins(0, 0, 4, 0)
        self._list.setSpacing(10)
        self._list.addStretch(1)
        self._scroll.setWidget(self._container)
        root.addWidget(self._scroll, 1)

        # Footer: resize grip (QuotaMenu lets you drag the panel height).
        footer = QHBoxLayout()
        footer.addStretch(1)
        grip = QSizeGrip(self)
        grip.setFixedSize(14, 14)
        footer.addWidget(grip)
        root.addLayout(footer)

        self._save_size_timer = QTimer(self)
        self._save_size_timer.setSingleShot(True)
        self._save_size_timer.setInterval(600)
        self._save_size_timer.timeout.connect(self._persist_size)

        vm.items_changed.connect(self.rebuild)
        vm.status_changed.connect(self._status.setText)
        vm.loading_changed.connect(self._refresh_btn.setDisabled)
        self.rebuild()

    # -- content -------------------------------------------------------------

    def rebuild(self) -> None:
        self.setStyleSheet(panel_qss())
        configure_button(self._refresh_btn, "refresh", "强制刷新全部")
        configure_button(self._settings_btn, "settings", "设置")
        self._title.setText(self.vm.site_name)
        while self._list.count() > 1:  # keep trailing stretch
            item = self._list.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)  # detach now so findChildren() is accurate immediately
                w.deleteLater()

        items = self.vm.visible_items()
        if not items:
            placeholder = QLabel(self._empty_text())
            placeholder.setObjectName("Muted")
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            placeholder.setWordWrap(True)
            placeholder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            self._list.insertWidget(0, placeholder)
            return

        for i, item in enumerate(items):
            row = AccountRow(item)
            row.refresh_requested.connect(self.vm.refresh_account)
            row.hide_requested.connect(self.vm.hide_account)
            row.move_requested.connect(self.vm.move_account)
            self._list.insertWidget(i, row)

    def _empty_text(self) -> str:
        if self.settings.current_site() is None:
            return "还没有配置站点。\n点击右上角 ⚙ 添加 CLIProxyAPI 地址和管理密钥。"
        if self.vm.hidden_items() and not self.vm.visible_items() and self.vm.items:
            return "所有账号都已隐藏，可在设置中恢复显示。"
        if self.vm.loading:
            return "正在加载…"
        return "暂无账号数据。"

    # -- placement / visibility -----------------------------------------------

    def show_near(self, anchor: QRect | None) -> None:
        screen = None
        if anchor is not None and not anchor.isNull():
            screen = QGuiApplication.screenAt(anchor.center())
        if screen is None:
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()

        w, h = self.width(), self.height()
        if anchor is not None and not anchor.isNull():
            x = anchor.center().x() - w // 2
            # Taskbar at the bottom (Windows default) -> open upwards; else downwards.
            if anchor.center().y() > area.center().y():
                y = anchor.top() - h - 6
            else:
                y = anchor.bottom() + 6
        else:
            pos = QCursor.pos()
            x, y = pos.x() - w // 2, pos.y() - h - 6

        x = max(area.left() + 4, min(x, area.right() - w - 4))
        y = max(area.top() + 4, min(y, area.bottom() - h - 4))
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()

    def recently_hidden(self) -> bool:
        return (time.monotonic() - self._hidden_at) < _REOPEN_GUARD_SECONDS

    def event(self, e: QEvent) -> bool:
        if e.type() == QEvent.Type.WindowDeactivate and self.isVisible():
            self._hidden_at = time.monotonic()
            self.hide()
        return super().event(e)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._save_size_timer.start()

    def _persist_size(self) -> None:
        if self.width() == self.settings.panel_width and self.height() == self.settings.panel_height:
            return
        self.settings.panel_width = self.width()
        self.settings.panel_height = self.height()
        self.settings.save()

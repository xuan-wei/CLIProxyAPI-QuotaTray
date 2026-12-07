"""Per-account card and per-window progress rows (QuotaRowView port)."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.models import QuotaItem, QuotaWindow
from .styles import progress_qss
from .icons import configure_button


class WindowRow(QWidget):
    def __init__(self, window: QuotaWindow, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        label = QLabel(window.label)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        top.addWidget(label)
        if window.detail:
            detail = QLabel(window.detail)
            detail.setObjectName("Muted")
            top.addWidget(detail)
        value = QLabel("额度可用" if window.shows_quota_available else ("—" if window.remaining_percent is None else f"{window.remaining_percent:.0f}%"))
        value.setStyleSheet("font-weight: 600;")
        value.setToolTip({"ok": "余量充足", "warn": "注意余量", "low": "余量偏低", "unknown": "暂无数据"}[window.status])
        top.addWidget(value)
        layout.addLayout(top)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(int(round(window.remaining_percent or 0)))
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        bar.setStyleSheet(progress_qss(window.status))
        layout.addWidget(bar)

        if window.reset_at:
            try:
                reset_time = datetime.fromisoformat(window.reset_at.replace(" UTC", "+00:00").replace("Z", "+00:00"))
                reset_text = reset_time.astimezone().strftime("%m-%d %H:%M")
            except (ValueError, TypeError):
                reset_text = window.reset_at
            reset = QLabel(f"重置时间  {reset_text}")
            reset.setObjectName("Muted")
            reset.setWordWrap(True)
            reset.setToolTip(window.reset_at)
            layout.addWidget(reset)


class AccountRow(QFrame):
    refresh_requested = Signal(str)
    hide_requested = Signal(str)
    move_requested = Signal(str, int)

    def __init__(self, item: QuotaItem, parent: QWidget | None = None):
        super().__init__(parent)
        self.item = item
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setObjectName("AccountRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(6)

        heading = QHBoxLayout()
        name = QLabel(item.account or item.name or "(unnamed)")
        name.setObjectName("AccountName")
        name.setMinimumWidth(0)
        name.setWordWrap(True)
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        heading.addWidget(name, 1)

        refresh = QToolButton()
        configure_button(refresh, "refresh", "刷新此账号")
        refresh.setAutoRaise(True)
        refresh.clicked.connect(lambda: self.refresh_requested.emit(item.key))
        heading.addWidget(refresh)
        layout.addLayout(heading)

        metadata = QHBoxLayout()
        metadata.setSpacing(6)
        badge = QLabel(item.provider_name)
        badge.setObjectName("ProviderBadge")
        metadata.addWidget(badge)
        if item.plan:
            plan = QLabel(str(item.plan))
            plan.setObjectName("PlanBadge")
            plan.setToolTip("套餐")
            metadata.addWidget(plan)
        metadata.addStretch(1)
        layout.addLayout(metadata)

        if item.is_error:
            err = QLabel(f"错误: {item.error or 'unknown'}")
            err.setObjectName("ErrorText")
            err.setWordWrap(True)
            layout.addWidget(err)
            return

        if not item.windows:
            none = QLabel("没有额度窗口数据")
            none.setObjectName("Muted")
            layout.addWidget(none)
        last_group = None
        for w in item.windows:
            if w.group and w.group != last_group:
                heading = QLabel(w.group)
                heading.setTextFormat(Qt.TextFormat.PlainText)
                heading.setObjectName("GroupTitle")
                heading.setWordWrap(True)
                layout.addWidget(heading)
            last_group = w.group
            layout.addWidget(WindowRow(w))

        if item.extra:
            extra = QLabel(f"{item.extra.label}: {item.extra.used} / {item.extra.limit}")
            extra.setObjectName("Muted")
            layout.addWidget(extra)

        if item.last_error:
            stale = QLabel(f"上次刷新失败，显示旧数据: {item.last_error}")
            stale.setObjectName("StaleText")
            stale.setWordWrap(True)
            layout.addWidget(stale)

    def _show_menu(self, pos) -> None:
        menu = QMenu(self)
        key = self.item.key
        act_refresh = QAction("刷新此账号", menu)
        act_refresh.triggered.connect(lambda: self.refresh_requested.emit(key))
        act_up = QAction("上移", menu)
        act_up.triggered.connect(lambda: self.move_requested.emit(key, -1))
        act_down = QAction("下移", menu)
        act_down.triggered.connect(lambda: self.move_requested.emit(key, 1))
        act_hide = QAction("隐藏此账号", menu)
        act_hide.triggered.connect(lambda: self.hide_requested.emit(key))
        menu.addAction(act_refresh)
        menu.addSeparator()
        menu.addAction(act_up)
        menu.addAction(act_down)
        menu.addSeparator()
        menu.addAction(act_hide)
        menu.exec(self.mapToGlobal(pos))

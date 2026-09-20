"""UI-agnostic application state (the QuotaMenu ``QuotaViewModel`` port).

Owns the fetcher for the current site, the refresh timer, alert de-duplication,
and the hidden/ordered view of accounts. All fetching happens off-thread (see
:mod:`quotatray.worker`); every signal here is emitted on the GUI thread.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from .config import SecretStore, Settings
from .core.fetcher import QuotaFetcher
from .core.models import PROVIDER_ORDER, QuotaItem
from .worker import run_coro

log = logging.getLogger(__name__)

FetcherFactory = Callable[[str, str, int], object]


def _default_factory(url: str, key: str, ttl: int) -> QuotaFetcher:
    return QuotaFetcher(url, key, ttl)


class QuotaViewModel(QObject):
    items_changed = Signal()
    loading_changed = Signal(bool)
    status_changed = Signal(str)
    alert_raised = Signal(str, str)  # title, body

    def __init__(
        self,
        settings: Settings,
        secrets: SecretStore,
        fetcher_factory: Optional[FetcherFactory] = None,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.settings = settings
        self.secrets = secrets
        self._factory: FetcherFactory = fetcher_factory or _default_factory
        self._fetcher = None
        self._items: list[QuotaItem] = []
        self._alerted: set[str] = set()
        self._busy = False
        self.error: Optional[str] = None
        self.last_updated: Optional[datetime] = None
        self.status_text = ""

        self._timer = QTimer(self)
        self._timer.timeout.connect(lambda: self.refresh(force=False))
        self.apply_settings()

    # -- configuration -----------------------------------------------------

    def apply_settings(self) -> None:
        """(Re)build the fetcher for the current site and restart the timer."""
        site = self.settings.current_site()
        self._fetcher = None
        if site is None:
            self._set_status("未配置站点，请打开设置添加 CLIProxyAPI 地址")
        else:
            key = self.secrets.get(site.id)
            if not key:
                self._set_status(f"站点「{site.name}」未设置管理密钥")
            else:
                # Cache slightly shorter than the timer so each tick re-fetches,
                # while a burst of manual opens within the interval stays cheap.
                ttl = max(30, self.settings.refresh_interval_minutes * 60 - 15)
                self._fetcher = self._factory(site.url, key, ttl)
                if not self._items:
                    self._set_status("准备刷新…")
        self._timer.start(self.settings.refresh_interval_minutes * 60 * 1000)
        self.items_changed.emit()

    @property
    def site_name(self) -> str:
        site = self.settings.current_site()
        return site.name if site else "QuotaTray"

    @property
    def loading(self) -> bool:
        return self._busy

    # -- data access -------------------------------------------------------

    @property
    def items(self) -> list[QuotaItem]:
        return list(self._items)

    def visible_items(self) -> list[QuotaItem]:
        return self.order_items(self._items, self.settings.account_order, self.settings.hidden_accounts)

    def hidden_items(self) -> list[QuotaItem]:
        hidden = set(self.settings.hidden_accounts)
        return [it for it in self._items if it.key in hidden]

    def min_remaining(self) -> Optional[tuple[float, QuotaItem]]:
        best = None
        for it in self.visible_items():
            r = it.min_remaining
            if r is not None and (best is None or r < best[0]):
                best = (r, it)
        return best

    # -- pure helpers (unit-tested) ---------------------------------------

    @staticmethod
    def order_items(items: list[QuotaItem], order: list[str], hidden: list[str]) -> list[QuotaItem]:
        """User-ordered accounts first (in order), then the rest grouped by provider."""
        hidden_set = set(hidden)
        pos = {k: i for i, k in enumerate(order)}
        rank = {p: i for i, p in enumerate(PROVIDER_ORDER)}

        def sort_key(it: QuotaItem):
            if it.key in pos:
                return (0, pos[it.key], 0, "")
            return (1, 0, rank.get(it.provider, len(rank)), it.account.lower())

        return sorted((it for it in items if it.key not in hidden_set), key=sort_key)

    @staticmethod
    def compute_alerts(
        items: list[QuotaItem], threshold: float, already: set[str]
    ) -> tuple[list[tuple[str, str]], set[str]]:
        """Windows below ``threshold`` -> (new alerts to show, all currently-low keys).

        A key is alerted once and re-armed only after it climbs back above the
        threshold (mirrors QuotaMenu's ``alerted`` set).
        """
        active: set[str] = set()
        new: list[tuple[str, str]] = []
        for it in items:
            if it.is_error:
                continue
            for w in it.windows:
                if w.remaining_percent is None or w.remaining_percent >= threshold:
                    continue
                key = f"{it.key}|{w.label}"
                active.add(key)
                if key not in already:
                    new.append((f"{it.provider_name} · {it.account}", f"{w.label} 剩余 {w.remaining_percent:.0f}%"))
        return new, active

    # -- refreshing --------------------------------------------------------

    def refresh(self, force: bool = False) -> None:
        if self._fetcher is None or self._busy:
            return
        coro = self._fetcher.refresh_all if force else self._fetcher.fetch_all
        self._start(coro)

    def refresh_account(self, name: str) -> None:
        if self._fetcher is None or self._busy:
            return
        self._start(lambda: self._fetcher.refresh_account(name))

    def _start(self, factory) -> None:
        self._busy = True
        self.loading_changed.emit(True)
        self._set_status("刷新中…")
        task = run_coro(factory, parent=self)
        task.done.connect(lambda result, t=task: self._on_result(result, t))
        task.failed.connect(lambda msg, t=task: self._on_failed(msg, t))
        task.start()

    def _finish(self, task) -> None:
        self._busy = False
        task.deleteLater()
        self.loading_changed.emit(False)

    def _on_failed(self, message: str, task) -> None:
        self.error = message
        self._set_status(f"刷新失败: {message}")
        self._finish(task)
        self.items_changed.emit()

    def _on_result(self, result, task) -> None:
        quotas = result.get("quotas") if isinstance(result, dict) else None
        error = result.get("error") if isinstance(result, dict) else None
        items = [QuotaItem.from_dict(q) for q in (quotas or []) if isinstance(q, dict)]

        if error and not items and self._items:
            # Keep showing stale data rather than blanking the panel.
            self.error = str(error)
            self._set_status(f"刷新失败（显示旧数据）: {error}")
        else:
            self._items = items
            self.error = str(error) if error else None
            if self.error:
                self._set_status(f"部分失败: {self.error}")
            else:
                self.last_updated = datetime.now()
                self._set_status(f"更新于 {self.last_updated:%H:%M:%S} · {len(items)} 个账号")
            self._check_alerts()

        self._finish(task)
        self.items_changed.emit()

    def _check_alerts(self) -> None:
        if not self.settings.alert_enabled:
            self._alerted = set()
            return
        new, active = self.compute_alerts(self.visible_items(), self.settings.alert_threshold, self._alerted)
        self._alerted = active
        for title, body in new:
            self.alert_raised.emit(title, body)

    def _set_status(self, text: str) -> None:
        self.status_text = text
        self.status_changed.emit(text)

    # -- hide / order ------------------------------------------------------

    def hide_account(self, key: str) -> None:
        if key not in self.settings.hidden_accounts:
            self.settings.hidden_accounts.append(key)
            self.settings.save()
        self.items_changed.emit()

    def unhide_account(self, key: str) -> None:
        if key in self.settings.hidden_accounts:
            self.settings.hidden_accounts.remove(key)
            self.settings.save()
        self.items_changed.emit()

    def move_account(self, key: str, delta: int) -> None:
        keys = [it.key for it in self.visible_items()]
        if key not in keys:
            return
        i = keys.index(key)
        j = max(0, min(len(keys) - 1, i + delta))
        if i == j:
            return
        keys.insert(j, keys.pop(i))
        self.settings.account_order = keys
        self.settings.save()
        self.items_changed.emit()

"""Typed views over the plain-dict payloads returned by :mod:`quotatray.core.fetcher`.

The fetcher intentionally returns plain dicts (identical schema to the
QuotaDashboard web API), so these dataclasses are optional, lightweight wrappers
that the UI layer (Phase 2) can consume with type-safety. Pure logic only —
kept UI/OS-free so it stays unit-testable on any platform.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

# Provider ids as emitted by the fetcher -> human display names.
PROVIDER_NAMES = {
    "codex": "Codex",
    "claude": "Claude",
    "antigravity": "Antigravity",
    "gemini-cli": "Gemini CLI",
    "kimi": "Kimi",
}
# Default grouping order when the user hasn't reordered accounts.
PROVIDER_ORDER = ["claude", "codex", "antigravity", "gemini-cli", "kimi"]


def provider_name(provider: str) -> str:
    return PROVIDER_NAMES.get(provider, provider)


# Status buckets for a remaining-percentage value. Mirrors ``statusColor`` in
# QuotaMenu's QuotaData.swift (>=70 ok / >=30 warn / else low). The concrete
# colors are a UI concern; the thresholds live here so they are testable.
def remaining_status(remaining_percent: Optional[float]) -> str:
    if remaining_percent is None:
        return "unknown"
    if remaining_percent >= 70:
        return "ok"
    if remaining_percent >= 30:
        return "warn"
    return "low"


@dataclass
class QuotaWindow:
    label: str
    used_percent: Optional[float] = None
    remaining_percent: Optional[float] = None
    reset_at: Optional[str] = None
    detail: Optional[str] = None
    group: Optional[str] = None
    shows_quota_available: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "QuotaWindow":
        return cls(
            label=d.get("label", ""),
            used_percent=d.get("used_percent"),
            remaining_percent=d.get("remaining_percent"),
            reset_at=d.get("reset_at"),
            detail=d.get("detail"),
            group=d.get("group"),
            shows_quota_available=d.get("shows_quota_available") is True,
        )

    @property
    def status(self) -> str:
        return remaining_status(self.remaining_percent)


@dataclass
class QuotaExtra:
    label: str
    used: str
    limit: str

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "QuotaExtra":
        return cls(label=d.get("label", ""), used=d.get("used", ""), limit=d.get("limit", ""))


@dataclass
class QuotaItem:
    provider: str
    account: str
    name: str = ""
    plan: Optional[str] = None
    disabled: bool = False
    status: str = "success"
    error: Optional[str] = None
    last_error: Optional[str] = None
    fetched_at: Optional[str] = None
    windows: list[QuotaWindow] = field(default_factory=list)
    extra: Optional[QuotaExtra] = None

    @property
    def is_error(self) -> bool:
        return self.status == "error"

    @property
    def key(self) -> str:
        """Stable identity for hide/order bookkeeping (auth-file name, else account)."""
        return self.name or self.account

    @property
    def provider_name(self) -> str:
        return provider_name(self.provider)

    @property
    def min_remaining(self) -> Optional[float]:
        values = [w.remaining_percent for w in self.windows if w.remaining_percent is not None]
        return min(values) if values else None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "QuotaItem":
        extra = d.get("extra")
        return cls(
            provider=d.get("provider", ""),
            account=d.get("account", ""),
            name=d.get("name", ""),
            plan=d.get("plan"),
            disabled=bool(d.get("disabled", False)),
            status=d.get("status", "success"),
            error=d.get("error"),
            last_error=d.get("last_error"),
            fetched_at=d.get("fetched_at"),
            windows=[QuotaWindow.from_dict(w) for w in (d.get("windows") or [])],
            extra=QuotaExtra.from_dict(extra) if isinstance(extra, dict) else None,
        )

"""Canned data for ``--demo`` / ``--smoke`` runs (no CLIProxyAPI needed).

Exposes the same async surface as :class:`quotatray.core.fetcher.QuotaFetcher`
so the view model can't tell the difference.
"""

from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timezone, timedelta

_SAMPLE = [
    {
        "provider": "claude",
        "account": "alice@example.com",
        "name": "claude-alice.json",
        "plan": "Max",
        "status": "success",
        "windows": [
            {"label": "5小时窗口", "used_percent": 12.0, "remaining_percent": 88.0, "reset_at": "2026-09-20 14:00:00 UTC"},
            {"label": "7天窗口", "used_percent": 55.0, "remaining_percent": 45.0, "reset_at": "2026-09-24 09:00:00 UTC"},
            {"label": "7天 Opus", "used_percent": 81.0, "remaining_percent": 19.0, "reset_at": "2026-09-24 09:00:00 UTC"},
        ],
        "extra": {"label": "额外用量", "used": "$3.20", "limit": "$50.00"},
    },
    {
        "provider": "codex",
        "account": "bob@example.com",
        "name": "codex-bob.json",
        "plan": "Pro 20x",
        "status": "success",
        "windows": [
            {"label": "5小时窗口", "used_percent": 30, "remaining_percent": 70, "reset_at": "2026-09-20 13:30:00 UTC"},
            {"label": "7天窗口", "used_percent": 64, "remaining_percent": 36, "reset_at": "2026-09-25 00:00:00 UTC"},
        ],
    },
    {
        "provider": "codex",
        "account": "carol@example.com",
        "name": "codex-carol.json",
        "plan": "Pro 5x",
        "status": "success",
        "last_error": "HTTP 429",
        "windows": [
            {"label": "5小时窗口", "used_percent": 95, "remaining_percent": 5, "reset_at": "2026-09-20 12:10:00 UTC"},
            {"label": "7天窗口", "used_percent": 20, "remaining_percent": 80, "reset_at": "2026-09-26 00:00:00 UTC"},
        ],
    },
    {
        "provider": "antigravity",
        "account": "dave@example.com",
        "name": "antigravity-dave.json",
        "plan": "Ultra Lite",
        "status": "success",
        "windows": [
            {"group": "Gemini 模型", "label": "5小时限额", "used_percent": 30, "remaining_percent": 70, "reset_at": "2026-09-20 14:00:00 UTC"},
            {"group": "Gemini 模型", "label": "周限额", "used_percent": 8, "remaining_percent": 92, "reset_at": "2026-09-24 09:00:00 UTC"},
            {"group": "Claude 和 GPT 模型", "label": "5小时限额", "used_percent": 0, "remaining_percent": 100, "reset_at": None, "shows_quota_available": True},
            {"group": "Claude 和 GPT 模型", "label": "周限额", "used_percent": 0, "remaining_percent": 100, "reset_at": None, "shows_quota_available": True},
        ],
    },
    {
        "provider": "gemini-cli",
        "account": "erin@example.com",
        "name": "gemini-erin.json",
        "plan": "standard-tier",
        "status": "success",
        "windows": [
            {"label": "Gemini Pro Series", "used_percent": 72.0, "remaining_percent": 28.0, "reset_at": "2026-09-21 00:00:00 UTC"},
        ],
    },
    {
        "provider": "kimi",
        "account": "frank@example.com",
        "name": "kimi-frank.json",
        "plan": "Kimi",
        "status": "success",
        "windows": [
            {"label": "Weekly", "used_percent": 50.0, "remaining_percent": 50.0, "reset_at": None, "detail": "500/1000"},
        ],
    },
    {
        "provider": "claude",
        "account": "grace@example.com",
        "name": "claude-grace.json",
        "plan": None,
        "status": "error",
        "error": "HTTP 401",
        "windows": [],
    },
]


class MemoryKeyring:
    """Preview-only credential backend: never touches Keychain or files."""

    def __init__(self):
        self.values = {}

    def get_password(self, service, username):
        return self.values.get((service, username))

    def set_password(self, service, username, password):
        self.values[(service, username)] = password

    def delete_password(self, service, username):
        self.values.pop((service, username), None)


class DemoFetcher:
    def __init__(self, delay: float = 0.2):
        self._delay = delay

    async def _result(self):
        await asyncio.sleep(self._delay)
        quotas = copy.deepcopy(_SAMPLE)
        now = datetime.now(timezone.utc)
        for q in quotas:
            q["fetched_at"] = now.isoformat()
            for window in q.get("windows", []):
                if window.get("reset_at"):
                    hours = 3 if "5小时" in window["label"] else 72
                    window["reset_at"] = (now + timedelta(hours=hours)).isoformat()
        return {"quotas": quotas}

    async def fetch_all(self):
        return await self._result()

    async def refresh_all(self):
        return await self._result()

    async def refresh_account(self, name: str):
        return await self._result()

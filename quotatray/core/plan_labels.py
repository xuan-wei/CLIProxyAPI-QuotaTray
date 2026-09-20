"""Provider plan-type label mapping.

Kept in one place so QuotaTray, QuotaMenu (Swift) and QuotaDashboard can be
reconciled to the same display labels over time.

The Codex mapping mirrors ``codexPlanLabel`` in
``QuotaMenu/QuotaMenu/Services/QuotaService.swift`` (raw JWT ``plan_type`` ->
display label). Only Codex needs this remapping; other providers already emit
human-readable plan names upstream, so do NOT run their plan values through here
(e.g. Claude's already-computed ``"Pro"`` must not become ``"Pro 20x"``).
"""

from __future__ import annotations

# raw (lowercased) -> display label
_CODEX_PLAN_LABELS = {
    "pro": "Pro 20x",
    "prolite": "Pro 5x",
    "pro-lite": "Pro 5x",
    "pro_lite": "Pro 5x",
    "plus": "Plus",
    "team": "Team",
    "free": "Free",
}


def codex_plan_label(raw):
    """Map a raw Codex ``plan_type`` to its display label.

    Unknown, empty or non-string values are returned unchanged (mirroring the
    Swift implementation, which returns the original ``raw`` in those cases).
    """
    if not isinstance(raw, str):
        return raw
    key = raw.strip().lower()
    if not key:
        return raw
    return _CODEX_PLAN_LABELS.get(key, raw)

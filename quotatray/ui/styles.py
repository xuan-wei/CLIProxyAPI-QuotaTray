"""Colors and shared stylesheet snippets. Palette-relative so it works in light and dark themes."""

from __future__ import annotations

# Remaining-percentage status colors (Apple system colors, matching QuotaMenu).
STATUS_COLORS = {
    "ok": "#34c759",
    "warn": "#ff9f0a",
    "low": "#ff3b30",
    "unknown": "#8e8e93",
}

PROVIDER_COLORS = {
    "codex": "#10a37f",
    "claude": "#d97757",
    "antigravity": "#4285f4",
    "gemini-cli": "#8e44ad",
    "kimi": "#1a73e8",
}

MUTED = "rgba(127,127,127,0.95)"
CARD_BG = "rgba(127,127,127,0.12)"
PANEL_BORDER = "rgba(127,127,127,0.45)"

PANEL_QSS = f"""
#QuotaPanel {{ border: 1px solid {PANEL_BORDER}; }}
#PanelTitle {{ font-size: 14px; font-weight: 600; }}
#PanelStatus {{ font-size: 11px; color: {MUTED}; }}
#AccountRow {{ background: {CARD_BG}; border-radius: 8px; }}
#AccountName {{ font-weight: 600; }}
#Muted {{ font-size: 11px; color: {MUTED}; }}
#ErrorText {{ color: {STATUS_COLORS['low']}; font-size: 12px; }}
#StaleText {{ color: {STATUS_COLORS['warn']}; font-size: 11px; }}
#PlanBadge {{ background: rgba(127,127,127,0.22); border-radius: 8px; padding: 1px 7px; font-size: 11px; }}
QToolButton {{ border: none; padding: 2px 6px; font-size: 15px; }}
QToolButton:hover {{ background: rgba(127,127,127,0.25); border-radius: 4px; }}
QScrollArea {{ border: none; }}
"""


def provider_badge_qss(provider: str) -> str:
    color = PROVIDER_COLORS.get(provider, "#6c757d")
    return (
        f"color: white; background: {color}; border-radius: 4px; "
        "padding: 1px 6px; font-size: 10px; font-weight: 600;"
    )


def progress_qss(status: str) -> str:
    color = STATUS_COLORS.get(status, STATUS_COLORS["unknown"])
    return (
        "QProgressBar { border: none; background: rgba(127,127,127,0.25); border-radius: 3px; }"
        f"QProgressBar::chunk {{ background: {color}; border-radius: 3px; }}"
    )

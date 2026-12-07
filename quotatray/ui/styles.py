"""Semantic light/dark colors for the compact desktop quota panel."""
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

LIGHT = dict(bg="#f4f6f8", card="#ffffff", text="#18212f", muted="#526173",
             border="#dce3ea", track="#e5ebef", hover="#e8eef3", badge="#edf2f6",
             ok="#16805c", warn="#996009", low="#c13945", unknown="#687789")
DARK = dict(bg="#151b23", card="#202935", text="#edf2f7", muted="#b1bdcc",
            border="#364354", track="#384555", hover="#354354", badge="#303e4e",
            ok="#4ccea1", warn="#edba63", low="#ff8b96", unknown="#a2afc0")


def tokens():
    app = QApplication.instance()
    dark = app is not None and app.palette().color(QPalette.ColorRole.Window).lightness() < 128
    return DARK if dark else LIGHT


def panel_qss():
    t = tokens()
    return f"""
#QuotaPanel {{ background: {t['bg']}; border: 1px solid {t['border']}; border-radius: 12px; }}
#QuotaPanel QLabel {{ color: {t['text']}; font-size: 12px; background: transparent; }}
#QuotaPanel #PanelTitle {{ font-size: 16px; font-weight: 600; }}
#QuotaPanel #PanelStatus {{ font-size: 11px; color: {t['muted']}; }}
#QuotaPanel #AccountRow {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 10px; }}
#QuotaPanel #AccountName {{ font-size: 13px; font-weight: 600; }}
#QuotaPanel #Muted {{ font-size: 11px; color: {t['muted']}; }}
#QuotaPanel #GroupTitle {{ font-size: 11px; font-weight: 600; color: {t['muted']}; padding-top: 10px; }}
#QuotaPanel #ErrorText {{ color: {t['low']}; font-size: 12px; }}
#QuotaPanel #StaleText {{ color: {t['warn']}; font-size: 11px; }}
#QuotaPanel #PlanBadge, #QuotaPanel #ProviderBadge {{ background: {t['badge']}; color: {t['muted']}; border-radius: 5px; padding: 3px 7px; font-size: 11px; }}
#QuotaPanel QToolButton {{ border: 1px solid transparent; border-radius: 6px; padding: 4px; }}
#QuotaPanel QToolButton:hover {{ background: {t['hover']}; }}
#QuotaPanel QToolButton:focus {{ border: 1px solid {t['muted']}; }}
#QuotaPanel QToolButton:pressed {{ background: {t['border']}; }}
#QuotaPanel QScrollArea, #QuotaPanel #AccountList {{ background: transparent; border: none; }}
#QuotaPanel QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
#QuotaPanel QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 4px; min-height: 28px; }}
#QuotaPanel QScrollBar::add-line:vertical, #QuotaPanel QScrollBar::sub-line:vertical {{ height: 0; }}
#QuotaPanel QScrollBar::add-page:vertical, #QuotaPanel QScrollBar::sub-page:vertical {{ background: transparent; }}
"""


def progress_qss(status):
    t = tokens()
    return (
        f"QProgressBar {{ border: none; background: {t['track']}; border-radius: 3px; }}"
        f"QProgressBar::chunk {{ background: {t.get(status, t['unknown'])}; border-radius: 3px; }}"
    )

"""Windows tray icon, distinct from the full application artwork."""
import sys


def tray_icon():
    from .ui.icons import vector_icon
    light_taskbar = False
    if sys.platform == 'win32':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
                light_taskbar = bool(winreg.QueryValueEx(key, 'SystemUsesLightTheme')[0])
        except OSError:
            pass
    else:
        from .ui.styles import tokens, LIGHT
        light_taskbar = tokens() is LIGHT
    icon = vector_icon('gauge', '#243448' if light_taskbar else '#edf4fc')
    if sys.platform == 'darwin':
        icon.setIsMask(True)
    return icon

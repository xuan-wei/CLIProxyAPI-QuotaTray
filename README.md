# QuotaTray

A **Windows system-tray** client for monitoring
[CLIProxyAPI](https://github.com/router-for-me/CLIProxyAPI) account quotas —
the Windows counterpart of the macOS menu-bar app [`../QuotaMenu`](../QuotaMenu).

Built with Python + PySide6 (Qt 6); reuses the provider-fetching logic from
[`../QuotaDashboard`](../QuotaDashboard). **Self-contained**: it talks directly to
your CLIProxyAPI instance's management API — no dashboard service required.

Supported providers (via CLIProxyAPI `api-call` proxying): **Codex, Claude,
Antigravity, Gemini CLI, Kimi**.

## Features

| | QuotaMenu (macOS) | QuotaTray (Windows) |
|---|---|---|
| Tray icon, left-click panel / right-click menu | ✅ | ✅ |
| Per-account cards, remaining-% bars (70/30 color thresholds), plan badges | ✅ | ✅ |
| Codex plan labels `Pro 20x` / `Pro 5x` | ✅ | ✅ (shared mapping) |
| Multiple sites, management key in OS credential store | Keychain | Windows Credential Manager |
| Auto refresh (configurable), force refresh, per-account refresh | ✅ | ✅ |
| Keep stale data on refresh failure (with error hint) | ✅ | ✅ |
| Hide / reorder accounts | ✅ | ✅ (row right-click) |
| Low-quota notifications with threshold | ✅ | ✅ (Windows toast via tray) |
| Launch at login | ✅ | ✅ (HKCU Run key) |
| Resizable, size-remembering panel | ✅ | ✅ |
| Single instance, log file | – | ✅ |

## Install (Windows)

Download `QuotaTray.exe` from the **Releases** page (or the `QuotaTray-windows-x64`
artifact of the latest *Build Windows* workflow run) and run it. No installer;
no Python required.

First run opens **Settings** → **添加** a site: name, CLIProxyAPI address
(e.g. `http://127.0.0.1:8317`) and the management key, then **测试连接** → **OK** → **Save**.

- Settings file: `%APPDATA%\QuotaTray\config.json`
- Log file: `%APPDATA%\QuotaTray\quotatray.log` (tray menu → 打开日志目录)
- The management key lives in **Windows Credential Manager** (entry `QuotaTray`), not in the JSON.

> Windows SmartScreen may warn on first launch because the exe is unsigned —
> choose *More info → Run anyway*.

## Develop (macOS / Windows / Linux)

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt

python -m quotatray --demo           # UI with canned data, no server needed
python -m quotatray                  # real run
python -m pytest                     # offline tests (headless Qt)
QT_QPA_PLATFORM=offscreen python -m quotatray --smoke panel.png   # headless self-check + screenshot
```

The whole app runs on macOS too (Qt tray in the menu bar), which is how it is
developed; only launch-at-login is Windows-specific.

## Build the Windows exe

Cross-compiling is not possible; the exe is built on Windows:

- **CI (recommended):** every push to `main` runs
  [`.github/workflows/build-windows.yml`](.github/workflows/build-windows.yml) on
  `windows-latest`: unit tests → PyInstaller → launches the frozen exe in
  `--smoke` mode (renders the panel, round-trips Credential Manager) → uploads
  `QuotaTray.exe` + `smoke.png`. Pushing a `v*` tag also publishes a GitHub Release.
- **Locally on Windows:**
  ```powershell
  pip install -r requirements.txt pyinstaller
  pyinstaller --noconfirm --clean quotatray.spec
  .\dist\QuotaTray.exe
  ```

## Layout

```
quotatray/
├── core/               # platform-independent, UI-free
│   ├── fetcher.py          # QuotaFetcher — direct CLIProxyAPI management calls
│   ├── plan_labels.py      # Codex Pro 20x / Pro 5x mapping (aligned to QuotaMenu)
│   └── models.py           # typed views over the fetcher's dict payloads
├── config/
│   ├── settings.py         # JSON settings (sites, interval, alerts, hidden/order, panel size)
│   └── secrets.py          # management key via keyring (Credential Manager / Keychain)
├── system/startup.py   # launch at login (Windows Run key)
├── ui/                 # panel (frameless popup), rows, settings dialog, styles
├── viewmodel.py        # refresh/timer/alerts/hide/order state (UI-agnostic)
├── worker.py           # asyncio fetches on a background thread -> Qt signals
├── demo.py             # canned data for --demo / --smoke
└── app.py              # tray wiring + entry point
tests/                  # offline tests (core, settings, secrets, viewmodel, headless UI)
launcher.py             # PyInstaller entry
quotatray.spec          # PyInstaller config
```

`core/fetcher.py` is a near-verbatim copy of `QuotaDashboard/app/quota_fetcher.py`;
the only intentional change is applying `codex_plan_label()` to the Codex plan.
Keep it in sync when providers change upstream.

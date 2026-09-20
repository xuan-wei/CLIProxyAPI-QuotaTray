import json

from quotatray.config.settings import Settings, Site, normalize_url


def test_normalize_url():
    assert normalize_url("  127.0.0.1:8317/ ") == "http://127.0.0.1:8317"
    assert normalize_url("https://x.example/") == "https://x.example"
    assert normalize_url("") == ""


def test_defaults():
    s = Settings()
    assert s.refresh_interval_minutes == 5
    assert s.alert_threshold == 20
    assert s.current_site() is None
    assert s.panel_width == 380 and s.panel_height == 520


def test_roundtrip(tmp_path):
    path = tmp_path / "config.json"
    s = Settings(path=path)
    a = Site.create("Home", "http://a:1")
    b = Site.create("Work", "b:2")
    s.sites = [a, b]
    s.current_site_id = b.id
    s.refresh_interval_minutes = 7
    s.hidden_accounts = ["x.json"]
    s.account_order = ["y.json", "x.json"]
    s.save()

    loaded = Settings.load(path)
    assert [x.name for x in loaded.sites] == ["Home", "Work"]
    assert loaded.sites[1].url == "http://b:2"
    assert loaded.current_site().id == b.id
    assert loaded.refresh_interval_minutes == 7
    assert loaded.hidden_accounts == ["x.json"]
    assert loaded.account_order == ["y.json", "x.json"]
    assert loaded.path == path


def test_current_site_falls_back_to_first():
    s = Settings()
    a = Site.create("A", "http://a")
    s.sites = [a]
    s.current_site_id = "does-not-exist"
    assert s.current_site() is a


def test_remove_site_fixes_current():
    s = Settings()
    a, b = Site.create("A", "http://a"), Site.create("B", "http://b")
    s.sites = [a, b]
    s.current_site_id = a.id
    s.fallback_keys[a.id] = "k"
    s.remove_site(a.id)
    assert s.current_site_id == b.id
    assert a.id not in s.fallback_keys


def test_load_clamps_and_survives_garbage(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"refresh_interval_minutes": 99999, "alert_threshold": -5, "panel_width": "abc", "sites": "nope"}))
    s = Settings.load(path)
    assert s.refresh_interval_minutes == 1440  # clamped high
    assert s.alert_threshold == 1  # clamped low
    assert s.panel_width == 380  # unparsable -> default
    assert s.sites == []

    path.write_text("{not json")
    s = Settings.load(path)
    assert s.sites == []  # defaults, no crash

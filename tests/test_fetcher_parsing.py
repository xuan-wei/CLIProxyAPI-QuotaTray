"""Offline parsing tests for QuotaFetcher.

The fetcher's only I/O goes through three small async methods
(``_get_auth_files``, ``_api_call``, ``_download_auth_file_text``). We monkeypatch
those on an instance to feed canned CLIProxyAPI responses, then exercise the real
parsing / mapping / caching logic end-to-end without any network.
"""

import asyncio

from quotatray.core.fetcher import (
    CLAUDE_PROFILE_URL,
    CLAUDE_USAGE_URL,
    CODEX_USAGE_URL,
    QuotaFetcher,
)


def _run(coro):
    return asyncio.run(coro)


def _fetcher(files, responses, download_text=None):
    f = QuotaFetcher(base_url="http://example.invalid", management_key="k", cache_ttl=300)

    async def fake_get_auth_files(client):
        return files

    async def fake_api_call(client, auth_index, method, url, headers, data=None):
        return responses[url]

    async def fake_download(client, name):
        return download_text

    f._get_auth_files = fake_get_auth_files
    f._api_call = fake_api_call
    f._download_auth_file_text = fake_download
    return f


def test_codex_parsing_and_plan_label_mapping():
    files = [{"name": "codex-alice", "auth_index": "0"}]
    body = {
        "plan_type": "pro",
        "rate_limit": {
            "primary_window": {
                "used_percent": 30,
                "limit_window_seconds": 18000,
                "reset_after_seconds": 3600,
            },
            "secondary_window": {"used_percent": 80, "limit_window_seconds": 604800},
        },
    }
    f = _fetcher(files, {CODEX_USAGE_URL: {"status_code": 200, "body": body}})

    quotas = _run(f.fetch_all())["quotas"]
    assert len(quotas) == 1
    item = quotas[0]

    assert item["provider"] == "codex"
    assert item["plan"] == "Pro 20x"  # raw "pro" -> mapped label

    windows = {w["label"]: w for w in item["windows"]}
    assert windows["5小时窗口"]["remaining_percent"] == 70
    assert windows["7天窗口"]["remaining_percent"] == 20


def test_claude_plan_is_not_run_through_codex_mapping():
    """Regression guard: Claude's computed 'Pro' must not become 'Pro 20x'."""
    files = [{"name": "claude-carol", "auth_index": "2"}]
    responses = {
        CLAUDE_USAGE_URL: {"status_code": 200, "body": {"five_hour": {"utilization": 40}}},
        CLAUDE_PROFILE_URL: {
            "status_code": 200,
            "body": {"account": {"has_claude_pro": True, "has_claude_max": False}},
        },
    }
    f = _fetcher(files, responses)

    item = _run(f.fetch_all())["quotas"][0]
    assert item["provider"] == "claude"
    assert item["plan"] == "Pro"  # NOT "Pro 20x"

    window = item["windows"][0]
    assert window["label"] == "5小时窗口"
    assert window["remaining_percent"] == 60.0


def test_disabled_account_is_skipped():
    files = [{"name": "codex-bob", "auth_index": "1", "disabled": True}]
    f = _fetcher(files, {})
    assert _run(f.fetch_all())["quotas"] == []


def test_error_result_when_api_call_raises():
    files = [{"name": "codex-dan", "auth_index": "3"}]
    f = QuotaFetcher(base_url="http://example.invalid", management_key="k")

    async def fake_get_auth_files(client):
        return files

    async def fake_api_call(client, *args, **kwargs):
        raise RuntimeError("boom")

    f._get_auth_files = fake_get_auth_files
    f._api_call = fake_api_call

    item = _run(f.fetch_all())["quotas"][0]
    assert item["status"] == "error"
    assert "boom" in item["error"]

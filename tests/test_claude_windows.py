"""Synthetic, offline Claude parser contract; mirrored in QuotaDashboard tests."""

import asyncio
import copy
import json
import unittest
from unittest.mock import AsyncMock

from quotatray.core.fetcher import (
    CLAUDE_PROFILE_URL,
    CLAUDE_USAGE_URL,
    QuotaFetcher,
    parse_claude_windows,
)


def fable(percent=25, **overrides):
    limit = {
        "kind": "weekly_scoped",
        "scope": {"model": {"display_name": "Fable 5"}},
        "percent": percent,
    }
    limit.update(overrides)
    return limit


class ClaudeWindowsParserTests(unittest.TestCase):
    def test_names_are_trimmed_case_insensitive_and_exact(self):
        for name in ("Fable", "Fable 5", " fAbLe ", "\tFABLE 5\n"):
            with self.subTest(name=name):
                rows = parse_claude_windows({"limits": [fable(
                    kind=" WEEKLY_SCOPED ", scope={"model": {"display_name": name}},
                )]})
                self.assertEqual(rows, [{
                    "id": "seven-day-fable", "label": "Fable 5 周限额",
                    "used_percent": 25, "remaining_percent": 75, "reset_at": None,
                }])
        for name in ("Fable 5.1", "Fable Preview", "Fable5", "Fable  5", "Sonnet", "", None, 5, []):
            with self.subTest(name=name):
                self.assertEqual(parse_claude_windows({"limits": [fable(
                    scope={"model": {"display_name": name}},
                )]}), [])

    def test_strict_active_true_wins_and_duplicates_are_removed(self):
        rows = parse_claude_windows({"limits": [
            fable(10, is_active=1), fable(20, is_active="true"),
            fable(30, is_active=True), fable(40, is_active=True),
        ]})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["used_percent"], 30)

    def test_without_strict_true_first_valid_candidate_wins(self):
        for active in (False, None, 0, 1, "true", "false", [], {}):
            with self.subTest(active=active):
                rows = parse_claude_windows({"limits": [fable(10), fable(20, is_active=active)]})
                self.assertEqual(rows[0]["used_percent"], 10)

    def test_invalid_active_candidates_cannot_override_valid_inactive(self):
        for percent in (None, True, False, "50", [], {}, float("nan"), float("inf"), -float("inf")):
            with self.subTest(percent=percent):
                rows = parse_claude_windows({"limits": [
                    fable(percent, is_active=True), fable(12, is_active=False),
                ]})
                self.assertEqual(rows[0]["used_percent"], 12)
                self.assertEqual(parse_claude_windows({"limits": [fable(percent)]}), [])
        missing = fable(is_active=True)
        del missing["percent"]
        self.assertEqual(parse_claude_windows({"limits": [missing]}), [])

    def test_malformed_json_shapes_are_safe(self):
        for body in (None, [], "bad", 3, True, {}):
            with self.subTest(body=body):
                self.assertEqual(parse_claude_windows(body), [])
        for limits in (None, {}, "bad", 0, False):
            self.assertEqual(parse_claude_windows({"limits": limits}), [])
        invalid = [None, [], "bad", 1, False, {}]
        for scope in (None, [], "bad", 1, {"model": None}, {"model": []}, {"model": "bad"}, {}):
            invalid.append(fable(scope=scope))
        for kind in (None, [], 1, "daily", "weekly", "weekly_scoped_other"):
            invalid.append(fable(kind=kind))
        self.assertEqual(parse_claude_windows({"limits": invalid}), [])
        self.assertEqual(parse_claude_windows({"limits": invalid + [fable(0)]})[0]["used_percent"], 0)

    def test_zero_rounding_and_remaining_clamp_preserve_used_percent(self):
        for percent, used, remaining in ((0, 0, 100), (12.34, 12.3, 87.7), (-10, -10, 100), (125, 125, 0)):
            with self.subTest(percent=percent):
                row = parse_claude_windows({"limits": [fable(percent)]})[0]
                self.assertEqual(row["used_percent"], used)
                self.assertEqual(row["remaining_percent"], remaining)
                self.assertIsNone(row["reset_at"])

    def test_reset_formatting_and_malformed_reset(self):
        for reset, expected in ((" 2027-01-01T00:00:00Z ", "2027-01-01T00:00:00Z"),
                                (1700000000, "2023-11-14 22:13:20 UTC"),
                                (None, None), ({}, None), ([], None), (float("inf"), None)):
            with self.subTest(reset=reset):
                row = parse_claude_windows({"limits": [fable(resets_at=reset)]})[0]
                self.assertEqual(row["reset_at"], expected)

    def test_legacy_fallback_accepts_finite_utilization_and_null_dollars(self):
        for utilization in (0, 40, 12.34, "40"):
            body = {"iguana_necktie": {
                "utilization": utilization, "resets_at": "legacy-reset",
                "limit_dollars": None, "used_dollars": None, "remaining_dollars": None,
            }}
            row = parse_claude_windows(body)[0]
            self.assertEqual(row["id"], "seven-day-fable")
            self.assertEqual(row["label"], "Fable 5 周限额")
            self.assertEqual(row["used_percent"], round(float(utilization), 1))
            self.assertEqual(row["reset_at"], "legacy-reset")
        for legacy in (None, [], "bad", {}, {"utilization": True}, {"utilization": "bad"},
                       {"utilization": float("inf")}, {"utilization": float("nan")}):
            self.assertEqual(parse_claude_windows({"iguana_necktie": legacy}), [])

    def test_new_valid_fable_wins_legacy_and_invalid_new_allows_fallback(self):
        body = {"iguana_necktie": {"utilization": 40}, "limits": [fable(0)]}
        self.assertEqual(len(parse_claude_windows(body)), 1)
        self.assertEqual(parse_claude_windows(body)[0]["used_percent"], 0)
        for invalid in (None, {}, [fable("20")], [fable(kind="daily")]):
            body["limits"] = invalid
            self.assertEqual(parse_claude_windows(body)[0]["used_percent"], 40)

    def test_any_nonnull_dollar_field_preserves_iguana_label(self):
        for key in ("limit_dollars", "used_dollars", "remaining_dollars"):
            for value in (0, 10, False, "bad", [], {}):
                with self.subTest(key=key, value=value):
                    body = {"iguana_necktie": {"utilization": 40, key: value}}
                    rows = parse_claude_windows(body)
                    self.assertEqual([row["label"] for row in rows], ["Iguana Necktie"])
                    body["limits"] = [fable(10)]
                    rows = parse_claude_windows(body)
                    self.assertEqual([row["label"] for row in rows], ["Iguana Necktie", "Fable 5 周限额"])
                    self.assertEqual(rows[0]["used_percent"], 40)
        self.assertEqual(parse_claude_windows({"iguana_necktie": {"limit_dollars": 100}}), [])

    def test_traditional_windows_order_and_payload_not_modified(self):
        keys = ["five_hour", "seven_day", "seven_day_oauth_apps", "seven_day_opus", "seven_day_sonnet", "seven_day_cowork"]
        labels = ["5小时窗口", "7天窗口", "7天 OAuth Apps", "7天 Opus", "7天 Sonnet", "7天 Cowork"]
        body = {key: {"utilization": "20", "resets_at": "reset"} for key in keys}
        body["limits"] = [fable()]
        before = copy.deepcopy(body)
        rows = parse_claude_windows(body)
        self.assertEqual([row["label"] for row in rows], labels + ["Fable 5 周限额"])
        self.assertTrue(all(row["remaining_percent"] == 80 for row in rows[:-1]))
        self.assertEqual(body, before)

    def test_fetcher_uses_parser_and_preserves_profile_extra(self):
        usage = {"limits": [fable()], "extra_usage": {
            "is_enabled": True, "used_credits": 123, "monthly_limit": 1000,
        }}
        fetcher = QuotaFetcher("http://example.invalid", "synthetic-key")

        async def fake_api_call(client, auth_index, method, url, headers, data=None):
            if url == CLAUDE_USAGE_URL:
                return {"status_code": 200, "body": json.dumps(usage)}
            self.assertEqual(url, CLAUDE_PROFILE_URL)
            return {"status_code": 200, "body": {"account": {"has_claude_pro": True}}}

        fetcher._api_call = AsyncMock(side_effect=fake_api_call)
        result = asyncio.run(fetcher._fetch_claude_quota(None, {"name": "synthetic", "auth_index": "0"}))
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["plan"], "Pro")
        self.assertEqual(result["windows"], parse_claude_windows(usage))
        self.assertEqual(result["extra"], {"label": "额外用量", "used": "$1.23", "limit": "$10.00"})
        self.assertEqual(fetcher._api_call.await_count, 2)


if __name__ == "__main__":
    unittest.main()

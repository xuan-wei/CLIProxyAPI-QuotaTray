"""Synthetic, offline Antigravity summary/parser and management endpoint tests."""

import copy
import json
import unittest
from unittest.mock import AsyncMock

import httpx

from quotatray.core.antigravity import (
    has_gemini, merge_windows, parse_plan, parse_windows, project_id, unwrap_body,
)
from quotatray.core.fetcher import (
    ANTIGRAVITY_CODE_ASSIST_URL, ANTIGRAVITY_QUOTA_URLS, QuotaFetcher,
)


def bucket(bucket_id="gemini-five-hour", window="5h", fraction=1, **extra):
    return {"bucketId": bucket_id, "window": window, "remainingFraction": fraction, **extra}


def group(name="Gemini Models", buckets=None):
    return {"displayName": name, "buckets": [bucket()] if buckets is None else buckets}


def summary(*groups):
    return {"groups": list(groups)}


def parse(*groups, account="synthetic"):
    return parse_windows(summary(*groups), account)


class AntigravityParserTests(unittest.TestCase):
    def test_two_groups_independent_windows_and_order(self):
        rows = parse(
            group("Claude and GPT models", [bucket("claude-weekly", "weekly"), bucket("claude-five-hour")]),
            group(buckets=[bucket("gemini-weekly", "weekly", 0.92), bucket(fraction=0.7)]),
        )
        self.assertEqual([r["group"] for r in rows], ["Gemini 模型"] * 2 + ["Claude 和 GPT 模型"] * 2)
        self.assertEqual([r["label"] for r in rows], ["5小时限额", "周限额"] * 2)
        self.assertEqual([r["remaining_percent"] for r in rows], [70, 92, 100, 100])
        self.assertEqual([r["shows_quota_available"] for r in rows], [False, False, True, True])
        self.assertEqual(len({r["id"] for r in rows}), 4)
        self.assertEqual(rows[0]["id"], "synthetic:antigravity:gemini-models:gemini-five-hour")
        self.assertTrue(has_gemini(rows))

    def test_snake_case_and_reset(self):
        rows = parse({"display_name": "Gemini Models", "buckets": [{
            "bucket_id": "gemini-five-hour", "window": "five_hour",
            "remaining_fraction": "70%", "reset_time": " 2027-01-01T10:00:00Z ",
        }]})
        self.assertEqual(rows[0]["remaining_percent"], 70)
        self.assertEqual(rows[0]["reset_at"], "2027-01-01T10:00:00Z")

    def test_finite_fraction_representations_and_clamp(self):
        for value, expected in ((0, 0), (1, 100), (0.92, 92), ("0.7", 70), (" 70 % ", 70),
                                ("1e-1", 10), (-0.1, 0), (1.1, 100), ("150%", 100),
                                ("-20%", 0), (0.12345, 12.3), (0.1235, 12.4)):
            with self.subTest(value=value):
                row = parse(group(buckets=[bucket(fraction=value)]))[0]
                self.assertEqual(row["remaining_percent"], expected)
                self.assertEqual(row["used_percent"], round(100 - expected, 1))
                self.assertIsInstance(row["shows_quota_available"], bool)
                json.dumps(row, allow_nan=False)

    def test_invalid_fractions_are_skipped(self):
        for value in (None, True, False, "", "abc", "nan", "inf", "nan%", "inf%", [], {},
                      float("nan"), float("inf"), -float("inf"), 10 ** 400):
            with self.subTest(value=value):
                self.assertEqual(parse(group(buckets=[bucket(fraction=value)])), [])

    def test_missing_fraction_or_reset_only_never_invents_quota(self):
        self.assertEqual(parse(group(buckets=[{"bucketId": "gemini-weekly", "resetTime": "reset"}])), [])
        rows = parse(group(buckets=[bucket(fraction=-0.1)]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["remaining_percent"], 0)
        self.assertFalse(rows[0]["shows_quota_available"])
        self.assertIsNone(rows[0]["reset_at"])

    def test_malformed_shapes(self):
        for body in (None, [], "bad", True, 1, {}, {"groups": {}}, {"groups": "bad"}, {"models": {}}):
            self.assertEqual(parse_windows(body, "synthetic"), [])
        self.assertEqual(parse(None, [], "bad", 1, {"buckets": "bad"}, group(buckets=[None, [], "bad"])), [])

    def test_window_field_overrides_bucket_id_and_display_name(self):
        row = parse(group(buckets=[bucket("gemini-weekly", "5h", displayName="Wrong")]))[0]
        self.assertEqual(row["label"], "5小时限额")
        row = parse(group(buckets=[bucket("gemini-five-hour", "experimental", displayName="Future")]))[0]
        self.assertEqual(row["label"], "Future")
        row = parse(group(buckets=[bucket("gemini-weekly", "experimental")]))[0]
        self.assertEqual(row["label"], "experimental")

    def test_missing_window_uses_bucket_id(self):
        for bucket_id, expected in (("gemini-five-hour", "5小时限额"), ("gemini-weekly", "周限额"),
                                    ("future-daily", "日限额"), ("future-month", "月限额"),
                                    ("opaque", "opaque")):
            value = bucket(bucket_id)
            del value["window"]
            self.assertEqual(parse(group(buckets=[value]))[0]["label"], expected)

    def test_unknown_groups_and_duplicate_buckets(self):
        rows = parse(group("Future Models", [bucket("opaque", "experimental", 0.5), bucket("opaque", "weekly", 0.1)]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["group"], "Future Models")
        self.assertEqual(rows[0]["label"], "experimental")
        self.assertEqual(rows[0]["remaining_percent"], 50)

    def test_missing_group_name_uses_position(self):
        rows = parse({"buckets": [bucket("one")]}, {"displayName": " ", "buckets": [bucket("two")]})
        self.assertEqual([r["group"] for r in rows], ["Quota Group 1", "Quota Group 2"])
        self.assertIn(":quota-group-1:", rows[0]["id"])

    def test_missing_bucket_ids_have_stable_text_or_position_fallback(self):
        first = {"window": "weekly", "remainingFraction": 0.7}
        second = {"displayName": "Future Limit", "remainingFraction": 0.5}
        rows = parse(group(buckets=[first, second, {"remainingFraction": 0.2}]))
        self.assertEqual([r["id"].rsplit(":", 1)[-1] for r in rows], ["weekly", "future-limit", "bucket-3"])
        reordered = parse(group(buckets=[second, first]))
        self.assertEqual(len(merge_windows(rows, reordered)), 3)

    def test_merge_first_value_wins_and_keeps_group_rows_together(self):
        first = parse(group("Claude and GPT models", [bucket("claude-weekly", "weekly", 0.5, resetTime="first")]))
        second = parse(group(buckets=[bucket("gemini-weekly", "weekly", 0.92)]),
                       group("Claude and GPT models", [bucket("claude-weekly", "weekly", 0.1, resetTime="second"),
                                                       bucket("claude-five-hour", "5h", 0.7)]))
        rows = merge_windows(first, second)
        self.assertFalse(has_gemini(first))
        self.assertEqual([r["remaining_percent"] for r in rows], [92, 70, 50])
        self.assertEqual(rows[-1]["reset_at"], "first")

    def test_weekly_zero_suppresses_full_five_hour_after_merge_without_mutation(self):
        first = parse(group("Claude and GPT models", [bucket("claude-five-hour")]))
        second = parse(group("Claude and GPT models", [bucket("claude-weekly", "weekly", 0)]))
        before = copy.deepcopy((first, second))
        rows = merge_windows(first, second)
        self.assertEqual([r["remaining_percent"] for r in rows], [100, 0])
        self.assertFalse(rows[0]["shows_quota_available"])
        self.assertEqual((first, second), before)
        self.assertTrue(first[0]["shows_quota_available"])

    def test_weekly_suppression_is_group_and_account_scoped(self):
        rows = merge_windows(
            parse(group(buckets=[bucket("weekly", "weekly", 0)])),
            parse(group(buckets=[bucket()]), account="another") +
            parse(group("Claude and GPT models", [bucket("claude-five-hour")])),
        )
        self.assertEqual([r["shows_quota_available"] for r in rows if r["label"] == "5小时限额"], [True, True])

    def test_non_full_fraction_rounded_to_100_is_not_available(self):
        row = parse(group(buckets=[bucket(fraction=0.99999)]))[0]
        self.assertEqual(row["remaining_percent"], 100)
        self.assertFalse(row["shows_quota_available"])

    def test_has_gemini_by_bucket_and_empty(self):
        self.assertFalse(has_gemini([]))
        self.assertTrue(has_gemini(parse(group("Future", [bucket("Gemini-opaque")]))))
        self.assertFalse(has_gemini(parse(group("Future", [bucket("not-gemini")]))))

    def test_parser_does_not_mutate_body(self):
        body = summary(group(buckets=[bucket(), bucket("gemini-weekly", "weekly", 0)]))
        before = copy.deepcopy(body)
        parse_windows(body, "synthetic")
        self.assertEqual(body, before)


class AntigravityMetadataTests(unittest.TestCase):
    def test_paid_plan_preferred(self):
        self.assertEqual(parse_plan({"paidTier": {"id": "g1-ultra-lite-tier"},
                                     "currentTier": {"id": "free-tier"}}), "Ultra Lite")

    def test_known_plans_in_both_casings(self):
        for key in ("paidTier", "paid_tier", "currentTier", "current_tier"):
            for tier, label in (("free-tier", "Free"), ("g1-pro-tier", "Pro"),
                                ("g1-ultra-tier", "Ultra"), ("g1-ultra-lite-tier", "Ultra Lite")):
                self.assertEqual(parse_plan({key: {"id": tier, "name": "Misleading"}}), label)

    def test_plan_unknown_id_or_name_and_invalid_paid_fallback(self):
        self.assertEqual(parse_plan({"paid_tier": {"id": "new-tier", "name": " New Plan "}}), "New Plan")
        self.assertEqual(parse_plan({"currentTier": {"id": "new-tier"}}), "new-tier")
        for paid in ({}, None, [], "bad", {"name": "Missing ID"}, {"id": True}):
            self.assertEqual(parse_plan({"paidTier": paid, "currentTier": {"id": "free-tier"}}), "Free")
        self.assertEqual(parse_plan({"currentTier": {"name": "Custom"}}), "Custom")

    def test_missing_or_malformed_plans_are_not_guessed(self):
        for body in (None, [], "bad", {}, {"currentTier": []}, {"paidTier": {"name": "No ID"}}):
            self.assertIsNone(parse_plan(body))

    def test_project_sources_and_precedence(self):
        self.assertEqual(project_id({"project_id": " top ", "metadata": {"projectId": "nested"}}), "top")
        for container in ("metadata", "attributes", "installed", "web"):
            for key in ("project_id", "projectId", "gemini_virtual_project"):
                self.assertEqual(project_id({container: {key: " nested "}}), "nested")
        self.assertEqual(project_id({"metadata": {"projectId": "first"}, "attributes": {"project_id": "last"}}), "first")

    def test_invalid_projects(self):
        for body in (None, [], "bad", {}, {"project_id": True}, {"projectId": " "},
                     {"metadata": []}, {"attributes": {"projectId": 42}}):
            self.assertIsNone(project_id(body))
        self.assertEqual(project_id({"project_id": [], "projectId": "valid"}), "valid")

    def test_wrapped_dict_or_json_and_top_level_priority(self):
        body = summary(group())
        for wrapped in (body, json.dumps(body), {"body": body}, {"body": json.dumps(body)},
                        json.dumps({"body": json.dumps(body)})):
            self.assertEqual(unwrap_body(wrapped), body)
        for key in ("currentTier", "current_tier", "paidTier", "paid_tier"):
            direct = {key: {"id": "free-tier"}, "body": {"wrong": True}}
            self.assertEqual(unwrap_body(direct), direct)
        for value in (None, [], "bad", "[]", 1, {"body": "bad"}):
            self.assertIsInstance(unwrap_body(value), dict)


class AntigravityFetcherTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.file = {"name": "synthetic", "provider": "antigravity", "auth_index": "0",
                     "email": "synthetic@example.invalid", "metadata": {"projectId": "synthetic-project"}}
        self.downloads = []
        self.calls = []
        self.summaries = []
        self.download_body = {"installed": {"project_id": "synthetic-project"}}
        self.plan_reply = {"status_code": 200, "body": {"paidTier": {"id": "g1-ultra-lite-tier"}}}
        self.replies = [
            {"status_code": 200, "body": summary(group("Claude and GPT models", [bucket("claude-five-hour")]))},
            {"status_code": 503},
            {"status_code": 200, "body": {"body": json.dumps(summary(
                group("Claude and GPT models", [bucket("claude-five-hour", fraction=0.1), bucket("claude-weekly", "weekly", 0)]),
                group(buckets=[bucket("gemini-weekly", "weekly", 0.92)]),
            ))}},
        ]
        self.fetcher = QuotaFetcher("https://management.invalid", "synthetic-key")
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(self.handle))

    async def asyncTearDown(self):
        await self.client.aclose()

    def handle(self, request):
        self.assertEqual(request.headers["Authorization"], "Bearer synthetic-key")
        if request.url.path.endswith("/auth-files/download"):
            self.downloads.append(request.url.params["name"])
            return httpx.Response(200, json=self.download_body)
        self.assertEqual(request.url.path, "/v0/management/api-call")
        payload = json.loads(request.content)
        self.calls.append(payload)
        self.assertEqual(payload["authIndex"], "0")
        self.assertEqual(payload["method"], "POST")
        self.assertEqual(payload["header"], {
            "Authorization": "Bearer $TOKEN$", "Content-Type": "application/json",
            "User-Agent": "antigravity/hub/2.23.0 darwin/arm64",
        })
        data = json.loads(payload["data"])
        if payload["url"] == ANTIGRAVITY_CODE_ASSIST_URL:
            self.assertEqual(data, {"metadata": {"ideType": "ANTIGRAVITY"}})
            reply = self.plan_reply
        else:
            self.assertEqual(data, {"project": "synthetic-project"})
            self.assertEqual(payload["url"], ANTIGRAVITY_QUOTA_URLS[len(self.summaries)])
            self.summaries.append(payload["url"])
            reply = self.replies[len(self.summaries) - 1]
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(200, json=reply)

    async def fetch(self):
        return await self.fetcher._fetch_antigravity_quota(self.client, self.file)

    async def test_partial_hosts_merge_first_value_plan_and_weekly_suppression(self):
        result = await self.fetch()
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["provider"], "antigravity")
        self.assertEqual(result["account"], self.file["email"])
        self.assertEqual(result["plan"], "Ultra Lite")
        self.assertEqual([r["remaining_percent"] for r in result["windows"]], [92, 100, 0])
        self.assertFalse(result["windows"][1]["shows_quota_available"])
        self.assertEqual(self.summaries, ANTIGRAVITY_QUOTA_URLS)
        self.assertEqual(self.downloads, [])

    async def test_stops_on_first_gemini(self):
        self.replies[0] = {"status_code": 200, "bodyText": json.dumps(summary(group()))}
        result = await self.fetch()
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.summaries, ANTIGRAVITY_QUOTA_URLS[:1])
        self.assertEqual(len(result["windows"]), 1)

    async def test_empty_gemini_group_does_not_stop_fallback(self):
        self.replies[0] = {"status_code": 200, "body": summary(group(buckets=[]))}
        result = await self.fetch()
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(self.summaries), 3)

    async def test_download_fallback_and_subscription_http_failure(self):
        del self.file["metadata"]
        self.plan_reply = {"status_code": 503}
        result = await self.fetch()
        self.assertEqual(result["status"], "success")
        self.assertIsNone(result["plan"])
        self.assertEqual(self.downloads, ["synthetic"])
        self.assertTrue(result["windows"])

    async def test_plan_exception_does_not_hide_quota(self):
        self.plan_reply = httpx.ReadError("synthetic subscription failure")
        result = await self.fetch()
        self.assertEqual(result["status"], "success")
        self.assertIsNone(result["plan"])

    async def test_plan_malformed_or_missing_does_not_hide_quota(self):
        for body in ("bad", [], {}, {"paidTier": []}):
            self.summaries.clear()
            self.plan_reply = {"status_code": 200, "body": body}
            result = await self.fetch()
            self.assertEqual(result["status"], "success")
            self.assertIsNone(result["plan"])

    async def test_wrapped_current_plan(self):
        self.plan_reply = {"status_code": 200, "bodyText": json.dumps({"body": {
            "current_tier": {"id": "g1-pro-tier"},
        }})}
        self.assertEqual((await self.fetch())["plan"], "Pro")

    async def test_metadata_project_skips_download(self):
        for key in ("project_id", "projectId", "metadata", "attributes"):
            self.summaries.clear()
            self.file.pop("metadata", None)
            value = "synthetic-project" if key.startswith("project") else {"gemini_virtual_project": "synthetic-project"}
            self.file[key] = value
            self.assertEqual((await self.fetch())["status"], "success")
            self.file.pop(key)
        self.assertEqual(self.downloads, [])

    async def test_missing_project_makes_no_upstream_calls(self):
        del self.file["metadata"]
        for body in ({}, [], {"project_id": True}, {"project_id": " "}):
            self.download_body = body
            result = await self.fetch()
            self.assertEqual(result["status"], "error")
            self.assertEqual(result["error"], "Missing project ID")
            self.assertEqual(result["windows"], [])
        self.assertEqual(self.calls, [])

    async def test_download_failure_is_missing_project(self):
        del self.file["metadata"]
        self.fetcher._download_auth_file_text = AsyncMock(return_value=None)
        result = await self.fetch()
        self.assertEqual(result["error"], "Missing project ID")
        self.assertEqual(self.calls, [])

    async def test_all_summary_http_failures_are_error_not_empty_success(self):
        self.replies = [{"status_code": 503}] * 3
        result = await self.fetch()
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "HTTP 503")
        self.assertEqual(len(self.summaries), 3)

    async def test_empty_or_malformed_summaries_are_error(self):
        for body in ({}, {"groups": []}, {"models": {}}, "bad", [],
                     summary(group(buckets=[bucket(fraction=True)]))):
            self.summaries.clear()
            self.replies = [{"status_code": 200, "body": body}] * 3
            result = await self.fetch()
            self.assertEqual(result["status"], "error")
            self.assertEqual(result["error"], "Empty quota summary")

    async def test_summary_exception_falls_through_to_later_host(self):
        self.replies[0] = httpx.ReadError("synthetic quota failure")
        self.assertEqual((await self.fetch())["status"], "success")
        self.assertEqual(len(self.summaries), 3)

    async def test_partial_claude_quota_survives_later_failures_without_fabricating_gemini(self):
        self.replies[2] = httpx.ReadError("synthetic quota failure")
        result = await self.fetch()
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(result["windows"]), 1)
        self.assertEqual(result["windows"][0]["group"], "Claude 和 GPT 模型")
        self.assertEqual(len(self.summaries), 3)

    async def test_existing_cache_error_fallback_is_unchanged(self):
        first = await self.fetcher._fetch_one(self.client, self.file)
        self.summaries.clear()
        self.replies = [{"status_code": 503}] * 3
        again = await self.fetcher._fetch_one(self.client, self.file)
        self.assertIs(again, first)
        self.assertEqual(again["status"], "success")
        self.assertEqual(again["last_error"], "HTTP 503")
        self.assertEqual(again["name"], "synthetic")
        self.assertIn("fetched_at", again)


if __name__ == "__main__":
    unittest.main()

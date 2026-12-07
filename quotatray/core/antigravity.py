"""Pure parsing of Antigravity's grouped quota summaries and account metadata."""

import json
import math


def _text(body, *keys):
    for key in keys:
        value = body.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _dictionary(body, *keys):
    for key in keys:
        value = body.get(key)
        if isinstance(value, dict):
            return value
    return None


def unwrap_body(body):
    """Accept JSON text and the management API's optional nested body wrapper."""
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except (ValueError, TypeError):
            return {}
    if not isinstance(body, dict):
        return {}
    if any(key in body for key in (
        "groups", "paidTier", "paid_tier", "currentTier", "current_tier",
    )):
        return body
    nested = body.get("body")
    if isinstance(nested, str):
        try:
            nested = json.loads(nested)
        except (ValueError, TypeError):
            return body
    return nested if isinstance(nested, dict) else body


def project_id(body):
    if not isinstance(body, dict):
        return None
    value = _text(body, "project_id", "projectId")
    if value:
        return value
    for key in ("metadata", "attributes", "installed", "web"):
        container = body.get(key)
        if isinstance(container, dict):
            value = _text(container, "project_id", "projectId", "gemini_virtual_project")
            if value:
                return value
    return None


def parse_plan(body):
    if not isinstance(body, dict):
        return None
    paid = _dictionary(body, "paidTier", "paid_tier")
    current = _dictionary(body, "currentTier", "current_tier")
    tier = paid if paid is not None and _text(paid, "id") else current
    if tier is None:
        return None
    tier_id = _text(tier, "id")
    known = {
        "free-tier": "Free",
        "g1-pro-tier": "Pro",
        "g1-ultra-tier": "Ultra",
        "g1-ultra-lite-tier": "Ultra Lite",
    }
    return known.get(tier_id) or _text(tier, "name") or tier_id


def _stable_id(value):
    return "-".join("".join(char if char.isalnum() else " " for char in value.lower()).split())


def _window_label(value):
    key = _stable_id(value)
    for aliases, label in (
        (("5h", "five-hour"), "5小时限额"),
        (("weekly", "week"), "周限额"),
        (("daily", "day"), "日限额"),
        (("monthly", "month"), "月限额"),
    ):
        if any(key == alias or key.endswith("-" + alias) for alias in aliases):
            return label
    return None


def _fraction(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        if isinstance(value, str):
            value = value.strip()
            number = float(value[:-1].strip()) / 100 if value.endswith("%") else float(value)
        else:
            number = float(value)
    except (ValueError, OverflowError):
        return None
    return min(1.0, max(0.0, number)) if math.isfinite(number) else None


def parse_windows(body, account_name):
    if not isinstance(body, dict) or not isinstance(body.get("groups"), list):
        return []
    windows = []
    for group_index, group in enumerate(body["groups"]):
        if not isinstance(group, dict) or not isinstance(group.get("buckets"), list):
            continue
        name = _text(group, "displayName", "display_name") or f"Quota Group {group_index + 1}"
        group_id = _stable_id(name) or f"quota-group-{group_index + 1}"
        group_label = {
            "gemini-models": "Gemini 模型",
            "claude-and-gpt-models": "Claude 和 GPT 模型",
        }.get(group_id, name)
        for bucket_index, bucket in enumerate(group["buckets"]):
            if not isinstance(bucket, dict):
                continue
            fraction = _fraction(bucket.get("remainingFraction", bucket.get("remaining_fraction")))
            if fraction is None:
                continue
            window = _text(bucket, "window")
            presentation = _text(bucket, "displayName", "display_name", "description", "window")
            # Prefer semantic text to an array index so missing-ID buckets still
            # deduplicate across hosts whose bucket ordering differs.
            bucket_id = (_text(bucket, "bucketId", "bucket_id")
                         or _stable_id(window or presentation or "")
                         or f"bucket-{bucket_index + 1}")
            kind = _window_label(window) if window is not None else _window_label(bucket_id)
            remaining = math.floor(fraction * 1000 + 0.5) / 10
            windows.append({
                "id": f"{account_name}:antigravity:{group_id}:{bucket_id}",
                "group": group_label,
                "label": kind or presentation or bucket_id,
                "used_percent": round(100 - remaining, 1),
                "remaining_percent": remaining,
                "reset_at": _text(bucket, "resetTime", "reset_time"),
                "shows_quota_available": fraction == 1,
            })
    return merge_windows([], windows)


def _identity_parts(row):
    prefix, marker, tail = row["id"].rpartition(":antigravity:")
    if marker and ":" in tail:
        group, bucket = tail.split(":", 1)
        return prefix + marker + group, group, bucket
    return "group:" + row.get("group", row["id"]), "", row["id"].rsplit(":", 1)[-1]


def merge_windows(existing, incoming):
    """First ID wins; group/order rows and apply weekly exhaustion per account/group.

    Copy rows so suppression never mutates parsed responses or caller-owned data.
    """
    seen = set()
    groups = {}
    for row in existing + incoming:
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        key, group_id, _ = _identity_parts(row)
        groups.setdefault(key, (group_id, []))[1].append(dict(row))

    def group_rank(entry):
        group_id, rows = entry
        if group_id == "gemini-models" or rows[0].get("group") == "Gemini 模型":
            return 0
        if group_id == "claude-and-gpt-models" or rows[0].get("group") == "Claude 和 GPT 模型":
            return 1
        return 2

    result = []
    for _, rows in sorted(groups.values(), key=group_rank):
        exhausted = any(row["label"] == "周限额" and row["remaining_percent"] <= 0 for row in rows)
        for row in sorted(rows, key=lambda row: {"5小时限额": 0, "周限额": 1}.get(row["label"], 2)):
            if exhausted and row["label"] == "5小时限额":
                row["shows_quota_available"] = False
            result.append(row)
    return result


def has_gemini(windows):
    return any(
        _identity_parts(row)[1] == "gemini-models"
        or row.get("group") == "Gemini 模型"
        or _identity_parts(row)[2].lower().startswith("gemini")
        for row in windows
    )

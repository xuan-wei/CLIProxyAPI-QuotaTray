import pytest

pytest.importorskip("PySide6")

from quotatray.core.models import QuotaItem, QuotaWindow  # noqa: E402
from quotatray.viewmodel import QuotaViewModel  # noqa: E402


def _item(provider, account, name=None, windows=(), status="success"):
    return QuotaItem(
        provider=provider,
        account=account,
        name=name or f"{provider}-{account}.json",
        status=status,
        windows=[QuotaWindow(label=l, remaining_percent=r) for l, r in windows],
    )


def test_order_groups_by_provider_then_account_by_default():
    items = [
        _item("kimi", "z"),
        _item("codex", "b"),
        _item("claude", "y"),
        _item("codex", "a"),
    ]
    ordered = QuotaViewModel.order_items(items, order=[], hidden=[])
    assert [(i.provider, i.account) for i in ordered] == [
        ("claude", "y"),
        ("codex", "a"),
        ("codex", "b"),
        ("kimi", "z"),
    ]


def test_order_respects_user_order_then_appends_rest():
    items = [_item("codex", "a"), _item("codex", "b"), _item("claude", "c")]
    ordered = QuotaViewModel.order_items(items, order=["codex-b.json", "codex-a.json"], hidden=[])
    assert [i.account for i in ordered] == ["b", "a", "c"]


def test_hidden_are_filtered():
    items = [_item("codex", "a"), _item("codex", "b")]
    ordered = QuotaViewModel.order_items(items, order=[], hidden=["codex-a.json"])
    assert [i.account for i in ordered] == ["b"]


def test_alerts_fire_once_and_rearm_after_recovery():
    low = _item("codex", "a", windows=[("5小时窗口", 10), ("7天窗口", 90)])
    new, active = QuotaViewModel.compute_alerts([low], threshold=20, already=set())
    assert len(new) == 1
    title, body = new[0]
    assert "Codex" in title and "a" in title
    assert "5小时窗口" in body and "10%" in body
    assert active == {"codex-a.json|5小时窗口"}

    # Same state again -> no duplicate notification.
    new2, active2 = QuotaViewModel.compute_alerts([low], threshold=20, already=active)
    assert new2 == [] and active2 == active

    # Recovered -> key disappears from active, so a later drop alerts again.
    ok = _item("codex", "a", windows=[("5小时窗口", 50)])
    new3, active3 = QuotaViewModel.compute_alerts([ok], threshold=20, already=active2)
    assert new3 == [] and active3 == set()
    new4, _ = QuotaViewModel.compute_alerts([low], threshold=20, already=active3)
    assert len(new4) == 1


def test_alerts_skip_errors_and_unknown():
    err = _item("claude", "e", status="error")
    unknown = _item("kimi", "u", windows=[("x", None)])
    new, active = QuotaViewModel.compute_alerts([err, unknown], threshold=50, already=set())
    assert new == [] and active == set()


def test_item_key_and_min_remaining():
    it = _item("codex", "a", windows=[("w1", 40), ("w2", 15)])
    assert it.key == "codex-a.json"
    assert it.min_remaining == 15
    assert QuotaItem(provider="codex", account="only").key == "only"

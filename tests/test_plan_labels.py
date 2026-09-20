from quotatray.core.plan_labels import codex_plan_label


def test_pro_maps_to_20x():
    assert codex_plan_label("pro") == "Pro 20x"
    assert codex_plan_label("PRO") == "Pro 20x"
    assert codex_plan_label("  Pro  ") == "Pro 20x"


def test_prolite_variants_map_to_5x():
    for value in ("prolite", "pro-lite", "pro_lite", "ProLite", "PRO_LITE"):
        assert codex_plan_label(value) == "Pro 5x"


def test_known_passthrough_labels():
    assert codex_plan_label("plus") == "Plus"
    assert codex_plan_label("team") == "Team"
    assert codex_plan_label("free") == "Free"


def test_unknown_returns_raw_unchanged():
    assert codex_plan_label("business") == "business"
    assert codex_plan_label("Enterprise") == "Enterprise"


def test_none_and_empty_return_raw():
    assert codex_plan_label(None) is None
    assert codex_plan_label("") == ""
    assert codex_plan_label("   ") == "   "
    # non-string, non-None passes through untouched
    assert codex_plan_label(123) == 123

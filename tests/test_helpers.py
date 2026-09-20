from quotatray.core.fetcher import (
    _format_reset_time,
    _format_unix_seconds,
    _num,
    _parse_json_or_obj,
)


def test_num_accepts_numbers_and_numeric_strings():
    assert _num(5) == 5
    assert _num(5.5) == 5.5
    assert _num("10") == 10
    assert _num("10.5") == 10.5


def test_num_rejects_junk():
    assert _num("") is None
    assert _num(None) is None
    assert _num("abc") is None
    assert _num(float("nan")) is None


def test_parse_json_or_obj():
    assert _parse_json_or_obj('{"a": 1}') == {"a": 1}
    assert _parse_json_or_obj({"a": 1}) == {"a": 1}
    assert _parse_json_or_obj("not json") is None
    assert _parse_json_or_obj("") is None
    assert _parse_json_or_obj(None) is None


def test_format_unix_seconds():
    # 2021-01-01 00:00:00 UTC
    assert _format_unix_seconds(1609459200) == "2021-01-01 00:00:00 UTC"
    assert _format_unix_seconds(0) is None
    assert _format_unix_seconds(None) is None


def test_format_reset_time_handles_seconds_ms_and_strings():
    # seconds path (< 1e12) is multiplied by 1000 internally
    assert _format_reset_time(1609459200) == "2021-01-01 00:00:00 UTC"
    # milliseconds path (>= 1e12)
    assert _format_reset_time(1609459200000) == "2021-01-01 00:00:00 UTC"
    # arbitrary string passes through
    assert _format_reset_time("later today") == "later today"
    assert _format_reset_time(None) is None

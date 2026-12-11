"""v0.8.3：把行动项的相对时间说法，按会议时间换算成年月日。"""

from app.services.dates import parse_date, resolve_due_date


def test_parse_meeting_date():
    assert parse_date("2026-12-11 14:00").isoformat() == "2026-12-11"
    assert parse_date("2026 年 12 月 1 日 15:00").isoformat() == "2026-12-01"
    assert parse_date("12月11日").month == 12
    assert parse_date("随便写写") is None
    assert parse_date("") is None


def test_weekday_with_time():
    # 2026-12-01 是周二，本周四 = 12-03
    assert resolve_due_date("周四晚上八点前", "2026-12-01 15:00") == "2026-12-03 20:00"
    # 2026-12-11 是周五，下一个周四 = 12-17
    assert resolve_due_date("周四晚上八点前", "2026-12-11 14:00") == "2026-12-17 20:00"


def test_next_week():
    # 12-01 的下周三 = 12-09
    assert resolve_due_date("下周三之前", "2026-12-01 15:00") == "2026-12-09"
    # 12-11（周五）的下周三 = 12-16
    assert resolve_due_date("下周三之前", "2026-12-11 14:00") == "2026-12-16"


def test_absolute_and_relative_days():
    assert resolve_due_date("12月17日", "2026-12-01") == "2026-12-17"
    assert resolve_due_date("2026-12-17", "2026-12-01") == "2026-12-17"
    assert resolve_due_date("明天上午十点", "2026-12-01") == "2026-12-02 10:00"
    assert resolve_due_date("月底", "2026-12-01") == "2026-12-31"


def test_unknown_returns_none():
    assert resolve_due_date(None, "2026-12-01") is None
    assert resolve_due_date("尽快", "2026-12-01") is None
    assert resolve_due_date("八点前", "2026-12-01") is None

"""把「周四晚上八点前」「下周三之前」这类相对说法，结合会议时间换算成具体的年月日。

只做纪要场景够用的那几类（星期、今天/明天、月底、12月17日这种），
认不出来就返回 None——宁可显示原文，也不编一个日期。
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

_CN_DIGIT = {
    "零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
_WEEK = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6, "七": 6}


def _cn_num(raw: str) -> int | None:
    s = raw.strip()
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if "十" in s:
        a, _, b = s.partition("十")
        return (_CN_DIGIT.get(a, 0) or 1) * 10 + (_CN_DIGIT.get(b, 0) if b else 0)
    return _CN_DIGIT.get(s)


def parse_date(text: str | None) -> date | None:
    """从「2026-12-11 14:00」「2026 年 12 月 1 日」「12月11日」里取日期。"""
    if not text:
        return None
    s = str(text)
    m = re.search(r"(20\d{2})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]", s)
    if m:
        try:
            return date(date.today().year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


def _weekday_of(text: str) -> int | None:
    m = re.search(r"(?:周|星期|礼拜)([一二三四五六日天七])", text)
    return _WEEK.get(m.group(1)) if m else None


def _clock(text: str) -> str | None:
    m = re.search(
        r"(凌晨|早上|上午|中午|下午|傍晚|晚上|夜里)?\s*"
        r"(\d{1,2}|[零一二两三四五六七八九十]{1,3})\s*[点时]"
        r"\s*(半|\d{1,2}\s*分?)?",
        text,
    )
    if not m:
        return None
    hour = _cn_num(m.group(2))
    if hour is None:
        return None
    minute = 0
    if m.group(3):
        minute = 30 if m.group(3) == "半" else int(re.sub(r"\D", "", m.group(3)) or 0)
    period = m.group(1) or ""
    if period in ("下午", "傍晚", "晚上", "夜里") and hour < 12:
        hour += 12
    elif period == "中午" and hour < 11:
        hour += 12
    elif period == "凌晨" and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def _monday(base: date) -> date:
    return base - timedelta(days=base.weekday())


def _date_of(text: str, base: date) -> date | None:
    explicit = parse_date(text)
    if explicit:
        year = base.year
        # 「12月17日」这种没写年份的，如果已经过了，按明年算（跨年截止）
        if re.search(r"\d{1,2}\s*月\s*\d{1,2}\s*[日号]", text) and not re.search(r"20\d{2}", text):
            if (explicit.month, explicit.day) < (base.month, base.day):
                year += 1
        try:
            return explicit.replace(year=year)
        except ValueError:
            return None

    wd = _weekday_of(text)
    if wd is not None:
        if re.search(r"下(?:个)?(?:周|星期|礼拜)", text):
            return _monday(base) + timedelta(days=7 + wd)
        if re.search(r"(?:本|这)(?:个)?(?:周|星期|礼拜)", text):
            d = _monday(base) + timedelta(days=wd)
            return d if d >= base else d + timedelta(days=7)
        if re.search(r"上(?:个)?(?:周|星期|礼拜)", text):
            return _monday(base) + timedelta(days=wd - 7)
        delta = (wd - base.weekday()) % 7
        return base + timedelta(days=delta)

    for word, days in (("大后天", 3), ("后天", 2), ("明天", 1), ("今天", 0), ("当天", 0), ("次日", 1)):
        if word in text:
            return base + timedelta(days=days)

    if "下月" in text or "下个月" in text:
        y, m = (base.year + 1, 1) if base.month == 12 else (base.year, base.month + 1)
        return date(y, m, 1)
    if "月底" in text or "月末" in text:
        return date(base.year, base.month, calendar.monthrange(base.year, base.month)[1])
    if re.search(r"下(?:个)?(?:周|星期|礼拜)", text):
        return _monday(base) + timedelta(days=7)
    return None


def resolve_due_date(text: str | None, meeting_text: str | None) -> str | None:
    """返回「2026-12-17」或「2026-12-17 20:00」；算不出来返回 None。"""
    if not text:
        return None
    s = str(text).strip()
    if not s:
        return None
    base = parse_date(meeting_text) or date.today()
    d = _date_of(s, base)
    if d is None:
        return None
    clock = _clock(s)
    return f"{d.isoformat()} {clock}" if clock else d.isoformat()

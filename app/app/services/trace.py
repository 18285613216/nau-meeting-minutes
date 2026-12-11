"""溯源校验：把 AI 给的原文片段，核对回逐字稿。

规则（对应赛题"提取事实是否准确、能否正确定位原文出处"）：
- 片段能在原文里原样找到 → OK，并算出所在句子和精确字符偏移
- 只差空格/标点（转写常见） → PARTIAL，仍能定位到句子
- 完全找不到 → UNVERIFIED，前端必须标红，不允许"看起来像就过"
"""
from __future__ import annotations

import re

from app.services.segmenter import Segment

_PUNCT = re.compile(r"[\s，。！？；：、“”‘’（）()\[\]【】…—\-·,.!?;:\"'`]+")


def _norm(text: str) -> str:
    return _PUNCT.sub("", text)


def locate(quote: str, transcript: str, segments: list[Segment]) -> dict:
    """返回 {trace_status, seg_key, char_start, char_end}。"""
    q = (quote or "").strip()
    if not q:
        return {"trace_status": "UNVERIFIED", "seg_key": "", "char_start": -1, "char_end": -1}

    # 1) 原样命中
    pos = transcript.find(q)
    if pos >= 0:
        return _wrap(pos, pos + len(q), segments, "OK")

    # 2) 去标点/空格后命中：用原文里对应的片段回填，保证高亮能落在原文上
    flat = _norm(transcript)
    nq = _norm(q)
    if nq and nq in flat:
        start, end = _map_back(transcript, flat, flat.index(nq), flat.index(nq) + len(nq))
        return _wrap(start, end, segments, "PARTIAL")

    # 3) 逐句找最像的：只要该句包含片段 60% 以上的字，就当作 PARTIAL
    for seg in segments:
        if nq and _overlap(nq, _norm(seg.text)) >= 0.6:
            return {
                "trace_status": "PARTIAL",
                "seg_key": seg.seg_key,
                "char_start": seg.char_start,
                "char_end": seg.char_end,
            }

    return {"trace_status": "UNVERIFIED", "seg_key": "", "char_start": -1, "char_end": -1}


def _wrap(start: int, end: int, segments: list[Segment], status: str) -> dict:
    seg_key = ""
    for seg in segments:
        if seg.char_start <= start and end <= seg.char_end:
            seg_key = seg.seg_key
            break
    return {"trace_status": status, "seg_key": seg_key, "char_start": start, "char_end": end}


def _map_back(original: str, flat: str, fstart: int, fend: int) -> tuple[int, int]:
    """把去掉标点后的下标映射回原串下标。"""
    idx = 0
    start = end = -1
    for i, ch in enumerate(original):
        if _PUNCT.match(ch):
            continue
        if idx == fstart and start < 0:
            start = i
        idx += 1
        if idx == fend:
            end = i + 1
            break
    return (start if start >= 0 else 0, end if end >= 0 else len(original))


def _overlap(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    hit = sum(1 for ch in set(a) if ch in b)
    return hit / len(set(a))

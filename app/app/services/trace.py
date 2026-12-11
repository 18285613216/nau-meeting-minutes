"""溯源校验：把 AI 给的原文片段，核对回逐字稿。

规则（对应赛题"提取事实是否准确、能否正确定位原文出处"）：
- 片段能在原文里原样找到 → OK，并算出所在句子和精确字符偏移
- 只差空格/标点（转写常见） → PARTIAL，仍能定位到句子
- 完全找不到 → UNVERIFIED，前端必须标红，不允许"看起来像就过"
"""
from __future__ import annotations

import difflib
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


def _flat_map(text: str) -> tuple[str, list[int]]:
    """去掉标点后的正文 + 每个字在原文里的下标，用于把匹配位置映射回原文。"""
    chars: list[str] = []
    idxs: list[int] = []
    for i, ch in enumerate(text):
        if _PUNCT.match(ch):
            continue
        chars.append(ch)
        idxs.append(i)
    return "".join(chars), idxs


def best_guess(transcript: str, segments: list[Segment], query: str) -> dict:
    """UNVERIFIED 时也定位：按字面重合度挑最像的一句，给出高亮范围 + 摘录。

    只当作"最可能的位置"，trace_status 仍然是 UNVERIFIED，前端用虚线标出来，
    不会把推测伪装成原文命中。
    """
    q = _norm(query or "")
    if not q or not segments:
        return {"seg_key": "", "char_start": -1, "char_end": -1, "snippet": ""}

    best_seg, best_score, best_match = None, 0.0, None
    for seg in segments:
        flat, _ = _flat_map(seg.text)
        if not flat:
            continue
        sm = difflib.SequenceMatcher(None, q, flat, autojunk=False)
        score = sum(b.size for b in sm.get_matching_blocks()) / max(len(q), 1)
        if score > best_score:
            best_seg, best_score = seg, score
            best_match = sm.find_longest_match(0, len(q), 0, len(flat))

    if best_seg is None or best_match is None:
        return {"seg_key": "", "char_start": -1, "char_end": -1, "snippet": ""}

    _, idxs = _flat_map(best_seg.text)
    if best_match.size >= 3:
        local_start = idxs[best_match.b]
        local_end = idxs[best_match.b + best_match.size - 1] + 1
        snippet = best_seg.text[local_start:local_end]
    else:
        local_start, local_end = 0, len(best_seg.text)
        snippet = best_seg.text
    return {
        "seg_key": best_seg.seg_key,
        "char_start": best_seg.char_start + local_start,
        "char_end": best_seg.char_start + local_end,
        "snippet": snippet,
    }

"""把逐字稿切成句子（segment），并算好字符偏移。

为什么不用"按句子切完再 join"：偏移必须能回指原文，所以切分时直接记录 start/end，
任何后续步骤（高亮、跳转）都用同一套坐标，永远对得上。
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

# 句末标点（不含逗号，避免把一句话切碎）
SENTENCE_END = "。！？；!?;…"
# 说话人前缀：`陈晨：` `王悦:` `[10:02] 李航：`
SPEAKER_RE = re.compile(r"^\s*(?:\[[^\]]{1,20}\]\s*)?([^\s：:，,。]{1,12})[：:]\s*")


@dataclass
class Segment:
    seg_no: int
    seg_key: str
    speaker: str
    text: str
    char_start: int
    char_end: int


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _split_line(line: str, line_start: int) -> list[tuple[int, int]]:
    """把一行按句末标点切开，返回 [(start, end)] 相对全文的偏移。"""
    spans: list[tuple[int, int]] = []
    begin = 0
    for i, ch in enumerate(line):
        if ch in SENTENCE_END:
            end = i + 1
            if line[begin:end].strip():
                spans.append((line_start + begin, line_start + end))
            begin = end
    if line[begin:].strip():
        spans.append((line_start + begin, line_start + len(line)))
    return spans


def split_segments(text: str) -> list[Segment]:
    """按行 + 句末标点切分。空行跳过。"""
    segments: list[Segment] = []
    offset = 0
    seg_no = 0
    for raw_line in text.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")
        if line.strip():
            m_line = SPEAKER_RE.match(line)
            line_speaker = m_line.group(1) if m_line else ""
            for start, end in _split_line(line, offset):
                chunk = text[start:end]
                speaker = line_speaker
                if not speaker:
                    m = SPEAKER_RE.match(chunk)
                    if m:
                        speaker = m.group(1)
                seg_no += 1
                segments.append(
                    Segment(
                        seg_no=seg_no,
                        seg_key=f"S{seg_no:04d}",
                        speaker=speaker,
                        text=chunk,
                        char_start=start,
                        char_end=end,
                    )
                )
        offset += len(raw_line)
    return segments


def speakers(text: str) -> list[str]:
    """按出现顺序去重，给前端做"参会人"下拉。"""
    seen: list[str] = []
    for seg in split_segments(text):
        if seg.speaker and seg.speaker not in seen:
            seen.append(seg.speaker)
    return seen

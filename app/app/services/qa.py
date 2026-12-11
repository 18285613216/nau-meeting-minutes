"""多材料问答：在"逐字稿分句 + 纪要条目 + 上传材料"里检索，再让模型带着出处回答。

设计取舍：
- 检索用轻量 BM25（中文按字 + 二元组切），不引入向量库，本地可跑、可解释；
- 每条依据都有稳定编号：S0001（分句）/I12（纪要条目）/M3（材料），回答必须带编号；
- 检索不到就直说"材料里没有"，不让模型自由发挥——这条是答辩必问点。
"""
from __future__ import annotations

import math
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Meeting, MeetingMaterial, MeetingSegment, Minutes, MinutesItem
from app.errors import ApiError
from app.services.provider import get_provider

STOP = set("的 了 是 在 和 与 这 那 有 没有 我 你 他 她 它 们 吗 呢 吧 啊 什么 怎么 哪些 哪个 一下 关于 请问".split())


def _bigrams(text: str) -> set[str]:
    """只保留双字中文词组，用来判断"问题里的词到底有没有在材料里出现"。"""
    chars = re.findall(r"[\u4e00-\u9fff]", text or "")
    out = set()
    for i in range(len(chars) - 1):
        a, b = chars[i], chars[i + 1]
        if a in STOP and b in STOP:
            continue
        out.add(a + b)
    return out


def _citation(hit: dict) -> dict:
    row = {"kind": hit["kind"], "ref": hit["ref"], "label": hit["label"],
           "text": hit["text"][:300], "score": round(float(hit.get("score", 0)), 2)}
    if hit.get("char_start") is not None:
        row["char_start"] = hit["char_start"]
        row["char_end"] = hit["char_end"]
    return row

CITE_RE = re.compile(r"\[(S\d{1,4}|I\d{1,6}|M\d{1,6})\]")


def _tokens(text: str) -> list[str]:
    text = (text or "").lower()
    out: list[str] = []
    for word in re.findall(r"[a-z0-9]{2,}", text):
        if word not in STOP:
            out.append(word)
    cjk = re.findall(r"[\u4e00-\u9fff]", text)
    for ch in cjk:
        if ch not in STOP:
            out.append(ch)
    for i in range(len(cjk) - 1):
        bigram = cjk[i] + cjk[i + 1]
        if not (cjk[i] in STOP and cjk[i + 1] in STOP):
            out.append(bigram)
    return out


def _docs(db: Session, meeting_id: int) -> list[dict]:
    docs: list[dict] = []
    for seg in db.scalars(select(MeetingSegment).where(MeetingSegment.meeting_id == meeting_id)
                          .order_by(MeetingSegment.seg_no)).all():
        docs.append({"kind": "S", "ref": seg.seg_key, "label": f"逐字稿 {seg.seg_key}",
                     "text": f"{seg.speaker}：{seg.text}".strip("："),
                         "char_start": seg.char_start, "char_end": seg.char_end})
    minutes = db.scalar(select(Minutes).where(Minutes.meeting_id == meeting_id)
                        .order_by(Minutes.revision_no.desc()))
    if minutes is not None:
        for it in db.scalars(select(MinutesItem).where(
                MinutesItem.minutes_id == minutes.id)).all():
            type_label = {"CONCLUSION": "结论", "QUESTION": "待确认", "ACTION": "行动项"}.get(it.item_type, it.item_type)
            body = f"{it.title}。{it.content or ''}".strip("。")
            docs.append({"kind": "I", "ref": f"I{it.id}", "label": f"{type_label} #{it.id}",
                         "text": body})
    for mat in db.scalars(select(MeetingMaterial).where(MeetingMaterial.meeting_id == meeting_id)).all():
        chunks = [c.strip() for c in re.split(r"\n{2,}", mat.content) if c.strip()]
        if not chunks:
            chunks = [mat.content]
        for idx, chunk in enumerate(chunks[:40]):
            if len(chunk) > 600:
                chunk = chunk[:600]
            docs.append({"kind": "M", "ref": f"M{mat.id}", "label": f"材料《{mat.filename}》第{idx + 1}段",
                         "text": chunk, "chunk": idx})
    return docs


def search(db: Session, meeting_id: int, question: str, top_k: int = 6) -> list[dict]:
    if db.get(Meeting, meeting_id) is None:
        raise ApiError("MEETING_NOT_FOUND", "会议不存在", 404)
    docs = _docs(db, meeting_id)
    if not docs:
        return []
    q_terms = _tokens(question)
    if not q_terms:
        return []
    tokenized: list[list[str]] = [_tokens(d["text"]) for d in docs]
    df: Counter = Counter()
    for toks in tokenized:
        for t in set(toks):
            df[t] += 1
    total = len(docs)
    avg_len = sum(len(t) for t in tokenized) / max(total, 1)
    scored: list[tuple[float, dict]] = []
    for doc, toks in zip(docs, tokenized):
        tf = Counter(toks)
        length = max(len(toks), 1)
        score = 0.0
        for term in q_terms:
            if not tf.get(term):
                continue
            idf = math.log(1 + (total - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * (tf[term] * 2.2) / (tf[term] + 1.2 * (0.25 + 0.75 * length / max(avg_len, 1)))
        if score > 0:
            scored.append((score, doc))
    scored.sort(key=lambda x: x[0], reverse=True)
    hits: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for score, doc in scored:
        key = (doc["kind"], doc["ref"])
        if key in seen:
            continue
        seen.add(key)
        hits.append({**doc, "score": round(score, 3)})
        if len(hits) >= top_k:
            break
    return hits


def _fallback_answer(question: str, hits: list[dict]) -> str:
    if not hits:
        return "这个问题在会议逐字稿、纪要条目和已上传材料里都没有找到依据，我不能凭空回答。可以补充材料或换个问法。"
    lines = [f"没有连上模型，先把跟这个问题最相关的原文段落列出来（共 {len(hits)} 条）："]
    for h in hits[:3]:
        lines.append(f"- [{h['ref']}] {h['text'][:120]}")
    return "\n".join(lines)


def answer(db: Session, meeting_id: int, question: str, top_k: int = 6) -> dict:
    question = (question or "").strip()
    if not question:
        raise ApiError("QUESTION_EMPTY", "问题不能为空", 400)
    if len(question) > 500:
        raise ApiError("QUESTION_TOO_LONG", "问题太长了（最多 500 字）", 400)

    hits = search(db, meeting_id, question, top_k=top_k)
    # 光靠单字重合会把"火星基地"也算命中，这里要求问题里的双字词组至少出现一个
    q_bigrams = _bigrams(question)
    if q_bigrams:
        hits = [h for h in hits if q_bigrams & _bigrams(h["text"])]
    citations = [_citation(h) for h in hits]

    if not hits:
        return {"answer": _fallback_answer(question, hits), "citations": [], "mode": "no-hit"}

    context = "\n".join(
        f"[{h['ref']}] {h['label']}：{h['text'][:400]}" for h in hits)
    system = (
        "你是会议纪要助手的问答模块。只能依据给出的【材料片段】回答，"
        "回答里必须用 [编号] 标出依据，编号只能取自片段行首的 S####/I####/M####。"
        "如果片段不足以回答，就直接说材料里没有，不要编造。回答用中文，控制在 200 字内。"
    )
    user = f"【材料片段】\n{context}\n\n【问题】{question}\n\n请回答，并标注依据编号。"

    try:
        text = get_provider().chat(system, user).strip()
        mode = "llm"
    except Exception:  # noqa: BLE001 - 模型不可用时退回检索结果，不让问答整个挂掉
        text = _fallback_answer(question, hits)
        mode = "fallback"

    used = []
    for ref in dict.fromkeys(CITE_RE.findall(text)):
        hit = next((h for h in hits if h["ref"] == ref), None)
        if hit is not None:
            used.append(_citation(hit))
    # 回答里一个有效编号都没有 = 模型没能在材料里站住脚，按"没找到"处理，不硬答
    if not used:
        return {"answer": "材料里没有找到相关信息。", "citations": [], "mode": "no-hit"}
    return {"answer": text, "citations": used, "mode": mode}

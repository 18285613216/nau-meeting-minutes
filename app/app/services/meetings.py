"""会议业务：新建（切句入库）→ 分析（调模型 + 逐条溯源）→ 详情/列表。

三个原则写在代码里：
1. 分析失败不清空任何东西：逐字稿、分句都在，只把 analysis 标 FAILED。
2. 每条结论都带原文片段和句子编号，溯源校验不过就标 UNVERIFIED，前端必须显示出来。
3. 不编造：模型没给负责人/时间，就留空并标"待确认"。
"""
from __future__ import annotations

import re
from pathlib import Path

from datetime import datetime, timezone

from sqlalchemy import delete as sa_delete, func, select, update as sa_update
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import (
    AuditLog,
    Meeting,
    MeetingAnalysis,
    MeetingAudio,
    MeetingDocument,
    MeetingSegment,
    MeetingTranscript,
    Minutes,
    MinutesItem,
    Project,
    ProjectMeeting,
    Task,
    TaskSuggestion,
)
from app.errors import ApiError, NotFound
from app.services import asr
from app.services.provider import get_provider
from app.services.provider.base import ProviderError
from app.services.dates import resolve_due_date
from app.services.segmenter import content_hash, split_segments, speakers
from app.services.trace import best_guess, locate
from app.services import projects as project_svc


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- 新建
def create_meeting(
    db: Session,
    content: str,
    title: str = "",
    meeting_date: str = "",
    project_id: int | None = None,
    participants: list[str] | None = None,
) -> Meeting:
    content = (content or "").strip()
    # 只有空白/标点（比如"。。。"、"---"）同样算没内容，避免把垃圾输入送进模型
    if not content or not re.search(r"[0-9A-Za-z\u4e00-\u9fff]", content):
        raise ApiError("EMPTY_CONTENT", "会议内容为空：请粘贴逐字稿，或先在“录音转写”里上传音频", 400)
    if len(content) > 200_000:
        raise ApiError("CONTENT_TOO_LONG", f"逐字稿太长（{len(content)} 字），请拆成多场会议再整理", 400)

    segments = split_segments(content)
    if not segments:
        raise ApiError("NO_SEGMENT", "没能从内容里切出句子，请检查逐字稿格式", 400)

    if project_id:
        if not db.get(Project, project_id):
            raise NotFound("项目")

    given = [str(p).strip() for p in (participants or []) if str(p).strip()]
    meeting = Meeting(
        title=(title or "").strip() or f"会议 {_now().strftime('%m-%d %H:%M')}",
        meeting_date=(meeting_date or "").strip(),
        participants=given or clean_speakers(speakers(content)),
    )
    db.add(meeting)
    db.flush()

    db.add(
        MeetingDocument(
            meeting_id=meeting.id,
            content=content,
            content_hash=content_hash(content),
            char_count=len(content),
        )
    )
    for seg in segments:
        db.add(
            MeetingSegment(
                meeting_id=meeting.id,
                seg_no=seg.seg_no,
                seg_key=seg.seg_key,
                speaker=seg.speaker,
                text=seg.text,
                char_start=seg.char_start,
                char_end=seg.char_end,
            )
        )
    # T2：每场会议都必须属于一个项目，没指定就落到默认项目
    pid = project_id or project_svc.ensure_default(db).id
    next_seq = db.scalar(select(func.max(ProjectMeeting.seq)).where(ProjectMeeting.project_id == pid)) or 0
    db.add(ProjectMeeting(project_id=pid, meeting_id=meeting.id, seq=next_seq + 1))

    db.commit()
    db.refresh(meeting)
    return meeting


# ---------------------------------------------------------------- 会议信息（改名 / 改时间 / 改参会人）
def update_meeting(
    db: Session,
    meeting_id: int,
    title: str | None = None,
    meeting_date: str | None = None,
    participants: list[str] | None = None,
) -> dict:
    """只改会议本身的信息，不碰逐字稿、分析结果和纪要内容。

    每一处都单独校验：改名称不该导致时间被清空，所以三个字段传 None 表示"这次不动它"。
    """
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")

    if title is not None:
        t = title.strip()
        if not t:
            raise ApiError("EMPTY_TITLE", "会议名称不能为空", 400)
        if len(t) > 120:
            raise ApiError("TITLE_TOO_LONG", "会议名称太长（最多 120 字）", 400)
        meeting.title = t

    if meeting_date is not None:
        d = meeting_date.strip()
        if len(d) > 60:
            raise ApiError("DATE_TOO_LONG", "会议时间太长（最多 60 字）", 400)
        meeting.meeting_date = d

    if participants is not None:
        clean: list[str] = []
        for p in participants:
            p = str(p).strip()
            if p and p not in clean:
                clean.append(p[:20])
        if len(clean) > 30:
            raise ApiError("TOO_MANY_PARTICIPANTS", "参会人太多（最多 30 人）", 400)
        meeting.participants = clean

    meeting.updated_at = _now()
    db.add(
        AuditLog(
            biz_type="meeting",
            biz_id=meeting.id,
            action="UPDATE_MEETING",
            detail={"title": meeting.title, "meeting_date": meeting.meeting_date, "participants": meeting.participants},
        )
    )
    db.commit()
    db.refresh(meeting)
    return {
        "id": meeting.id,
        "title": meeting.title,
        "meeting_date": meeting.meeting_date,
        "participants": meeting.participants or [],
    }


def delete_meeting(db: Session, meeting_id: int) -> dict:
    """彻底删除：逐字稿、分句、分析、纪要、条目、音频、项目关联一起清掉。

    用户明确要"彻底删除"，所以不做软删除；但删之前先落一条审计，
    记下会议名称和删了多少条数据，事后还能查到"什么时候删了什么"。
    任务（Task）不是会议的子数据——那是跨会议的跟踪实体，只把来源置空。
    """
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")
    title = meeting.title
    counts = {
        "segments": db.scalar(select(func.count()).select_from(MeetingSegment).where(MeetingSegment.meeting_id == meeting_id)) or 0,
        "items": db.scalar(select(func.count()).select_from(MinutesItem).where(MinutesItem.meeting_id == meeting_id)) or 0,
    }
    # 音频实体文件也一并清掉（数据库记录先记住路径）
    audio_files = [
        Path(p) for p in db.scalars(select(MeetingAudio.stored_path).where(MeetingAudio.meeting_id == meeting_id)).all() if p
    ]
    # 顺序要紧：task_suggestion 引用了 analysis_id，必须先删；否则外键报错
    for model in (TaskSuggestion, MinutesItem, Minutes, MeetingAnalysis, MeetingSegment, MeetingTranscript, MeetingDocument, MeetingAudio, ProjectMeeting):
        db.execute(sa_delete(model).where(model.meeting_id == meeting_id))
    db.execute(
        sa_update(Task)
        .where((Task.source_meeting_id == meeting_id) | (Task.last_meeting_id == meeting_id))
        .values(source_meeting_id=None, last_meeting_id=None)
    )
    db.add(AuditLog(biz_type="meeting", biz_id=meeting_id, action="DELETE_MEETING", detail={"title": title, "hard": True, **counts}))
    db.delete(meeting)
    db.commit()
    for f in audio_files:                     # 文件删不掉不影响会议删除成功
        try:
            if f.is_file():
                f.unlink()
        except OSError:
            pass
    return {"id": meeting_id, "deleted": True, "hard": True}


_NON_NAME = re.compile(r"(会议|时间|形式|地点|主题|议题|人员|记录|主持|参会|日期|议程)$")


def clean_speakers(names: list[str]) -> list[str]:
    """把"会议时间""第一场会议"这类表头从参会人里剔掉。

    逐字稿开头常带"会议时间：2026年12月1日"这种行，切句器按"某某："认说话人，
    会把表头也认成人名。这里按词尾判断，宁可少认几个人，也不把表头塞进参会人。
    """
    out: list[str] = []
    for raw in names:
        name = str(raw).strip()
        if not name or name in out:
            continue
        if _NON_NAME.search(name) or len(name) > 10:
            continue
        if name.isdigit():  # 语音逐字稿的"1：2：3："是待映射编号，不是人名
            continue
        out.append(name)
    return out


def prefill_meeting(content: str) -> dict:
    """从粘贴的逐字稿里猜会议名称、时间、参会人。

    这里只做"猜"，不保证对：前端填进去之后用户还能改，所以规则宁可保守——
    第一行不像标题就不猜名称，时间找不到就留空，绝不编一个日期。
    """
    content = (content or "").strip()
    if not content:
        return {"title": "", "meeting_date": "", "participants": []}

    lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    title = ""
    if lines:
        first = lines[0]
        is_dialogue = bool(re.match(r"^[^：:\s]{1,10}[：:]", first))
        is_sentence = bool(re.search(r"[。！？!?]$", first))
        if len(first) <= 40 and not is_dialogue and not is_sentence:
            title = first
        else:
            title = _guess_title_from_lines(lines)

    meeting_date = _guess_meeting_date(content)
    if not title and meeting_date:
        # 最后的兜底：连"会"字都找不到，就用日期兜一个，别让用户对着一堆空字段手填
        title = meeting_date.split(" ")[0] + " 会议"

    return {
        "title": title,
        "meeting_date": meeting_date,
        "participants": clean_speakers(speakers(content))[:30],
    }


_TITLE_PREFIX = re.compile(r"^(第[一二三四五六七八九十\d]+场会议|会议主题|会议名称|主题)[:：]\s*")
_TITLE_META = re.compile(r"^(会议时间|时间|会议形式|形式|地点|参会人|会议地点|主持人|记录人)[:：]")
_TITLE_WORDS = re.compile(r"(分享会|筹备会|讨论会|推进会|评审会|例会|会议|座谈|培训)")


def _guess_title_from_lines(lines: list[str]) -> str:
    """第一行不像标题时，再从前面几行里找：先找「主题：xxx」，再找带"会"的一行。

    很多逐字稿开头是"第一场会议：AI 应用实践分享会筹备讨论"这种，把前缀剥掉就是不错的标题；
    找不到就返回空，让用户自己填，绝不编。
    """
    for line in lines[:6]:
        if _TITLE_META.match(line):
            continue
        m = _TITLE_PREFIX.match(line)
        if m:
            cand = line[m.end():].strip()
            if 2 <= len(cand) <= 40:
                return cand
    for line in lines[:6]:
        if _TITLE_META.match(line):
            continue
        if re.match(r"^[^：:\s]{1,10}[：:]", line):      # 说话人的话，不当标题
            continue
        if _TITLE_WORDS.search(line) and 4 <= len(line) <= 40 and not line.endswith(("。", "！", "？")):
            return line
    return ""


_CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _to_int(raw: str) -> int | None:
    """把"14"或"两点""十一点"换成整数；认不出来返回 None，宁可不填也不瞎猜。"""
    raw = (raw or "").strip()
    if raw.isdigit():
        return int(raw)
    if not raw or any(ch not in _CN_NUM for ch in raw):
        return None
    if raw == "十":
        return 10
    if raw.startswith("十"):
        return 10 + _CN_NUM[raw[1]] if len(raw) == 2 else 10
    if raw.endswith("十"):
        return _CN_NUM[raw[0]] * 10
    if "十" in raw and len(raw) == 3:
        return _CN_NUM[raw[0]] * 10 + _CN_NUM[raw[2]]
    return _CN_NUM.get(raw)


def _guess_meeting_date(text: str) -> str:
    """认几种常见写法：2026年12月11日 / 12月11号 / 2026-12-11，时间认 14:00 和 下午两点。"""
    year = datetime.now().year
    date_part = ""
    m = re.search(r"(20\d{2})\s*[年./-]\s*(\d{1,2})\s*[月./-]\s*(\d{1,2})", text)
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]", text)
        if not m:
            return ""
        month, day = int(m.group(1)), int(m.group(2))
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return ""
    date_part = f"{year:04d}-{month:02d}-{day:02d}"

    t = re.search(r"(上午|下午|晚上|中午)?\s*(\d{1,2}|[一二三四五六七八九十两]{1,3})\s*点\s*(?:(\d{1,2})\s*分)?", text)
    if t:
        hour = _to_int(t.group(2))
        minute = int(t.group(3) or 0)
        if t.group(1) in ("下午", "晚上") and hour < 12:
            hour += 12
        if hour is not None and 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{date_part} {hour:02d}:{minute:02d}"
    t = re.search(r"(\d{1,2})[:：](\d{2})", text)
    if t:
        hour, minute = int(t.group(1)), int(t.group(2))
        if hour <= 23 and minute <= 59:
            return f"{date_part} {hour:02d}:{minute:02d}"
    return date_part


# ---------------------------------------------------------------- 分析
def analyze_meeting(db: Session, meeting_id: int, force: bool = False) -> dict:
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")

    doc = db.scalar(
        select(MeetingDocument).where(MeetingDocument.meeting_id == meeting_id).order_by(MeetingDocument.id.desc())
    )
    if not doc:
        raise ApiError("NO_CONTENT", "这场会议还没有逐字稿，请先补充内容", 400)

    # 已经分析成功过、且没要求强制重跑 → 直接返回上次结果（同一份原文不重复花钱）
    if not force:
        prev = db.scalar(
            select(MeetingAnalysis)
            .where(MeetingAnalysis.meeting_id == meeting_id, MeetingAnalysis.status == "DONE")
            .order_by(MeetingAnalysis.id.desc())
        )
        if prev:
            return _build_result(db, meeting, prev)

    segments = list(
        db.scalars(
            select(MeetingSegment).where(MeetingSegment.meeting_id == meeting_id).order_by(MeetingSegment.seg_no)
        )
    )
    from app.services.segmenter import Segment

    seg_objs = [
        Segment(s.seg_no, s.seg_key, s.speaker or "", s.text, s.char_start, s.char_end) for s in segments
    ]

    project_id = db.scalar(select(ProjectMeeting.project_id).where(ProjectMeeting.meeting_id == meeting_id))
    analysis = MeetingAnalysis(
        meeting_id=meeting_id,
        project_id=project_id,
        status="RUNNING",
        provider=settings.llm_mode,
        model=(settings.llm_model or "rule-based") if settings.llm_ready else "rule-based",
        prompt_version="v1",
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)

    try:
        provider = get_provider()
        result = provider.analyze(doc.content, seg_objs, meeting.title)
    except ProviderError as exc:
        analysis.status = "FAILED"
        analysis.error_message = str(exc)[:2000]
        db.commit()
        raise ApiError(
            "ANALYZE_FAILED",
            f"分析失败：{exc}。逐字稿和分句都已保留，点“重新分析”可以重试。",
            502,
            data={"analysis_id": analysis.id, "retryable": True},
        ) from exc

    last_rev = db.scalar(select(func.max(Minutes.revision_no)).where(Minutes.meeting_id == meeting_id)) or 0
    minutes = Minutes(
        analysis_id=analysis.id,
        meeting_id=meeting_id,
        summary=result.summary or "",
        summary_source_refs=[],
        revision_no=last_rev + 1,
        prompt_version="v1",
        model=result.model or analysis.model,
        origin="AI",
    )
    db.add(minutes)
    db.flush()

    trace_counts = {"OK": 0, "PARTIAL": 0, "UNVERIFIED": 0}
    facts: list[dict] = []
    order = {"CONCLUSION": 0, "QUESTION": 1, "ACTION": 2}
    items = sorted(result.items, key=lambda x: order.get(x.get("item_type", "QUESTION"), 9))
    for idx, it in enumerate(items):
        quote = (it.get("quote") or "").strip()
        loc = locate(quote, doc.content, seg_objs)
        trace_status = loc["trace_status"]
        if trace_status == "UNVERIFIED":
            # 找不到原句也要能跳过去：按字面重合度给个"最可能的位置"，
            # 状态仍是 UNVERIFIED，前端用虚线框区分，不当成原文命中。
            guess = best_guess(
                doc.content, seg_objs, " ".join([quote, it.get("title") or "", it.get("content") or ""])
            )
            if guess["char_start"] >= 0:
                loc = {
                    "trace_status": "UNVERIFIED",
                    "seg_key": guess["seg_key"],
                    "char_start": guess["char_start"],
                    "char_end": guess["char_end"],
                }
                quote = guess["snippet"] or quote
        trace_counts[trace_status] += 1
        db.add(
            MinutesItem(
                minutes_id=minutes.id,
                meeting_id=meeting_id,
                item_type=it.get("item_type", "QUESTION"),
                title=(it.get("title") or quote)[:300],
                content=it.get("content") or quote,
                content_status="CONFIRMED" if trace_status == "OK" else "UNVERIFIED",
                owner_name=it.get("owner_name"),
                owner_status=it.get("owner_status"),
                due_date=it.get("due_date"),
                due_date_status=it.get("due_date_status"),
                quote=quote,
                quote_seg_key=loc["seg_key"],
                quote_char_start=loc["char_start"],
                quote_char_end=loc["char_end"],
                trace_status=trace_status,
                confidence=_conf(it.get("confidence")),
                origin="AI",
                sort_no=idx,
                status="CONFIRMED",
            )
        )
        facts.append(
            {
                "quote": quote,
                "quote_seg_key": loc["seg_key"],
                "quote_char_start": loc["char_start"],
                "quote_char_end": loc["char_end"],
                "trace_status": trace_status,
            }
        )

    analysis.status = "DONE"
    analysis.provider = result.provider
    analysis.model = result.model or analysis.model
    analysis.cost_ms = result.cost_ms
    analysis.token_in = result.token_in
    analysis.token_out = result.token_out
    analysis.trace_ok = trace_counts["OK"]
    analysis.trace_partial = trace_counts["PARTIAL"]
    analysis.trace_unverified = trace_counts["UNVERIFIED"]
    analysis.facts = facts
    db.commit()
    db.refresh(analysis)

    # S2：生成跨会议任务差异建议（只写 task_suggestion，PENDING，不动任务）
    try:
        from app.services import suggestions as suggestion_svc
        rows = db.scalars(select(MinutesItem).where(MinutesItem.minutes_id == minutes.id).order_by(MinutesItem.id))
        payload = [
            {
                "item_type": r.item_type, "title": r.title, "content": r.content,
                "owner_name": r.owner_name, "owner_status": r.owner_status,
                "due_date": r.due_date, "quote": r.quote, "quote_seg_key": r.quote_seg_key,
                "quote_char_start": r.quote_char_start, "quote_char_end": r.quote_char_end,
                "confidence": r.confidence,
            }
            for r in rows.all()
        ]
        suggestion_svc.generate(db, meeting_id, analysis.id, payload)
    except Exception as exc:  # 建议生成失败不能影响"整理"本身
        import logging
        logging.getLogger(__name__).warning("生成跨会议建议失败：%s", exc)

    return _build_result(db, meeting, analysis)


# ---------------------------------------------------------------- 读取
def _conf(value) -> float:
    """置信度统一收口到 0~1：模型偶尔给 85、-1、null，前端会显示成怪数字。"""
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def _item_dict(item: MinutesItem, meeting_time: str | None = None) -> dict:
    """条目对外的样子；due_date_abs 是把「周四晚上」按会议时间换算后的年月日。"""
    return {
        "id": item.id,
        "item_type": item.item_type,
        "title": item.title,
        "content": item.content,
        "owner_name": item.owner_name,
        "owner_status": item.owner_status,
        "due_date": item.due_date,
        "due_date_status": item.due_date_status,
        "due_date_abs": resolve_due_date(item.due_date, meeting_time),
        "quote": item.quote,
        "quote_seg_key": item.quote_seg_key,
        "quote_char_start": item.quote_char_start,
        "quote_char_end": item.quote_char_end,
        "trace_status": item.trace_status,
        "confidence": item.confidence,
        "origin": item.origin,
        "edited": item.edited,
        "sort_no": item.sort_no,
    }


def _norm_title(text: str | None) -> str:
    return re.sub(r"[\s，。、,:：;；()（）\"'“”‘’!?！？]", "", text or "")


def _dedupe_items(items: list[MinutesItem]) -> list[MinutesItem]:
    """模型有时把同一件事写两遍（措辞略不同），这里只留一条，避免"重复条目"看起来像凑数。"""
    from difflib import SequenceMatcher

    kept: list[MinutesItem] = []
    for it in items:
        dup = False
        for k in kept:
            if k.item_type != it.item_type or (k.owner_name or "") != (it.owner_name or ""):
                continue
            a, b = _norm_title(k.title), _norm_title(it.title)
            if not a or not b:
                continue
            if a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.88:
                dup = True
                break
        if not dup:
            kept.append(it)
    return kept


def _build_result(db: Session, meeting: Meeting, analysis: MeetingAnalysis) -> dict:
    minutes = db.scalar(select(Minutes).where(Minutes.analysis_id == analysis.id))
    items = []
    if minutes:
        items = list(
            db.scalars(
                select(MinutesItem).where(MinutesItem.minutes_id == minutes.id).order_by(MinutesItem.sort_no)
            )
        )
    items = _dedupe_items(items)
    grouped = {
        "conclusions": [_item_dict(i, meeting.meeting_date) for i in items if i.item_type == "CONCLUSION"],
        "questions": [_item_dict(i, meeting.meeting_date) for i in items if i.item_type == "QUESTION"],
        "actions": [_item_dict(i, meeting.meeting_date) for i in items if i.item_type == "ACTION"],
    }
    return {
        "meeting": {
            "id": meeting.id,
            "title": meeting.title,
            "meeting_date": meeting.meeting_date,
            "participants": meeting.participants or [],
        },
        "analysis": {
            "id": analysis.id,
            "status": analysis.status,
            "provider": analysis.provider,
            "model": analysis.model,
            "prompt_version": analysis.prompt_version,
            "cost_ms": analysis.cost_ms,
            "trace_ok": analysis.trace_ok,
            "trace_partial": analysis.trace_partial,
            "trace_unverified": analysis.trace_unverified,
            "created_at": analysis.created_at.isoformat() if analysis.created_at else None,
            "is_mock": analysis.provider == "mock",
            "error_message": analysis.error_message or "",
        },
        "minutes": {
            "id": minutes.id if minutes else None,
            "summary": minutes.summary if minutes else "",
            "revision_no": minutes.revision_no if minutes else 0,
            "model": minutes.model if minutes else "",
            "saved_at": minutes.saved_at.isoformat() if minutes and minutes.saved_at else None,
            "updated_at": minutes.updated_at.isoformat() if minutes else None,
            "dirty": bool(minutes and (minutes.dirty or minutes.saved_at is None)),
        },
        "items": grouped,
        "items_flat": [_item_dict(i, meeting.meeting_date) for i in items],
    }


def get_detail(db: Session, meeting_id: int) -> dict:
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")
    doc = db.scalar(select(MeetingDocument).where(MeetingDocument.meeting_id == meeting_id))
    segments = list(
        db.scalars(
            select(MeetingSegment).where(MeetingSegment.meeting_id == meeting_id).order_by(MeetingSegment.seg_no)
        )
    )
    analysis = db.scalar(
        select(MeetingAnalysis)
        .where(MeetingAnalysis.meeting_id == meeting_id, MeetingAnalysis.status == "DONE")
        .order_by(MeetingAnalysis.id.desc())
    )
    base = {
        "meeting": {
            "id": meeting.id,
            "title": meeting.title,
            "meeting_date": meeting.meeting_date,
            "participants": meeting.participants or [],
            "created_at": meeting.created_at.isoformat() if meeting.created_at else None,
        },
        "project": project_svc.neighbors(db, meeting_id),
        "content": doc.content if doc else "",
        "char_count": doc.char_count if doc else 0,
        "segments": [
            {
                "seg_key": s.seg_key,
                "seg_no": s.seg_no,
                "speaker": s.speaker,
                "text": s.text,
                "char_start": s.char_start,
                "char_end": s.char_end,
            }
            for s in segments
        ],
    }
    if analysis:
        base.update(_build_result(db, meeting, analysis))
    else:
        last_failed = db.scalar(
            select(MeetingAnalysis)
            .where(MeetingAnalysis.meeting_id == meeting_id, MeetingAnalysis.status == "FAILED")
            .order_by(MeetingAnalysis.id.desc())
        )
        if last_failed:
            base["analysis"] = {
                "id": last_failed.id,
                "status": "FAILED",
                "provider": last_failed.provider,
                "model": last_failed.model,
                "created_at": last_failed.created_at.isoformat() if last_failed.created_at else None,
                "error_message": last_failed.error_message or "",
                "is_mock": last_failed.provider == "mock",
            }
            base.update(
                _minutes_block(db, meeting_id)
                or {
                    "minutes": {"id": None, "summary": "", "revision_no": 0, "model": "", "dirty": False},
                    "items": {"conclusions": [], "questions": [], "actions": []},
                    "items_flat": [],
                }
            )
            return base
        base["analysis"] = {"id": None, "status": "NONE", "is_mock": not settings.llm_ready}
        base.update(
            _minutes_block(db, meeting_id)
            or {
                "minutes": {"id": None, "summary": "", "revision_no": 0, "model": ""},
                "items": {"conclusions": [], "questions": [], "actions": []},
                "items_flat": [],
            }
        )
    return base


def list_meetings(db: Session, q: str = "", limit: int = 20, offset: int = 0) -> dict:
    stmt = select(Meeting).where(Meeting.deleted.is_(False))
    if q.strip():
        stmt = stmt.where(Meeting.title.contains(q.strip()))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(db.scalars(stmt.order_by(Meeting.id.desc()).limit(limit).offset(offset)))

    result = []
    for m in rows:
        analysis = db.scalar(
            select(MeetingAnalysis)
            .where(MeetingAnalysis.meeting_id == m.id)
            .order_by(MeetingAnalysis.id.desc())
        )
        counts = {"CONCLUSION": 0, "QUESTION": 0, "ACTION": 0}
        # 只数「最新一版纪要」的条目：按 meeting_id 数会把历次分析的条目加在一起
        latest = db.scalar(
            select(Minutes).where(Minutes.meeting_id == m.id).order_by(Minutes.id.desc())
        )
        if analysis and analysis.status == "DONE" and latest is not None:
            for item_type, n in db.execute(
                select(MinutesItem.item_type, func.count())
                .where(MinutesItem.minutes_id == latest.id)
                .group_by(MinutesItem.item_type)
            ):
                counts[item_type] = n
        preview = ""
        doc = db.scalar(select(MeetingDocument).where(MeetingDocument.meeting_id == m.id))
        if doc:
            preview = doc.content[:80].replace("\n", " ")
        result.append(
            {
                "id": m.id,
                "title": m.title,
                "meeting_date": m.meeting_date,
                "participants": m.participants or [],
                "preview": preview,
                "status": analysis.status if analysis else "NONE",
                "is_mock": (analysis.provider == "mock") if analysis else not settings.llm_ready,
                "counts": counts,
                "updated_at": m.updated_at.isoformat() if m.updated_at else None,
            }
        )
    return {"total": total, "limit": limit, "offset": offset, "items": result}


def get_item_source(db: Session, item_id: int) -> dict:
    item = db.get(MinutesItem, item_id)
    if not item:
        raise NotFound("条目")
    doc = db.scalar(select(MeetingDocument).where(MeetingDocument.meeting_id == item.meeting_id))
    segments = list(
        db.scalars(
            select(MeetingSegment)
            .where(MeetingSegment.meeting_id == item.meeting_id)
            .order_by(MeetingSegment.seg_no)
        )
    )
    texts = [s.text for s in segments]
    idx = next((i for i, s in enumerate(segments) if s.seg_key == item.quote_seg_key), -1)
    ctx_before = texts[max(0, idx - 2): idx] if idx >= 0 else []
    ctx_after = texts[idx + 1: idx + 3] if idx >= 0 else []
    return {
        "item_id": item.id,
        "item_type": item.item_type,
        "quote": item.quote,
        "quote_seg_key": item.quote_seg_key,
        "quote_char_start": item.quote_char_start,
        "quote_char_end": item.quote_char_end,
        "trace_status": item.trace_status,
        "segment_text": segments[idx].text if idx >= 0 else "",
        "speaker": segments[idx].speaker if idx >= 0 else "",
        "context_before": ctx_before,
        "context_after": ctx_after,
        "found_in_transcript": bool(
            doc and item.quote and item.quote in doc.content
        ),
    }



def _item_snapshot(item: MinutesItem) -> dict:
    """改/删之前先把这一条完整存下来，历史记录里用来还原。"""
    return {
        "id": item.id,
        "item_type": item.item_type,
        "title": item.title,
        "content": item.content,
        "owner_name": item.owner_name,
        "owner_status": item.owner_status,
        "due_date": item.due_date,
        "due_date_status": item.due_date_status,
        "quote": item.quote,
    }

def add_audit(db: Session, biz_type: str, biz_id: int, action: str, detail: dict) -> None:
    db.add(AuditLog(biz_type=biz_type, biz_id=biz_id, action=action, detail=detail))
    db.commit()


# ---------------------------------------------------------------- D2：人工修改 / 保存 / 导出
ITEM_FIELDS = {"item_type", "title", "content", "owner_name", "due_date", "owner_status", "due_date_status"}
ITEM_TYPES = {"CONCLUSION", "QUESTION", "ACTION"}


def _minutes_of_meeting(db: Session, meeting_id: int) -> Minutes:
    minutes = db.scalar(
        select(Minutes).where(Minutes.meeting_id == meeting_id).order_by(Minutes.revision_no.desc())
    )
    if not minutes:
        raise ApiError("NO_MINUTES", "这场会议还没有整理结果，先点重新整理", 400)
    return minutes


def _touch(minutes: Minutes) -> None:
    """改内容就把 minutes 标脏，前端据此显示"未保存"。"""
    minutes.updated_at = _now()
    minutes.dirty = True


def update_item(db: Session, item_id: int, payload: dict) -> dict:
    item = db.get(MinutesItem, item_id)
    if not item:
        raise NotFound("条目")
    minutes = db.get(Minutes, item.minutes_id)
    if not minutes:
        raise NotFound("纪要")
    before = _item_snapshot(item)
    changed: dict = {}
    for key, value in payload.items():
        if key not in ITEM_FIELDS or value is None:
            continue
        if key == "item_type" and value not in ITEM_TYPES:
            raise ApiError("BAD_ITEM_TYPE", "类型只能是 CONCLUSION / QUESTION / ACTION", 400)
        if key == "title":
            value = str(value).strip()
            if not value:
                raise ApiError("EMPTY_TITLE", "内容不能为空（要删就点删除）", 400)
            if len(value) > 500:
                raise ApiError("TOO_LONG", "单条内容最多 500 字", 400)
        old = getattr(item, key)
        if old != value:
            changed[key] = {"old": old, "new": value}
            setattr(item, key, value)
    meeting = db.get(Meeting, item.meeting_id)
    meeting_time = meeting.meeting_date if meeting else None
    if not changed:
        return _item_dict(item, meeting_time)
    if "owner_name" in changed:
        item.owner_status = "CONFIRMED" if item.owner_name else "UNKNOWN"
    if "due_date" in changed:
        item.due_date_status = "CONFIRMED" if item.due_date else "UNKNOWN"
    item.origin = "MANUAL"
    item.edited = True
    item.updated_at = _now()
    _touch(minutes)
    add_audit(
        db,
        "MINUTES_ITEM",
        item.id,
        "UPDATE",
        {"meeting_id": item.meeting_id, "before": before, "changed": changed},
    )
    db.commit()
    db.refresh(item)
    return {
        **_item_dict(item, meeting_time),
        "minutes": {"id": minutes.id, "dirty": True, "updated_at": minutes.updated_at.isoformat()},
    }


def create_item(db: Session, meeting_id: int, payload: dict) -> dict:
    """人工新增一条结论/问题/任务：不经过模型，直接入库并标 MANUAL。

    - 还没整理过的会议也能先记一条（自动建一个空纪要版本），不逼用户先点"整理"。
    - 人工条目没有原文出处，trace_status 记 MANUAL，前端显示"人工添加"。
    """
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")
    item_type = str(payload.get("item_type") or "").upper()
    if item_type not in ITEM_TYPES:
        raise ApiError("BAD_ITEM_TYPE", "类型只能是 CONCLUSION / QUESTION / ACTION", 400)
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ApiError("EMPTY_TITLE", "内容不能为空", 400)
    if len(title) > 500:
        raise ApiError("TOO_LONG", "单条内容最多 500 字", 400)
    content = str(payload.get("content") or "").strip()

    minutes = db.scalar(
        select(Minutes).where(Minutes.meeting_id == meeting_id).order_by(Minutes.revision_no.desc())
    )
    if not minutes:
        minutes = Minutes(meeting_id=meeting_id, summary="", revision_no=1, model="manual", origin="MANUAL")
        db.add(minutes)
        db.flush()

    max_sort = db.scalar(select(func.max(MinutesItem.sort_no)).where(MinutesItem.minutes_id == minutes.id)) or 0
    owner = (str(payload.get("owner_name") or "").strip() or None) if item_type == "ACTION" else None
    due = (str(payload.get("due_date") or "").strip() or None) if item_type == "ACTION" else None
    item = MinutesItem(
        minutes_id=minutes.id,
        meeting_id=meeting_id,
        item_type=item_type,
        title=title,
        content=content,
        owner_name=owner,
        owner_status=("CONFIRMED" if owner else "UNKNOWN") if item_type == "ACTION" else None,
        due_date=due,
        due_date_status=("CONFIRMED" if due else "UNKNOWN") if item_type == "ACTION" else None,
        quote="",
        quote_seg_key="",
        trace_status="MANUAL",
        confidence=1.0,
        origin="MANUAL",
        edited=True,
        edited_at=_now(),
        sort_no=int(max_sort) + 1,
    )
    db.add(item)
    _touch(minutes)
    db.flush()
    add_audit(db, "MINUTES_ITEM", item.id, "CREATE", {"item_type": item_type, "title": title})
    db.commit()
    db.refresh(item)
    return {
        **_item_dict(item, meeting.meeting_date),
        "minutes": {"id": minutes.id, "dirty": True},
    }


def delete_item(db: Session, item_id: int) -> dict:
    """删除一条结论/问题/任务。删除前前端会二次确认，这里只负责真删 + 记审计。"""
    item = db.get(MinutesItem, item_id)
    if not item:
        raise NotFound("条目")
    minutes = db.get(Minutes, item.minutes_id)
    snapshot = _item_snapshot(item)
    db.delete(item)
    db.flush()
    if minutes:
        _touch(minutes)
    add_audit(
        db, "MINUTES_ITEM", item_id, "DELETE", {"meeting_id": item.meeting_id, "before": snapshot}
    )
    db.commit()
    return {"deleted": item_id, "minutes": {"id": minutes.id if minutes else None, "dirty": True}}


def _minutes_block(db: Session, meeting_id: int) -> dict | None:
    """没有分析结果时，也要能看到人工新增的条目（否则手动记的东西"消失"了）。"""
    minutes = db.scalar(
        select(Minutes).where(Minutes.meeting_id == meeting_id).order_by(Minutes.revision_no.desc())
    )
    if not minutes:
        return None
    items = list(
        db.scalars(select(MinutesItem).where(MinutesItem.minutes_id == minutes.id).order_by(MinutesItem.sort_no))
    )
    if not items:
        return None
    meeting = db.get(Meeting, meeting_id)
    meeting_time = meeting.meeting_date if meeting else None
    return {
        "minutes": {
            "id": minutes.id,
            "summary": minutes.summary,
            "revision_no": minutes.revision_no,
            "model": minutes.model,
            "saved_at": minutes.saved_at.isoformat() if minutes.saved_at else None,
            "updated_at": minutes.updated_at.isoformat() if minutes.updated_at else None,
            "dirty": bool(minutes.dirty or minutes.saved_at is None),
        },
        "items": {
            "conclusions": [_item_dict(i, meeting_time) for i in items if i.item_type == "CONCLUSION"],
            "questions": [_item_dict(i, meeting_time) for i in items if i.item_type == "QUESTION"],
            "actions": [_item_dict(i, meeting_time) for i in items if i.item_type == "ACTION"],
        },
        "items_flat": [_item_dict(i, meeting_time) for i in items],
    }


def update_summary(db: Session, meeting_id: int, summary: str) -> dict:
    minutes = _minutes_of_meeting(db, meeting_id)
    summary = (summary or "").strip()
    if len(summary) > 2000:
        raise ApiError("TOO_LONG", "摘要最多 2000 字", 400)
    if minutes.summary != summary:
        old = minutes.summary
        minutes.summary = summary
        minutes.origin = "MANUAL"
        _touch(minutes)
        add_audit(
            db,
            "MINUTES",
            minutes.id,
            "UPDATE_SUMMARY",
            {"meeting_id": minutes.meeting_id, "before": old, "after": summary},
        )
        db.commit()
    return {"summary": minutes.summary, "dirty": True}


def save_minutes(db: Session, meeting_id: int) -> dict:
    """保存纪要 = 落版本 + 同步任务（v1.5.0 起行动项会自动变成可跟踪任务）。"""
    minutes = _minutes_of_meeting(db, meeting_id)
    minutes.saved_at = _now()
    minutes.dirty = False
    add_audit(db, "MINUTES", minutes.id, "SAVE", {"saved_at": minutes.saved_at.isoformat()})
    db.commit()
    # 行动项 → 可跟踪任务；同步失败不能影响保存本身
    try:
        from app.services import tasks as task_svc

        task_svc.sync_tasks(db, meeting_id)
    except Exception:  # noqa: BLE001
        db.rollback()
    return {
        "minutes_id": minutes.id,
        "saved_at": minutes.saved_at.isoformat(),
        "dirty": False,
        "message": "已保存",
    }


def export_markdown(db: Session, meeting_id: int) -> tuple[str, str]:
    detail = get_detail(db, meeting_id)
    meeting = detail["meeting"]
    minutes = detail["minutes"]
    items = detail["items"]
    lines = [f"# 会议纪要：{meeting['title']}", ""]
    meta = []
    if meeting.get("meeting_date"):
        meta.append(f"会议时间：{meeting['meeting_date']}")
    if meeting.get("participants"):
        meta.append("参会人：" + "、".join(meeting["participants"]))
    if minutes.get("saved_at"):
        meta.append(f"保存时间：{minutes['saved_at'][:19].replace('T', ' ')}")
    if meta:
        lines += ["> " + "　｜　".join(meta), ""]
    lines += ["## 摘要", "", minutes.get("summary") or "（空）", ""]
    sections = (("conclusions", "已确定结论"), ("questions", "待确认议题"), ("actions", "行动项清单"))
    for key, title in sections:
        lines += [f"## {title}", ""]
        rows = items.get(key) or []
        if not rows:
            lines += ["（无）", ""]
            continue
        for i, it in enumerate(rows, 1):
            head = it["title"]
            extra = []
            if key == "actions":
                extra.append("负责人：" + (it.get("owner_name") or "待确认"))
                extra.append("截止：" + (it.get("due_date_abs") or it.get("due_date") or "待确认"))
            if extra:
                head += "（" + "，".join(extra) + "）"
            lines.append(f"{i}. {head}")
            if it.get("quote"):
                status = "" if it.get("trace_status") == "OK" else f"（溯源 {it.get('trace_status')}）"
                lines.append(f"   - 原文：{it['quote']}{status}")
            if it.get("origin") == "MANUAL" and it.get("edited"):
                lines.append("   - 备注：人工核对修改")
        lines.append("")
    lines += ["---", "", "由会议纪要助手生成；人工修改处以【人工核对修改】标注。", ""]
    filename = f"会议纪要_{meeting['id']}_{meeting['title']}.md"
    return filename, "\n".join(lines)

# ---------------------------------------------------------------- 历史记录（v0.8.5）


def list_history(db: Session, meeting_id: int, limit: int = 100) -> list[dict]:
    """这场会议的手动修改/删除记录，新的在上面。"""
    rows = db.scalars(
        select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(500)
    ).all()
    out: list[dict] = []
    for row in rows:
        detail = row.detail or {}
        if int(detail.get("meeting_id") or -1) != int(meeting_id):
            continue
        if row.biz_type == "MINUTES_ITEM" and row.action in ("UPDATE", "DELETE"):
            before = detail.get("before") or {}
            out.append(
                {
                    "id": row.id,
                    "action": row.action,
                    "at": row.created_at.isoformat() if row.created_at else "",
                    "item_type": before.get("item_type") or detail.get("item_type"),
                    "title": before.get("title") or detail.get("title") or "",
                    "content": before.get("content") or "",
                    "owner_name": before.get("owner_name"),
                    "due_date": before.get("due_date"),
                }
            )
        elif row.biz_type == "MINUTES" and row.action == "UPDATE_SUMMARY":
            out.append(
                {
                    "id": row.id,
                    "action": "SUMMARY",
                    "at": row.created_at.isoformat() if row.created_at else "",
                    "item_type": "SUMMARY",
                    "title": (detail.get("before") or "")[:60],
                    "content": detail.get("before") or "",
                    "owner_name": None,
                    "due_date": None,
                }
            )
        if len(out) >= limit:
            break
    return out


def delete_history(db: Session, history_id: int) -> dict:
    row = db.get(AuditLog, history_id)
    if not row:
        raise NotFound("历史记录")
    db.delete(row)
    db.commit()
    return {"deleted": history_id}

# ---------------------------------------------------------------- T2：语音转写（上传音频 → 逐字稿）
AUDIO_SUFFIXES = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".webm", ".aac", ".mp4"}
AUDIO_MAX_BYTES = 25 * 1024 * 1024


def _replace_document(db: Session, meeting: Meeting, content: str) -> None:
    """用新文本替换逐字稿（语音校对 / 补充录音），并重建分句。

    旧文本不丢：调用方先把原文存进 MeetingTranscript.original_content。
    """
    doc = db.scalar(select(MeetingDocument).where(MeetingDocument.meeting_id == meeting.id))
    if doc is None:
        db.add(MeetingDocument(meeting_id=meeting.id, content=content,
                               content_hash=content_hash(content), char_count=len(content)))
    else:
        doc.content = content
        doc.content_hash = content_hash(content)
        doc.char_count = len(content)
    db.execute(sa_delete(MeetingSegment).where(MeetingSegment.meeting_id == meeting.id))
    for seg in split_segments(content):
        db.add(MeetingSegment(meeting_id=meeting.id, seg_no=seg.seg_no, seg_key=seg.seg_key,
                              speaker=seg.speaker, text=seg.text,
                              char_start=seg.char_start, char_end=seg.char_end))


def list_audio(db: Session, meeting_id: int) -> list[dict]:
    """某场会议的音频列表（详情页播放用）。"""
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")
    rows = db.scalars(
        select(MeetingAudio).where(MeetingAudio.meeting_id == meeting_id).order_by(MeetingAudio.created_at)
    ).all()
    return [
        {
            "id": a.id,
            "filename": a.original_name,
            "size_bytes": a.size_bytes,
            "duration_s": round((a.duration_ms or 0) / 1000, 1),
            "status": a.status,
            "created_at": a.created_at.strftime("%Y-%m-%d %H:%M"),
            "url": f"/api/v1/meetings/{meeting_id}/audio/{a.id}/file",
        }
        for a in rows
    ]


def audio_file(db: Session, meeting_id: int, audio_id: int) -> tuple[Path, str]:
    """返回 (磁盘路径, 原始文件名)，路径必须在这台机器的数据目录里。"""
    row = db.get(MeetingAudio, audio_id)
    if not row or row.meeting_id != meeting_id:
        raise NotFound("音频")
    path = Path(row.stored_path)
    if not path.exists():
        raise ApiError("AUDIO_MISSING", "音频文件不在服务器上（可能已被清理）", 404)
    return path, row.original_name or path.name


def attach_audio(db: Session, meeting_id: int, filename: str, data: bytes, language: str = "zh",
                 speakers: int | None = None) -> dict:
    """保存音频 → 本地转写 → 存一版逐字稿 → 同步到会议原文。

    失败不糟蹋东西：转写失败只把音频标 FAILED，原有逐字稿和整理结果都不动。
    """
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")
    suffix = Path(filename or "audio").suffix.lower()
    if suffix not in AUDIO_SUFFIXES:
        raise ApiError("AUDIO_TYPE", f"不支持的音频格式 {suffix or '(无后缀)'}，请上传：{'、'.join(sorted(AUDIO_SUFFIXES))}", 400)
    if not data:
        raise ApiError("EMPTY_AUDIO", "音频是空的，请重新录制或换一个文件", 400)
    if len(data) > AUDIO_MAX_BYTES:
        raise ApiError("AUDIO_TOO_LARGE", f"音频超过 25MB（{len(data) // 1024 // 1024}MB），请压缩或只上传片段", 413)

    folder = settings.data_dir / "audio" / str(meeting.id)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    safe = re.sub(r"[^0-9A-Za-z_.-]", "_", Path(filename).stem)[:40] or "audio"
    stored = folder / f"{stamp}_{safe}{suffix}"
    stored.write_bytes(data)

    audio = MeetingAudio(meeting_id=meeting.id, original_name=filename or stored.name,
                         stored_path=str(stored), size_bytes=len(data), status="UPLOADED")
    db.add(audio)
    db.flush()
    try:
        result = asr.transcribe(stored, language=language, speakers=speakers)
    except asr.AsrError as exc:
        audio.status = "FAILED"
        db.commit()
        raise ApiError("ASR_FAILED", f"转写失败：{exc}", 503)
    text = (result.get("text") or "").strip()
    if not text:
        audio.status = "EMPTY"
        db.commit()
        raise ApiError("ASR_EMPTY", "没识别出文字：可能是静音，或音量太小，换一段录音试试", 400)

    rev = (db.scalar(select(func.max(MeetingTranscript.revision_no)).where(MeetingTranscript.meeting_id == meeting.id)) or 0) + 1
    transcript = MeetingTranscript(meeting_id=meeting.id, content=text, original_content=text,
                                   revision_no=rev, asr_model=str(result.get("model") or ""))
    db.add(transcript)
    audio.status = "TRANSCRIBED"
    audio.duration_ms = int(round(float(result.get("duration_s") or 0) * 1000))
    _replace_document(db, meeting, text)
    db.add(AuditLog(biz_type="meeting", biz_id=meeting.id, action="VOICE_TRANSCRIBE",
                    detail={"file": audio.original_name, "revision": rev,
                            "duration_s": result.get("duration_s"), "chars": len(text)}))
    db.commit()
    return {
        "audio_id": audio.id,
        "transcript_id": transcript.id,
        "revision_no": rev,
        "text": text,
        "segments": result.get("segments") or [],
        "duration_s": result.get("duration_s"),
        "model": result.get("model"),
        "cost_ms": result.get("cost_ms"),
        "speaker_count": result.get("speaker_count"),
    }


def get_transcript(db: Session, meeting_id: int, transcript_id: int) -> dict:
    """取一条逐字稿的完整内容（含 ASR 原文留底），供校对界面展示。"""
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")
    t = db.get(MeetingTranscript, transcript_id)
    if not t or t.meeting_id != meeting.id:
        raise NotFound("逐字稿版本")
    return {"id": t.id, "revision_no": t.revision_no, "content": t.content or "",
            "original_content": t.original_content or "",
            "corrected": bool(t.corrected), "confirmed": bool(t.confirmed),
            "asr_model": t.asr_model,
            "created_at": t.created_at.isoformat() if t.created_at else None}


def correct_transcript(db: Session, meeting_id: int, transcript_id: int, content: str,
                       confirm: bool = False) -> dict:
    """人工校对逐字稿：写入修正后的文本，原 ASR 结果留在 original_content。

    校对只改逐字稿本身，不自动重新整理；页面会提示用户再点「重新整理」。
    """
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")
    transcript = db.get(MeetingTranscript, transcript_id)
    if not transcript or transcript.meeting_id != meeting.id:
        raise NotFound("逐字稿版本")

    text = (content or "").strip()
    if not text:
        raise ApiError("TRANSCRIPT_EMPTY", "逐字稿不能为空，至少要保留会议内容", 400)
    if len(text) > 20000:
        raise ApiError("TRANSCRIPT_TOO_LONG", "逐字稿超过 2 万字，建议拆成多场会议", 400)

    before = len(transcript.content or "")
    if not transcript.original_content:
        transcript.original_content = transcript.content or ""
    transcript.content = text
    transcript.corrected = True
    transcript.confirmed = bool(confirm)
    _replace_document(db, meeting, text)
    db.add(AuditLog(biz_type="meeting", biz_id=meeting.id, action="TRANSCRIPT_CORRECT",
                    detail={"transcript_id": transcript.id,
                            "revision": transcript.revision_no,
                            "before_chars": before, "after_chars": len(text),
                            "confirmed": bool(confirm)}))
    db.commit()
    return {"id": transcript.id, "revision_no": transcript.revision_no, "chars": len(text),
            "corrected": True, "confirmed": bool(confirm)}


def list_transcripts(db: Session, meeting_id: int) -> list[dict]:
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")
    rows = db.scalars(select(MeetingTranscript).where(MeetingTranscript.meeting_id == meeting_id)
                      .order_by(MeetingTranscript.revision_no.desc())).all()
    return [{"id": t.id, "revision_no": t.revision_no, "chars": len(t.content or ""),
             "original_chars": len(t.original_content or ""),
             "corrected": bool(t.corrected), "confirmed": bool(t.confirmed),
             "asr_model": t.asr_model,
             "preview": (t.content or "").replace("\n", " ")[:50],
             "created_at": t.created_at.isoformat() if t.created_at else None} for t in rows]

"""15 张表（字段与取值按 docs/06 的参考表结构，别自己发明列名）。

设计要点：
- 可溯源：每条结论/问题/任务都带 quote + quote_seg_key + 字符偏移，指回原文。
- 建议与事实分离：AI 提的"任务建议"存 task_suggestion，人采纳后才进 task。
- 单用户：tenant_id / operator_id 一律 1，字段保留以便将来接多租户。
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


# ---------------------------------------------------------------- 项目
class Project(TimestampMixin, Base):
    __tablename__ = "project"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    tenant_id: Mapped[int] = mapped_column(Integer, default=1)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)


class ProjectMeeting(Base):
    """项目 ↔ 会议，seq 决定会议在项目里的先后顺序。"""

    __tablename__ = "project_meeting"
    __table_args__ = (
        UniqueConstraint("project_id", "meeting_id", name="uq_project_meeting"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id"))
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meeting.id"), unique=True)
    seq: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


# ---------------------------------------------------------------- 会议与原文
class Meeting(TimestampMixin, Base):
    __tablename__ = "meeting"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    meeting_date: Mapped[str] = mapped_column(String(40), default="")   # 原文怎么写就怎么存，不强行转日期
    participants: Mapped[list] = mapped_column(JSON, default=list)
    tenant_id: Mapped[int] = mapped_column(Integer, default=1)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)


class MeetingDocument(Base):
    """逐字稿正文。同一会议同一内容只存一份（unique meeting_id + content_hash）。"""

    __tablename__ = "meeting_document"
    __table_args__ = (
        UniqueConstraint("meeting_id", "content_hash", name="uq_meeting_document"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meeting.id"), index=True)
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class MeetingSegment(Base):
    """分句表：溯源的定位基础。seg_key 形如 S0001，char_start/end 是全文偏移。"""

    __tablename__ = "meeting_segment"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meeting.id"), index=True)
    seg_no: Mapped[int] = mapped_column(Integer)
    seg_key: Mapped[str] = mapped_column(String(16))
    speaker: Mapped[str] = mapped_column(String(50), default="")
    text: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


# ---------------------------------------------------------------- 音频与转写
class MeetingAudio(Base):
    __tablename__ = "meeting_audio"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meeting.id"), index=True)
    original_name: Mapped[str] = mapped_column(String(300), default="")
    stored_path: Mapped[str] = mapped_column(String(500), default="")
    checksum: Mapped[str] = mapped_column(String(64), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="UPLOADED")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class MeetingTranscript(Base):
    """ASR 结果与人工校对版本：corrected=True 表示人改过，original_content 留底。"""

    __tablename__ = "meeting_transcript"
    __table_args__ = (
        UniqueConstraint("meeting_id", "revision_no", name="uq_transcript_revision"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meeting.id"), index=True)
    content: Mapped[str] = mapped_column(Text)
    original_content: Mapped[str] = mapped_column(Text, default="")
    revision_no: Mapped[int] = mapped_column(Integer, default=1)
    corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    asr_model: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


# ---------------------------------------------------------------- T1 结果
class Minutes(TimestampMixin, Base):
    __tablename__ = "minutes"
    __table_args__ = (
        UniqueConstraint("meeting_id", "revision_no", name="uq_minutes_revision"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    analysis_id: Mapped[int | None] = mapped_column(ForeignKey("meeting_analysis.id"), nullable=True, index=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meeting.id"), index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    summary_source_refs: Mapped[list] = mapped_column(JSON, default=list)
    revision_no: Mapped[int] = mapped_column(Integer, default=1)
    prompt_version: Mapped[str] = mapped_column(String(20), default="v1")
    model: Mapped[str] = mapped_column(String(80), default="")
    origin: Mapped[str] = mapped_column(String(10), default="AI")
    saved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dirty: Mapped[bool] = mapped_column(Boolean, default=True)


class MinutesItem(TimestampMixin, Base):
    """一条结论 / 一个问题 / 一个任务。三类的共同字段放这里，差异靠 item_type 区分。"""

    __tablename__ = "minutes_item"
    __table_args__ = (
        Index("ix_minutes_item_minutes_type", "minutes_id", "item_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    minutes_id: Mapped[int] = mapped_column(ForeignKey("minutes.id"), index=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meeting.id"), index=True)
    item_type: Mapped[str] = mapped_column(String(20))            # CONCLUSION / QUESTION / ACTION
    title: Mapped[str] = mapped_column(String(300))               # 一句话（列表上显示）
    content: Mapped[str] = mapped_column(Text, default="")        # 细节（可展开）
    content_status: Mapped[str] = mapped_column(String(20), default="CONFIRMED")
    owner_name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    owner_status: Mapped[str | None] = mapped_column(String(20), nullable=True)   # CONFIRMED / RELATIVE / NULL
    due_date: Mapped[str | None] = mapped_column(String(40), nullable=True)
    due_date_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quote: Mapped[str] = mapped_column(Text, default="")           # 原文片段
    quote_seg_key: Mapped[str] = mapped_column(String(16), default="")
    quote_char_start: Mapped[int] = mapped_column(Integer, default=-1)
    quote_char_end: Mapped[int] = mapped_column(Integer, default=-1)
    trace_status: Mapped[str] = mapped_column(String(20), default="UNVERIFIED")  # OK/PARTIAL/UNVERIFIED
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    origin: Mapped[str] = mapped_column(String(10), default="AI")   # AI / MANUAL
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sort_no: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="CONFIRMED")


# ---------------------------------------------------------------- T2 结果
class MeetingAnalysis(TimestampMixin, Base):
    """一次分析的运行记录。status 挂这里，不挂 meeting（见 docs/06 第四节）。"""

    __tablename__ = "meeting_analysis"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meeting.id"), index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("project.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="PENDING")  # PENDING/RUNNING/DONE/FAILED
    provider: Mapped[str] = mapped_column(String(20), default="mock")
    model: Mapped[str] = mapped_column(String(80), default="")
    prompt_version: Mapped[str] = mapped_column(String(20), default="v1")
    facts: Mapped[list] = mapped_column(JSON, default=list)
    update_count: Mapped[int] = mapped_column(Integer, default=0)
    new_count: Mapped[int] = mapped_column(Integer, default=0)
    trace_ok: Mapped[int] = mapped_column(Integer, default=0)
    trace_partial: Mapped[int] = mapped_column(Integer, default=0)
    trace_unverified: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str] = mapped_column(Text, default="")
    cost_ms: Mapped[int] = mapped_column(Integer, default=0)
    token_in: Mapped[int] = mapped_column(Integer, default=0)
    token_out: Mapped[int] = mapped_column(Integer, default=0)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 项目级汇总（T2：把多场会议的结果揉成一份项目状态）
    project_status: Mapped[str] = mapped_column(String(30), default="")
    project_summary: Mapped[str] = mapped_column(Text, default="")
    project_new_count: Mapped[int] = mapped_column(Integer, default=0)
    project_update_count: Mapped[int] = mapped_column(Integer, default=0)
    project_open_count: Mapped[int] = mapped_column(Integer, default=0)


class TaskSuggestion(TimestampMixin, Base):
    """AI 的任务建议：单独存，人工采纳后才变成 task。"""

    __tablename__ = "task_suggestion"
    __table_args__ = (
        UniqueConstraint("analysis_id", "fingerprint", name="uq_suggestion_fingerprint"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("meeting_analysis.id"), index=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meeting.id"), index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("project.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(10), default="NEW")        # NEW / UPDATE
    stage: Mapped[str] = mapped_column(String(10), default="MEETING")   # MEETING / PROJECT
    decision: Mapped[str] = mapped_column(String(10), default="PENDING")  # PENDING/ACCEPTED/REJECTED
    confirmation_type: Mapped[str | None] = mapped_column(String(10), nullable=True)  # AUTO/MANUAL
    fingerprint: Mapped[str] = mapped_column(String(40), default="")
    proposed_title: Mapped[str] = mapped_column(String(300), default="")
    proposed_content: Mapped[str] = mapped_column(Text, default="")
    proposed_owner_name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    proposed_due_date: Mapped[str | None] = mapped_column(String(40), nullable=True)
    quote: Mapped[str] = mapped_column(Text, default="")
    quote_seg_key: Mapped[str] = mapped_column(String(16), default="")
    quote_char_start: Mapped[int] = mapped_column(Integer, default=-1)
    quote_char_end: Mapped[int] = mapped_column(Integer, default=-1)
    rationale: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    applied_task_id: Mapped[int | None] = mapped_column(ForeignKey("task.id"), nullable=True)


class Task(TimestampMixin, Base):
    __tablename__ = "task"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id"), index=True)
    code: Mapped[str] = mapped_column(String(20), default="")          # T-001
    title: Mapped[str] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text, default="")
    owner_name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    due_date: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="TODO")    # TODO/DOING/DONE
    confirmation_type: Mapped[str] = mapped_column(String(10), default="AUTO")
    source_meeting_id: Mapped[int | None] = mapped_column(ForeignKey("meeting.id"), nullable=True)
    last_meeting_id: Mapped[int | None] = mapped_column(ForeignKey("meeting.id"), nullable=True)
    quote: Mapped[str] = mapped_column(Text, default="")
    tenant_id: Mapped[int] = mapped_column(Integer, default=1)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)


class TaskEvent(Base):
    """任务变更事件：谁（哪场会议）把什么改成了什么。"""

    __tablename__ = "task_event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("task.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(20))     # CREATED/STATUS_CHANGED/UPDATED/CANCELLED
    confirmation_type: Mapped[str] = mapped_column(String(10), default="AUTO")
    from_values: Mapped[dict] = mapped_column(JSON, default=dict)
    to_values: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str] = mapped_column(Text, default="")
    quote: Mapped[str] = mapped_column(Text, default="")
    operator_id: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


# ---------------------------------------------------------------- 留痕
class LlmCallLog(Base):
    __tablename__ = "llm_call_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trace_id: Mapped[str] = mapped_column(String(40), default="")
    scene: Mapped[str] = mapped_column(String(40), default="")
    request_body: Mapped[str] = mapped_column(Text, default="")
    token_in: Mapped[int] = mapped_column(Integer, default=0)
    token_out: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    biz_type: Mapped[str] = mapped_column(String(40))
    biz_id: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    operator_id: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class MeetingMaterial(Base):
    """会议附加材料（上传的 txt/md/docx/pdf 抽取出的纯文本），供多材料问答使用。"""

    __tablename__ = "meeting_material"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meeting.id"), index=True)
    filename: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


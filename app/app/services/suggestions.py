"""跨会议任务差异建议（T2 第三条，S2）。

做什么：新一场会整理完，拿它的行动项/结论跟项目里**已有任务**比，产出四类建议：
- 完成（任务上一场还是待办，这场说"已经定了/测过了"）
- 取消（这场说"不做了/取消"）
- 更新（负责人或截止时间变了）
- 新增（这场新出现、项目里没有的事）

铁律：
- 建议只写 task_suggestion，**默认 PENDING，绝不直接改 task**；
- 每条都带原文依据（quote + 句子编号 + 字符区间）和一句人话理由；
- 同一场会重复分析，按 fingerprint 去重，不会一条建议变两条。
"""
from __future__ import annotations

import hashlib
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (Meeting, ProjectMeeting, Task, TaskEvent,
                           TaskSuggestion)
from app.errors import ApiError
from app.services import tasks as task_svc

# 这些话出现，通常意味着"这件事有结果了"
import re

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

DONE_MARKERS = ("已经", "已完成", "完成了", "定了", "定稿", "定下来", "测过", "测好了",
                "搞定", "结束", "上线", "交付", "解决了", "确定下来", "已经好", "签了", "弄好了",
                "已发", "已更新", "已确认", "已改", "已测", "已定", "确认到场", "落实了")
# 这些话出现，通常意味着"这件事不做了"
CANCEL_MARKERS = ("不做了", "取消了", "不搞了", "暂停", "先不做", "不再做", "放弃")

STOP = set(" \t\r\n，。、；：！？（）()【】[]“”\"'的了吧呢啊是在把给对就还也都和与及或一个这那有要会能可不没有")


def _norm(text: str) -> str:
    return "".join(ch for ch in (text or "") if ch not in STOP)


def _grams(text: str) -> set[str]:
    t = _norm(text)
    return {t[i:i + 2] for i in range(len(t) - 1)} if len(t) >= 2 else ({t} if t else set())


def _score(item_text: str, task_title: str) -> int:
    return len(_grams(item_text) & _grams(task_title))


def _hit(text: str, markers) -> str | None:
    for m in markers:
        if m in (text or ""):
            return m
    return None


def _fp(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:40]


def _pending_count(db: Session, project_id: int) -> int:
    from sqlalchemy import func
    return db.scalar(select(func.count()).where(
        TaskSuggestion.project_id == project_id, TaskSuggestion.decision == "PENDING")) or 0


def _open_tasks(db: Session, project_id: int, exclude_meeting: int) -> list[Task]:
    """项目里还没完成、且不是本场会议自己同步出来的任务。"""
    return list(db.scalars(
        select(Task).where(
            Task.project_id == project_id,
            Task.deleted.is_(False),
            Task.status.in_(["TODO", "DOING"]),
            # 本场会议自己同步出来的任务不算"上一场遗留"，否则会建议"完成"自己
            Task.source_meeting_id != exclude_meeting,
        ).order_by(Task.id)
    ))


VERB_NOISE = "负责确认准备联系跟进安排提交反馈统计整理通知落实更新收集处理去来把给就还也"
# 时间/口头语：不参与"是不是同一件事"的判断（"明天发群里"这种到处都有）
FILLER = ("明天", "今天", "后天", "昨天", "下周", "本周", "这周", "晚上", "上午", "下午", "中午",
          "群里", "群里了", "大家", "一下", "先记着", "回头", "看看", "过一下", "发群")


def _core(title: str, owner: str | None) -> str:
    """任务名的"核心词"：去掉负责人和常见动词，剩下来的名词才用来比对。"""
    t = title or ""
    if owner:
        t = t.replace(owner, "")
    for ch in VERB_NOISE:
        t = t.replace(ch, "")
    for w in FILLER:
        t = t.replace(w, "")
    return t.strip()


def _pick(items: list[dict], task: Task) -> dict | None:
    """在本次会议条目里，找和这条任务最像的一条（结论也算，用于识别"已经定了"）。"""
    core = _core(task.title, task.owner_name)
    core_grams = _grams(core)
    if not core_grams:
        return None
    scored: list[tuple[int, dict]] = []
    for it in items:
        text = f"{it.get('title') or ''} {it.get('content') or ''}"
        hit = len(_grams(text) & core_grams)
        if not hit:
            continue
        if task.owner_name and it.get("owner_name") == task.owner_name:
            hit += 1          # 负责人相同，算半个证据
        scored.append((hit, it))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    best_score, best = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0
    # 门槛：要么共享 >=2 个词，要么唯一命中（避免"谁都像"时乱配）
    if best_score >= 2 or best_score > second:
        return best
    return None


def generate(db: Session, meeting_id: int, analysis_id: int, items: list[dict]) -> int:
    """生成建议，返回新建条数。只在会议属于某个项目时工作。"""
    pid = db.scalar(select(ProjectMeeting.project_id).where(ProjectMeeting.meeting_id == meeting_id))
    if not pid:
        return 0
    meeting = db.get(Meeting, meeting_id)
    if meeting is None:
        return 0

    tasks = _open_tasks(db, pid, meeting_id)
    used: set[int] = set()
    drafts: list[dict] = []

    # 1) 已有任务 → 完成 / 取消 / 更新
    for task in tasks:
        it = _pick(items, task)
        if it is None:
            continue
        text = f"{it.get('title') or ''} {it.get('content') or ''}"
        done = _hit(text, DONE_MARKERS)
        cancel = _hit(text, CANCEL_MARKERS)
        if cancel:
            drafts.append(dict(kind="UPDATE", action="CANCEL", task=task, item=it,
                               rationale=f"本场说“{cancel}”，上一场的任务还没完成 → 建议改为「已取消」"))
        elif done:
            drafts.append(dict(kind="UPDATE", action="COMPLETE", task=task, item=it,
                               rationale=f"本场说“{done}”，而这条任务上一场还是「{task.status}」→ 建议标记完成"))
        else:
            fields = {}
            if it.get("owner_name") and it.get("owner_status") == "CONFIRMED" and it["owner_name"] != task.owner_name:
                fields["owner_name"] = it["owner_name"]
            # 截止时间只在拿到规范日期（YYYY-MM-DD）时才建议改，"明天/下周"这类原文不写进任务
            if it.get("due_date") and _ISO_DATE.match(it["due_date"]) and it["due_date"] != task.due_date:
                fields["due_date"] = it["due_date"]
            if fields:
                drafts.append(dict(kind="UPDATE", action="UPDATE", task=task, item=it, fields=fields,
                                   rationale="负责人/截止时间有变化 → 建议更新，确认后才改"))
        used.add(task.id)

    # 2) 本场新出现、项目里没有的行动项 → 新增
    for it in items:
        if it.get("item_type") != "ACTION":
            continue
        text = f"{it.get('title') or ''} {it.get('content') or ''}"
        if _hit(text, CANCEL_MARKERS):
            continue
        core_grams = _grams(_core(it.get("title") or "", it.get("owner_name")))
        same = False
        for t in tasks:
            inter = len(core_grams & _grams(_core(t.title, t.owner_name)))
            if inter >= 2 or (inter >= 1 and t.owner_name and t.owner_name == it.get("owner_name")):
                same = True
                break
        if same:
            continue
        drafts.append(dict(kind="NEW", action="CREATE", task=None, item=it,
                           rationale="这条行动项在前几场没出现过 → 建议新建任务"))

    created = 0
    for d in drafts:
        it = d["item"]
        task = d["task"]
        if d["kind"] == "NEW":
            fp = _fp(meeting_id, "NEW", it.get("title"), it.get("owner_name"))
            title = (it.get("title") or "")[:300]
            content = it.get("content") or ""
            owner = it.get("owner_name")
            due = it.get("due_date")
        else:
            fp = _fp(meeting_id, "UPDATE", task.id, d["action"], d.get("fields"))
            title = task.title
            content = task.content or ""
            owner = d.get("fields", {}).get("owner_name", task.owner_name)
            due = d.get("fields", {}).get("due_date", task.due_date)

        # 同一场会重复分析：新的 analysis_id 会变，但建议不能翻倍
        exists = db.scalar(select(TaskSuggestion).where(
            TaskSuggestion.meeting_id == meeting_id, TaskSuggestion.fingerprint == fp))
        if exists:
            continue
        db.add(TaskSuggestion(
            analysis_id=analysis_id,
            meeting_id=meeting_id,
            project_id=pid,
            kind=d["kind"],
            stage="MEETING",
            decision="PENDING",
            fingerprint=fp,
            proposed_title=title,
            proposed_content=content,
            proposed_owner_name=owner,
            proposed_due_date=due,
            quote=(it.get("quote") or "")[:2000],
            quote_seg_key=it.get("quote_seg_key") or "",
            quote_char_start=int(it.get("quote_char_start") or -1),
            quote_char_end=int(it.get("quote_char_end") or -1),
            rationale=d["rationale"][:500],
            confidence=float(it.get("confidence") or 0.7),
            applied_task_id=(task.id if task is not None else None),
        ))
        created += 1
    if created:
        db.commit()
    return created


def _action_of(row: TaskSuggestion) -> str:
    """从 rationale/字段里还原动作类型，前端要显示「完成 / 取消 / 更新 / 新增」。"""
    r = row.rationale or ""
    if "已取消" in r:
        return "CANCEL"
    if "标记完成" in r:
        return "COMPLETE"
    if row.kind == "NEW":
        return "CREATE"
    return "UPDATE"


def to_dict(db: Session, row: TaskSuggestion, tasks: dict[int, Task] | None = None) -> dict:
    task = (tasks or {}).get(row.applied_task_id or -1)
    action = _action_of(row)
    return {
        "id": row.id,
        "kind": row.kind,
        "action": action,
        "action_label": {"CREATE": "新增", "COMPLETE": "完成", "CANCEL": "取消", "UPDATE": "更新"}[action],
        "title": row.proposed_title,
        "content": row.proposed_content,
        "owner_name": row.proposed_owner_name,
        "due_date": row.proposed_due_date,
        "rationale": row.rationale,
        "quote": row.quote,
        "quote_seg_key": row.quote_seg_key,
        "quote_char_start": row.quote_char_start,
        "quote_char_end": row.quote_char_end,
        "confidence": row.confidence,
        "decision": row.decision,
        "meeting_id": row.meeting_id,
        "applied_task_id": row.applied_task_id,
        "applied_task_title": task.title if task else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def list_for_meeting(db: Session, meeting_id: int) -> dict:
    rows = list(db.scalars(select(TaskSuggestion).where(TaskSuggestion.meeting_id == meeting_id)
                           .order_by(TaskSuggestion.id)))
    tasks = {t.id: t for t in db.scalars(select(Task)).all()}
    items = [to_dict(db, r, tasks) for r in rows]
    return {"items": items, "pending": sum(1 for r in rows if r.decision == "PENDING")}


def list_for_project(db: Session, project_id: int) -> dict:
    rows = list(db.scalars(select(TaskSuggestion).where(TaskSuggestion.project_id == project_id)
                           .order_by(TaskSuggestion.id.desc())))
    tasks = {t.id: t for t in db.scalars(select(Task)).all()}
    items = [to_dict(db, r, tasks) for r in rows]
    return {"items": items, "pending": sum(1 for r in rows if r.decision == "PENDING")}


# ------------------------------------------------------------------ S3：采纳 / 忽略
def _get(db: Session, suggestion_id: int) -> TaskSuggestion:
    row = db.get(TaskSuggestion, suggestion_id)
    if row is None:
        raise ApiError("SUGGESTION_NOT_FOUND", "建议不存在", 404)
    return row


def _next_code(db: Session, project_id: int) -> str:
    codes = db.scalars(select(Task.code).where(Task.project_id == project_id)).all()
    nums = [int(c[2:]) for c in codes if c and c.startswith("T-") and c[2:].isdigit()]
    return f"T-{(max(nums) if nums else 0) + 1:03d}"


def _close_siblings(db: Session, row: TaskSuggestion) -> None:
    """同一个任务还有别的待确认建议时一并关掉，避免用户重复点。"""
    if not row.applied_task_id:
        return
    for other in db.scalars(select(TaskSuggestion).where(
            TaskSuggestion.applied_task_id == row.applied_task_id,
            TaskSuggestion.id != row.id,
            TaskSuggestion.decision == "PENDING")).all():
        other.decision = "REJECTED"
        other.confirmation_type = "AUTO"


def accept(db: Session, suggestion_id: int, note: str = "") -> dict:
    """采纳建议：这里才真正写任务表，并留一条 task_event。"""
    row = _get(db, suggestion_id)
    if row.decision != "PENDING":
        raise ApiError("SUGGESTION_NOT_PENDING", f"这条建议已经处理过了（{row.decision}）", 400)

    action = _action_of(row)
    task: Task | None = None

    if action == "CREATE":
        pid = row.project_id or task_svc.project_of(db, row.meeting_id)
        task = Task(
            project_id=pid,
            code=_next_code(db, pid),
            title=(row.proposed_title or "")[:300],
            content=(row.proposed_content or row.proposed_title or "")[:2000],
            owner_name=row.proposed_owner_name,
            due_date=row.proposed_due_date,
            status="TODO",
            confirmation_type="MANUAL",
            source_meeting_id=row.meeting_id,
            last_meeting_id=row.meeting_id,
            quote=row.quote,
        )
        db.add(task)
        db.flush()
        db.add(TaskEvent(task_id=task.id, event_type="CREATED", confirmation_type="MANUAL",
                         from_values={}, to_values={"title": task.title, "owner_name": task.owner_name},
                         note=f"采纳跨会议建议 #{row.id}" + (f"：{note}" if note else ""),
                         quote=row.quote))
    else:
        if not row.applied_task_id:
            raise ApiError("SUGGESTION_TASK_MISSING", "这条建议没有关联任务，无法采纳", 400)
        payload: dict = {"note": f"采纳跨会议建议 #{row.id}" + (f"：{note}" if note else "")}
        if action == "COMPLETE":
            payload["status"] = "DONE"
        elif action == "CANCEL":
            payload["status"] = "CANCELLED"
        else:
            if row.proposed_owner_name:
                payload["owner_name"] = row.proposed_owner_name
            if row.proposed_due_date:
                payload["due_date"] = row.proposed_due_date
        task_svc.update_task(db, row.applied_task_id, payload)
        task = db.get(Task, row.applied_task_id)

    row.decision = "ACCEPTED"
    row.confirmation_type = "MANUAL"
    if task is not None:
        row.applied_task_id = task.id
    _close_siblings(db, row)
    db.commit()
    db.refresh(row)
    return to_dict(db, row)


def reject(db: Session, suggestion_id: int, note: str = "") -> dict:
    """忽略建议：只标记 REJECTED，任务表一个字不动。"""
    row = _get(db, suggestion_id)
    if row.decision != "PENDING":
        raise ApiError("SUGGESTION_NOT_PENDING", f"这条建议已经处理过了（{row.decision}）", 400)
    row.decision = "REJECTED"
    row.confirmation_type = "MANUAL"
    if note:
        row.rationale = (row.rationale or "")[:400] + f"（忽略原因：{note[:80]}）"
    db.commit()
    db.refresh(row)
    return to_dict(db, row)

"""Mock 模型：没有 Key 时的兜底，用规则从逐字稿里抽"结论 / 待确认 / 任务"。

它不是随便编的：
- 每条结果都必须来自原文里的某一句话（quote 就是那句话），所以溯源照样能验；
- 宁可标"待确认"，也不替用户猜负责人和时间（对应验收标准"不编造"）；
- 真实模型接入后，这个文件不参与运行，但测试里继续用它保证离线可测。
"""
from __future__ import annotations

import re
import time

from app.services.provider.base import AnalysisResult, BaseProvider
from app.services.segmenter import SPEAKER_RE, Segment

# 明确"还没决定"的信号：宁可标待确认，也不要误报成结论
QUESTION_HINTS = [
    "待定", "还没定", "没定", "未定", "不确定", "没确定", "待确认", "再议",
    "先挂着", "看人手", "回头再说", "再商量", "待回复", "还没回", "待落实",
    "先记着", "先记下来", "后面再说", "下次再", "再说吧", "到时候看", "看情况",
    "没谈", "等回复", "是否", "要不要", "谁弄", "谁负责", "还做吗", "定吗",
]
# 只有这些"未决"措辞才压过"不做了"这种明确决定
SOFT_UNDECIDED = ["待定", "再议", "还没", "先挂着", "先记着", "看情况", "再商量", "待确认"]
CANCEL_WORDS = ["不做了", "不搞", "不录", "不办", "取消", "不用了", "不参加"]

ACTION_VERBS = [
    "负责", "联系", "确认", "准备", "提交", "反馈", "出个", "做一个", "安排", "跟进",
    "催", "整理", "弄", "发我", "发给", "采购", "预订", "借", "测一下", "对接",
    "落实", "更新", "通知", "统计", "拉个", "定个", "排个", "提前", "弄好", "做完",
    "收集", "找", "拍", "改", "发", "问", "盯", "盘",
]
CONCLUSION_HINTS = [
    "定了", "就这么定", "确定", "通过了", "同意", "就按", "保持", "改成", "取消",
    "预算", "决定了", "拍板", "敲定", "定了啊", "定下来", "就这个", "确认了", "已经答应", "那就定", "就定", "定在", "先按",
]

TIME_RE = re.compile(
    r"(?:\d{1,2}\s*月\s*\d{1,2}\s*[号日]?\s*(?:之?前|以前)?)"
    r"|(?:(?:周|星期|礼拜)[一二三四五六日天](?:晚上|下午|上午)?(?:\d{1,2}点)?(?:半)?(?:之?前|以前)?)"
    r"|(?:今晚|明晚|明天|后天|大后天|下周[一二三四五六日天]?|这周|本周|月底|周末|今天)"
)
ABS_DATE_RE = re.compile(r"\d{1,2}\s*月\s*\d{1,2}\s*[号日]?")


def _clean(text: str) -> str:
    body = SPEAKER_RE.sub("", text).strip()
    return body.rstrip("。！？；… ")


def _has(text: str, words: list[str]) -> str | None:
    for w in words:
        if w in text:
            return w
    return None


def _has_any(text: str, words: list[str]) -> bool:
    return any(w in text for w in words)


def _find_owner(text: str, speaker: str) -> tuple[str | None, str | None]:
    """返回 (负责人, 状态)。CONFIRMED 明确指认 / None 待确认（绝不猜）。"""
    m = re.search(r"由\s*([\u4e00-\u9fa5]{2,3})\s*(?:负责|来|牵头)", text)
    if m:
        return m.group(1), "CONFIRMED"
    m = re.search(r"(?:让|叫|请)\s*([\u4e00-\u9fa5]{2,3})\s*(?:去|来|负责|弄|做)", text)
    if m:
        return m.group(1), "CONFIRMED"
    # "李航你收集一下" —— 姓名在前、"你"在后
    m = re.search(r"([\u4e00-\u9fa5]{2,3})\s*你\s*(?:来|去|负责|弄|做|收集|确认|准备|统计|拍|找|改|发|联系|跟进|整理|盯)", text)
    if m:
        return m.group(1), "CONFIRMED"
    if re.search(r"^我", text) and _has_any(text, ACTION_VERBS):
        return (speaker or None), ("CONFIRMED" if speaker else "RELATIVE")
    if re.search(r"(你来|你去|你负责|你弄|你安排|你确认|你统计|你收集)", text):
        return None, None   # "你"指向谁不明确 → 待确认，绝不瞎猜
    return None, None


def _find_due(text: str) -> tuple[str | None, str | None]:
    m = TIME_RE.search(text)
    if not m:
        return None, None
    raw = m.group(0)
    return raw, ("CONFIRMED" if ABS_DATE_RE.search(raw) else "RELATIVE")


def _title(body: str, limit: int = 40) -> str:
    body = body.strip("，,。 ")
    if len(body) <= limit:
        return body
    cut = body[:limit]
    for sep in ("，", ",", "  "):
        if sep in cut:
            cut = cut.split(sep)[0]
    return cut.strip("，,。 ")


def _classify(body: str) -> tuple[str, float, str] | None:
    """返回 (类型, 置信度, 理由)。判断顺序：问句 → 未决 → 待办 → 决定。"""
    if re.search(r"[?？]\s*$", body) or body.endswith(("吗", "呢")):
        return "QUESTION", 0.85, "原话是问句，还没有结论"
    if _has(body, QUESTION_HINTS):
        return "QUESTION", 0.85, "原文出现“是否/还没定/先记着”一类未决措辞"

    has_action = _has(body, ACTION_VERBS)
    has_time = bool(TIME_RE.search(body))
    owner, _ = _find_owner(body, "")
    if has_action and (has_time or owner or "一下" in body or re.search(r"[要得]", body)):
        return "ACTION", 0.80, "出现动作词，且能看到人/时间线索"

    hit = _has(body, CONCLUSION_HINTS)
    cancel = _has(body, CANCEL_WORDS)
    if (hit or cancel) and not _has(body, SOFT_UNDECIDED):
        return "CONCLUSION", 0.85, f"原文用“{hit or cancel}”明确表态"
    if hit and _has(body, SOFT_UNDECIDED):
        return "QUESTION", 0.8, "有表态词但也有未决措辞，按待确认处理"
    return None


def _answered_next(cleaned: list[str], idx: int) -> bool:
    """问句的下一句如果是"定了/是/对/不/没"开头，说明当场答复了，不再列为待确认。"""
    nxt = next((x for x in cleaned[idx + 1: idx + 3] if x), "")
    return bool(nxt) and nxt[:2] in (
        "定了", "是对", "对，", "是的", "没有", "不录", "不做", "不搞", "都测", "都确认", "两位", "正式",
    )


class MockProvider(BaseProvider):
    name = "mock"
    model = "rule-based"

    def chat(self, system: str, user: str) -> str:
        return _mock_chat(system, user)

    def analyze(self, transcript: str, segments: list[Segment], title: str) -> AnalysisResult:
        t0 = time.perf_counter()
        items: list[dict] = []
        cleaned = [_clean(seg.text) for seg in segments]
        for idx, seg in enumerate(segments):
            body = cleaned[idx]
            if len(body) < 4:
                continue
            cls = _classify(body)
            if not cls:
                continue
            item_type, confidence, rationale = cls
            # 纯闲聊/过渡句不算结果；问句后面紧接着回答的，说明当场已经有结论了
            if item_type in ("QUESTION", "CONCLUSION") and len(body) < 8:
                continue
            if item_type == "QUESTION" and _answered_next(cleaned, idx):
                continue
            owner, owner_status = _find_owner(body, seg.speaker)
            due, due_status = _find_due(body)
            if item_type == "QUESTION":
                owner, owner_status, due, due_status = None, None, None, None
            if item_type == "ACTION" and not (owner or due):
                continue   # 既没人也没时间，不算待办（多为口头语）
            items.append(
                {
                    "item_type": item_type,
                    "title": _title(body),
                    "content": body,
                    "owner_name": owner,
                    "owner_status": owner_status,
                    "due_date": due,
                    "due_date_status": due_status,
                    "quote": body,
                    "confidence": confidence,
                    "rationale": rationale,
                }
            )

        order = {"CONCLUSION": 0, "QUESTION": 1, "ACTION": 2}
        items.sort(key=lambda x: order[x["item_type"]])
        deduped: list[dict] = []
        seen: set[str] = set()
        for it in items:
            key = it["item_type"] + it["quote"][:20]
            if key in seen:
                continue
            seen.add(key)
            deduped.append(it)

        summary = self._summary(title, deduped, len(segments))
        cost = int((time.perf_counter() - t0) * 1000)
        return AnalysisResult(
            summary=summary, items=deduped, provider=self.name, model=self.model, cost_ms=cost
        )

    @staticmethod
    def _summary(title: str, items: list[dict], seg_count: int) -> str:
        c = [i["title"] for i in items if i["item_type"] == "CONCLUSION"]
        q = [i["title"] for i in items if i["item_type"] == "QUESTION"]
        a = [i["title"] for i in items if i["item_type"] == "ACTION"]
        parts = [f"本次会议（{title}）共整理出 {len(c)} 条已确定结论、{len(q)} 条待确认问题、{len(a)} 条待办任务。"]
        if c:
            parts.append("已确定：" + "；".join(c[:3]) + "。")
        if a:
            parts.append("待办：" + "；".join(a[:3]) + "。")
        if q:
            parts.append("仍需确认：" + "；".join(q[:2]) + "。")
        return "".join(parts)


def _mock_chat(system: str, user: str) -> str:
    """离线问答：从【材料片段】里挑和问题字面最像的两条，直接引用。"""
    import re

    question = ""
    m = re.search(r"【问题】\s*(.+)", user)
    if m:
        question = m.group(1).strip()
    lines = [ln.strip() for ln in user.splitlines() if ln.strip().startswith("[")]
    if not lines:
        return "材料里没有找到相关信息。"
    q_chars = set(re.findall(r"[\u4e00-\u9fff]", question))

    def score(line: str) -> int:
        return len(q_chars & set(line))

    ranked = sorted(lines, key=score, reverse=True)
    if score(ranked[0]) == 0:  # 一个字都没对上，不硬凑
        return "材料里没有找到相关信息。"
    best = [ln for ln in ranked[:2] if score(ln) > 0]
    parts = []
    for ln in best:
        tag = ln.split("]", 1)[0].lstrip("[")
        body = ln.split("]", 1)[1].strip(" ：")
        parts.append(f"根据材料：{body[:80]}{'…' if len(body) > 80 else ''}[{tag}]")
    return "；".join(parts)


"""真实模型（OpenAI 兼容协议）：DeepSeek / 硅基流动 / 百炼 / 方舟 / 智谱都能用。

只依赖 openai 官方 SDK；失败一律抛 ProviderError，由业务层转成友好提示 + 保留原文。
"""
from __future__ import annotations

import json
import time
from typing import Any

from app.config import settings
from app.services.provider.base import AnalysisResult, BaseProvider, ProviderError
from app.services.segmenter import Segment

PROMPT_VERSION = "v4"

SYSTEM_PROMPT = """你是会议纪要助手，只能依据给定的会议逐字稿整理，绝不能编造逐字稿里没有的信息。

输出 JSON（不要任何解释文字）：
{"summary": "会议摘要，120~260 字，连贯成段，不要分点", "items": [
 {"item_type": "CONCLUSION|QUESTION|ACTION",
  "title": "不超过30字的一句话",
  "content": "完整一点的描述",
  "owner_name": "负责人姓名，没有就 null",
  "owner_status": "CONFIRMED|RELATIVE|TBD|null",
  "due_date": "截止时间原文说法，没有就 null",
  "due_date_status": "CONFIRMED|RELATIVE|TBD|null",
  "quote": "支持这条结论的原文句子，必须逐字摘自逐字稿",
  "confidence": 0.0~1.0}
]}

摘要怎么写（summary）：
- 按"讨论了哪些议题 → 定了哪几件事（带上时间、地点、数字）→ 谁负责什么 → 还有什么没定"的顺序写成一段；
- 数字和日期照原文说，比如"预算 1200 元封顶""12 月 11 日下午两点到四点"；
- 不要罗列条目、不要写"本次会议主要讨论了……"这种空话，也不要评价会议开得好不好。

规则：
1. 只有逐字稿明确"定了/确定/通过/就按"的才算 CONCLUSION；"还没定/待确认/先记着/看情况"的必须算 QUESTION。
2. 任务（ACTION）分两种：①会上有人认领或被点名指派（"你负责""我来弄""陈晨你来"）；②明确说了某件具体事需要做，但没定谁做（"设备得提前测一下"），记 ACTION，owner_name 填 null。只是顺带叙述别人将来会做的日常安排（"手册行政会发群里""他们会通知"），不算任务，可归入结论或忽略；泛泛说"要安排人"而没落到具体动作的，算 QUESTION。
3. owner_name / due_date 原文没写就填 null，禁止推测或指定。状态跟着给清楚：原文说死了 → "CONFIRMED"；相对或模糊（"下周""周四晚上""回头""尽快"）→ "RELATIVE"；原文明确说"还没定/谁来负责没定/再商量" → 值填 null、状态填 "TBD"；原文完全没提 → 状态填 null。
4. quote 必须能在逐字稿中逐字找到，优先整句；找不到就别输出这条。
5. 每条结论/问题/任务分别最多 8 条，按原文顺序。
6. 逐字稿行首的 "1：/2：/3：" 是还没映射成人名的发言人编号。不要把数字当人名写进 owner_name，也不要凭空把它换成姓名；这种情况下负责人按"未确定"处理（owner_name 写 null）。"""


def _field_status(raw: object, value: object) -> str | None:
    """模型给的状态优先，只认白名单；没给就按"有值=已确定、没值=未提及"。"""
    st = str(raw or "").upper()
    if st in ("CONFIRMED", "RELATIVE", "TBD", "UNKNOWN"):
        return st
    return "CONFIRMED" if value else None


class LiveProvider(BaseProvider):
    name = "live"
    model = settings.llm_model

    def __init__(self) -> None:
        if not settings.llm_ready:
            raise ProviderError("未配置 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL")
        from openai import OpenAI

        self._client = OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout,
            max_retries=1,
        )

    def _request(self, messages: list[dict], begin_ms: float) -> tuple[str, Any]:
        """发一次请求，返回 (raw_text, usage)；任何异常都转成可读的 ProviderError。"""
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.1,
                response_format={"type": "json_object"},
            )
        except Exception as exc:  # 网络/鉴权/额度，全部归为可重试的失败
            raise ProviderError(f"模型调用失败：{type(exc).__name__}: {exc}") from exc
        return (resp.choices[0].message.content or "").strip(), getattr(resp, "usage", None)

    def _usage(self, usage: Any) -> tuple[int, int]:
        return (int(getattr(usage, "prompt_tokens", 0) or 0),
                int(getattr(usage, "completion_tokens", 0) or 0))

    def chat(self, system: str, user: str) -> str:
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
                temperature=0.1,
            )
        except Exception as exc:  # noqa: BLE001
            raise ProviderError(f"模型调用失败：{type(exc).__name__}: {exc}") from exc
        return (resp.choices[0].message.content or "").strip()

    def analyze(self, transcript: str, segments: list[Segment], title: str) -> AnalysisResult:
        t0 = time.perf_counter()
        user = f"会议标题：{title}\n\n会议逐字稿：\n{transcript}\n\n请按要求输出 JSON。"
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]
        raw, usage = self._request(messages, t0)
        tin, tout = self._usage(usage)
        try:
            data: Any = json.loads(raw)
        except json.JSONDecodeError:
            # 容错：把上次的坏输出和修复要求一起发回去，只重试 1 次（评委爱问"模型不听话怎么办"）
            repaired, usage2 = self._request(
                messages
                + [
                    {"role": "assistant", "content": raw[:4000]},
                    {"role": "user", "content": "上面不是合法 JSON。请只输出一个 JSON 对象，不要解释、不要 Markdown 代码块。"},
                ],
                t0,
            )
            tin += self._usage(usage2)[0]
            tout += self._usage(usage2)[1]
            try:
                data = json.loads(repaired)
            except json.JSONDecodeError as exc:
                raise ProviderError(
                    f"模型返回的不是合法 JSON（已自动修复重试 1 次）：{repaired[:200]}"
                ) from exc
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise ProviderError(f"模型返回结构不对：{raw[:200]}")

        items: list[dict] = []
        for raw_item in data["items"]:
            if not isinstance(raw_item, dict):
                continue
            item_type = str(raw_item.get("item_type", "")).upper()
            if item_type not in ("CONCLUSION", "QUESTION", "ACTION"):
                continue
            quote = str(raw_item.get("quote") or "").strip()
            if not quote:
                continue
            items.append(
                {
                    "item_type": item_type,
                    "title": str(raw_item.get("title") or quote)[:200],
                    "content": str(raw_item.get("content") or quote),
                    "owner_name": raw_item.get("owner_name") or None,
                    "owner_status": _field_status(raw_item.get("owner_status"), raw_item.get("owner_name")),
                    "due_date": raw_item.get("due_date") or None,
                    "due_date_status": _field_status(raw_item.get("due_date_status"), raw_item.get("due_date")),
                    "quote": quote,
                    "confidence": max(0.0, min(1.0, float(raw_item.get("confidence") or 0.8))),
                    "rationale": "模型依据原文提取",
                }
            )
        return AnalysisResult(
            summary=str(data.get("summary") or ""),
            items=items,
            provider=self.name,
            model=self.model,
            token_in=tin,
            token_out=tout,
            cost_ms=int((time.perf_counter() - t0) * 1000),
        )

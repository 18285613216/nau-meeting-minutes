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

PROMPT_VERSION = "v1"

SYSTEM_PROMPT = """你是会议纪要助手，只能依据给定的会议逐字稿整理，绝不能编造逐字稿里没有的信息。

输出 JSON（不要任何解释文字）：
{"summary": "两三句话概括这场会议", "items": [
 {"item_type": "CONCLUSION|QUESTION|ACTION",
  "title": "不超过30字的一句话",
  "content": "完整一点的描述",
  "owner_name": "负责人姓名，没有就 null",
  "due_date": "截止时间原文说法，没有就 null",
  "quote": "支持这条结论的原文句子，必须逐字摘自逐字稿",
  "confidence": 0.0~1.0}
]}

规则：
1. 只有逐字稿明确"定了/确定/通过/就按"的才算 CONCLUSION；"还没定/待确认/先记着/看情况"的必须算 QUESTION。
2. 有人在会上认领或明确指派了动作的才算 ACTION；只说"要安排人"但没指派的，算 QUESTION。
3. owner_name / due_date 原文没写就填 null，禁止推测或指定。
4. quote 必须能在逐字稿中逐字找到，优先整句；找不到就别输出这条。
5. 每条结论/问题/任务分别最多 8 条，按原文顺序。"""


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

    def analyze(self, transcript: str, segments: list[Segment], title: str) -> AnalysisResult:
        t0 = time.perf_counter()
        user = f"会议标题：{title}\n\n会议逐字稿：\n{transcript}\n\n请按要求输出 JSON。"
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}],
                temperature=0.1,
                response_format={"type": "json_object"},
            )
        except Exception as exc:  # 网络/鉴权/额度，全部归为可重试的失败
            raise ProviderError(f"模型调用失败：{type(exc).__name__}: {exc}") from exc

        raw = (resp.choices[0].message.content or "").strip()
        try:
            data: Any = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProviderError(f"模型没有返回合法 JSON：{raw[:200]}") from exc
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
                    "owner_status": ("CONFIRMED" if raw_item.get("owner_name") else None),
                    "due_date": raw_item.get("due_date") or None,
                    "due_date_status": ("CONFIRMED" if raw_item.get("due_date") else None),
                    "quote": quote,
                    "confidence": float(raw_item.get("confidence") or 0.8),
                    "rationale": "模型依据原文提取",
                }
            )
        usage = getattr(resp, "usage", None)
        return AnalysisResult(
            summary=str(data.get("summary") or ""),
            items=items,
            provider=self.name,
            model=self.model,
            token_in=int(getattr(usage, "prompt_tokens", 0) or 0),
            token_out=int(getattr(usage, "completion_tokens", 0) or 0),
            cost_ms=int((time.perf_counter() - t0) * 1000),
        )

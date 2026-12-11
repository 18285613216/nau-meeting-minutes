"""模型提供方抽象：mock 与真实模型必须返回同一种结构，前端/业务不用改一行。

结构：
{
  "summary": "……",
  "items": [
    {"item_type": "CONCLUSION|QUESTION|ACTION",
     "title": "一句话", "content": "细节",
     "owner_name": "李航"|null, "owner_status": "CONFIRMED|RELATIVE|null",
     "due_date": "12月5号之前"|null, "due_date_status": "CONFIRMED|RELATIVE|null",
     "quote": "原文片段", "confidence": 0.0~1.0, "rationale": "为什么这么判断"}
  ]
}
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.services.segmenter import Segment


class ProviderError(RuntimeError):
    """调用模型失败（网络/鉴权/返回不是 JSON）。上层负责转成友好提示并保留原文。"""


@dataclass
class AnalysisResult:
    summary: str
    items: list[dict] = field(default_factory=list)
    provider: str = "mock"
    model: str = ""
    token_in: int = 0
    token_out: int = 0
    cost_ms: int = 0


class BaseProvider:
    name = "base"
    model = ""

    def analyze(self, transcript: str, segments: list[Segment], title: str) -> AnalysisResult:
        raise NotImplementedError

    def chat(self, system: str, user: str) -> str:
        """自由问答（多材料问答用）：返回纯文本，不要求 JSON。"""
        raise NotImplementedError

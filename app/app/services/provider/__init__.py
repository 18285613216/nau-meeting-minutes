"""Provider 选择：有 Key 用真实模型，没 Key 用规则 mock，对外结构完全一致。"""
from __future__ import annotations

from app.config import settings
from app.services.provider.base import AnalysisResult, BaseProvider, ProviderError
from app.services.provider.mock import MockProvider


def get_provider() -> BaseProvider:
    if settings.llm_ready:
        from app.services.provider.live import LiveProvider

        try:
            return LiveProvider()
        except ProviderError:
            # 配置了但客户端起不来（例如 openai 包缺失）：退 mock，别让用户卡死
            return MockProvider()
    return MockProvider()


__all__ = ["get_provider", "AnalysisResult", "BaseProvider", "ProviderError", "MockProvider"]

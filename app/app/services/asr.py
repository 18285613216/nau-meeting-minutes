"""语音识别（T2）：本地 faster-whisper，CPU int8，无需任何密钥。

为什么选本地：比赛现场不一定有厂商 Key，且断网也能演示。
模型文件（约 480MB）第一次调用时自动下载，之后离线可用。
国内网络请先设置：HF_ENDPOINT=https://hf-mirror.com
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

# 必须在 import faster_whisper 之前设置，否则下载会走被墙的 huggingface.co
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

_MODEL_NAME = os.environ.get("WHISPER_MODEL", "small")
_MODEL_ROOT = os.environ.get("WHISPER_CACHE", str(Path.home() / ".cache" / "whisper_ct2"))

_lock = threading.Lock()
_model = None
_load_error: str | None = None


class AsrError(RuntimeError):
    """给人看的错误：调用方直接把 message 返回给前端。"""


def _get_model():
    global _model, _load_error
    if _model is not None:
        return _model
    with _lock:
        if _model is not None:
            return _model
        try:
            from faster_whisper import WhisperModel  # 延迟导入：没装也不影响主程序启动

            # 依赖兼容性预检：错误信息提前变成人能看懂的话，而不是一长串 TypeError
            import av

            major = int(str(av.__version__).split(".")[0])
            if major >= 17:
                raise AsrError(
                    f"PyAV {av.__version__} 与 faster-whisper 不兼容（av>=17 删除了 metadata_errors）。"
                    "修复：pip install av==15.1.0"
                )
            _model = WhisperModel(
                _MODEL_NAME, device="cpu", compute_type="int8", download_root=_MODEL_ROOT
            )
            _load_error = None
        except ImportError as exc:  # pragma: no cover - 环境问题
            raise AsrError("本机未安装 faster-whisper，请执行 pip install faster-whisper") from exc
        except Exception as exc:  # 下载失败、磁盘满、模型损坏……
            _load_error = f"语音模型加载失败：{type(exc).__name__}: {exc}"
            raise AsrError(_load_error) from exc
    return _model


def warmup() -> tuple[bool, str]:
    """启动时预热，返回 (是否就绪, 说明)。不抛异常，避免拖垮服务启动。"""
    try:
        t0 = time.perf_counter()
        _get_model()
        return True, f"ASR 就绪（{_MODEL_NAME}, int8, 预热 {time.perf_counter() - t0:.1f}s）"
    except AsrError as exc:
        return False, str(exc)


def transcribe(path: Path, language: str | None = "zh", speakers: int | None = None) -> dict:
    """转写整段音频。返回纯文本、分段、耗时——分段是后面做"按段溯源"的基础。"""
    model = _get_model()
    t0 = time.perf_counter()
    try:
        segments, info = model.transcribe(
            str(path),
            language=language or None,
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
        )
        items = [
            {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
            for s in segments
            if s.text.strip()
        ]
    except Exception as exc:
        raise AsrError(f"转写失败：{type(exc).__name__}: {exc}") from exc
    # 说话人编号（失败自动退化成单人，不影响出稿）
    from app.services import diarize

    units = items
    try:
        chunks = diarize.speech_chunks(diarize.load_pcm(path))
        if len(chunks) >= 2:
            merged = diarize.utterances_from_segments(items, chunks)
            if len(merged) >= 2:
                units = merged
    except Exception:  # noqa: BLE001 - 切句失败就用 whisper 原分段
        units = items
    result = diarize.assign_speakers(units, path, k_hint=speakers)
    items = result["segments"]
    numbered = diarize.format_numbered(items)
    plain = "".join(i["text"] for i in items)
    cost_ms = int((time.perf_counter() - t0) * 1000)
    return {
        "text": numbered,
        "plain_text": plain,
        "speaker_count": result.get("speaker_count"),
        "speaker_method": result.get("method"),
        "segments": items,
        "language": getattr(info, "language", language),
        "duration_s": round(getattr(info, "duration", 0.0) or 0.0, 2),
        "model": _MODEL_NAME,
        "cost_ms": cost_ms,
    }


def status() -> dict:
    return {"model": _MODEL_NAME, "device": "cpu", "compute_type": "int8", "loaded": _model is not None, "error": _load_error}

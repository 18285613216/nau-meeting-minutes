"""语音转写接口：POST /api/v1/asr （multipart/form-data，字段名 file）

容错规则（对应验收标准）：
- 空文件 / 不支持的后缀 → 400，明确说清怎么改，不返回 500
- 超过 25MB → 413，提示先压缩或分段
- 模型不可用 → 503，给出可执行的下一步（装依赖 / 配镜像），不吞异常
"""
from __future__ import annotations

import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Query, UploadFile

from app.config import settings
from app.envelope import fail, ok
from app.services import asr

router = APIRouter(prefix="/asr", tags=["语音"])

ALLOWED = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".webm", ".aac", ".mp4"}
MAX_BYTES = 25 * 1024 * 1024


@router.get("", summary="ASR 状态（模型是否已加载、用的哪个）")
async def asr_status():
    return ok(asr.status())


@router.post("", summary="上传音频转文字")
async def transcribe(
    file: UploadFile = File(..., description="mp3/wav/m4a 等，≤25MB"),
    language: str = Query("zh", description="语言代码，留空自动识别"),
    speakers: int | None = Query(None, ge=1, le=8, description="会议里有几个发言人（不填自动猜）"),
):
    name = file.filename or "audio"
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED:
        return fail(400, f"不支持的格式 {suffix or '(无后缀)'}，请上传：{'、'.join(sorted(ALLOWED))}")

    t0 = time.perf_counter()
    tmp_dir = settings.data_dir / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"upload_{uuid.uuid4().hex[:12]}{suffix}"
    size = 0
    try:
        with tmp.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    return fail(413, f"文件超过 25MB（已收到 {size // 1024 // 1024}MB），请压缩或只上传会议片段")
                out.write(chunk)
        if size == 0:
            return fail(400, "音频是空的，请重新录制或换一个文件")
        result = asr.transcribe(tmp, language=language or None, speakers=speakers)
        result["file"] = name
        result["upload_ms"] = int((time.perf_counter() - t0) * 1000)
        return ok(result)
    except asr.AsrError as exc:
        return fail(503, str(exc), {"hint": "pip install faster-whisper; 国内需设 HF_ENDPOINT=https://hf-mirror.com"})
    finally:
        tmp.unlink(missing_ok=True)
        await file.close()

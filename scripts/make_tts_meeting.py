"""生成一段"多人会议"演示音频（edge-tts 合成，4 个音色交替发言）。

用途：验证"说话人编号 + 人工映射"这条链路，也给 README 演示用。
需要联网（edge-tts 走微软在线合成）；生成后音频留在 samples/，离线可复用。
"""
from __future__ import annotations

import asyncio
import io
import sys
from pathlib import Path

import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from app.services.diarize import SR, load_pcm  # noqa: E402

VOICES = {
    "陈晨": "zh-CN-YunxiNeural",
    "王悦": "zh-CN-XiaoxiaoNeural",
    "赵宁": "zh-CN-YunyangNeural",
    "李航": "zh-CN-XiaoyiNeural",
}

LINES = [
    ("陈晨", "今天把分享会的事过一下，先定时间和场地。"),
    ("王悦", "时间就定十二月十一号下午两点到四点。"),
    ("赵宁", "场地我申请了教二楼三零一，能坐六十人。"),
    ("李航", "海报我这边出初稿，明天中午前发群里。"),
    ("陈晨", "预算按一千二封顶，别再买礼品了。"),
    ("王悦", "报名表今天下午六点发，先按六十人准备。"),
    ("赵宁", "设备测试需要投影和麦克风，谁来负责？"),
    ("李航", "设备我来测，周四晚上八点前给你反馈。"),
]


async def synth(text: str, voice: str) -> bytes:
    import edge_tts

    buf = io.BytesIO()
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk["type"] == "audio":
            buf.write(chunk["data"])
    return buf.getvalue()


def main() -> None:
    import tempfile

    pieces: list[np.ndarray] = []
    gap = np.zeros(int(0.6 * SR), dtype=np.float32)
    for who, text in LINES:
        data = asyncio.run(synth(text, VOICES[who]))
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as fh:
            fh.write(data)
            tmp = Path(fh.name)
        pieces.append(load_pcm(tmp))
        pieces.append(gap)
        tmp.unlink(missing_ok=True)
    audio = np.concatenate(pieces)
    out = ROOT / "samples" / "voice_meeting.wav"
    pcm16 = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm16.tobytes())
    print(f"wrote {out} {len(audio)/SR:.1f}s, lines={len(LINES)}")


if __name__ == "__main__":
    main()

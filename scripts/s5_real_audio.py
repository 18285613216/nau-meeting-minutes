"""S5：用用户提供的真实录音（4分53秒 mp3）跑一遍 ASR 流程，记录质量。"""
import json
import pathlib
import time
import urllib.parse
import urllib.request
import uuid

BASE = "http://127.0.0.1:8000"
AUDIO = pathlib.Path(r"C:\Users\CJY\Downloads\AI训练营-材料第三场会议的录音.mp3")


def api(path, data=None, method=None, raw=None, ctype="application/json"):
    url = BASE + path
    if raw is not None:
        req = urllib.request.Request(url, data=raw, method=method or "POST",
                                     headers={"Content-Type": ctype})
    elif data is not None:
        req = urllib.request.Request(url, data=json.dumps(data).encode(), method=method or "POST",
                                     headers={"Content-Type": ctype})
    else:
        req = urllib.request.Request(url, method=method or "GET")
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())


def upload(path, file_bytes, filename, field="file"):
    boundary = "----camp" + uuid.uuid4().hex
    body = b""
    body += f"--{boundary}\r\n".encode()
    body += f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'.encode()
    body += b"Content-Type: audio/mpeg\r\n\r\n" + file_bytes + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(BASE + path, data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def main():
    d = api("/api/v1/meetings", {"title": "真实录音测试：第三场会议", "meeting_date": "2026-12-11 15:00"}, raw=json.dumps(
        {"title": "真实录音测试：第三场会议", "meeting_date": "2026-12-11 15:00"}).encode())
    mid = d["data"]["id"]
    print("meeting", mid)

    t0 = time.time()
    up = upload(f"/api/v1/meetings/{mid}/audio", AUDIO.read_bytes(), AUDIO.name)
    print("upload:", up["message"], up.get("data", {}).get("audio_id"),
          round(up["data"].get("duration_s", 0), 1), "s", round(time.time() - t0, 1), "s")
    tid = up["data"]["transcript_id"]

    # 等待转写完成（同步接口可能已经转完）
    for _ in range(60):
        t = api(f"/api/v1/meetings/{mid}/transcripts/{tid}")["data"]
        if t["status"] in ("DONE", "FAILED"):
            break
        time.sleep(2)
    print("status:", t["status"], "speakers:", len(t.get("speakers") or []),
          "chars:", len((t.get("content") or "")))
    print("model:", t.get("asr_model"), "segments:", len(t.get("segments") or []))
    print("--- 前 600 字 ---")
    print((t.get("content") or "")[:600])
    pathlib.Path(r"D:\NAU-AI-Camp\evidence\real_audio_transcript.txt").write_text(
        t.get("content") or "", encoding="utf-8")
    print("saved evidence/real_audio_transcript.txt")


if __name__ == "__main__":
    main()

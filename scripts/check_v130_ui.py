"""v1.3.0 验证：发言人编号 + 映射表单 + 会议音频播放。

流程：
1. API 建会议（文本是"1：…"格式）→ 上传 37 秒四人会议音频（speakers=4）→ 重新整理；
2. 详情页应出现「会议音频」卡片，点播放后 currentTime 前进、按钮变暂停；
3. 新建弹窗里粘贴"1：…"文本，映射框出现，填人名点应用，文本被替换。
"""
from __future__ import annotations

import base64
import json
import pathlib
import subprocess
import tempfile
import time
import urllib.request

from websocket import create_connection

ROOT = pathlib.Path(r"D:\NAU-AI-Camp")
OUT = ROOT / "evidence"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
BASE = "http://127.0.0.1:8000"
PORT = 9241


def api(method, path, data=None, token=None, files=None):
    url = BASE + path
    headers = {"X-Region": "domestic", "X-Tenant": "t1-demo"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    if files is not None:
        boundary = "----camp"
        parts = []
        name, filename, content, ctype = files
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{filename}\"\r\nContent-Type: {ctype}\r\n\r\n".encode() + content + b"\r\n")
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def main():
    text = "1：今天把分享会的事过一下。\n2：时间定在十二月十一号。\n3：场地在教二楼三零一。"
    mid = api("POST", "/api/v1/meetings", {"content": text, "meeting_speakers": 4})["data"]["id"]
    audio = (ROOT / "samples/voice_meeting.wav").read_bytes()
    up = api("POST", f"/api/v1/meetings/{mid}/audio?speakers=4", files=("file", "voice_meeting.wav", audio, "audio/wav"))
    print("meeting", mid, "speakers", up["data"]["speaker_count"], "audio_id", up["data"]["audio_id"])
    audio_list = api("GET", f"/api/v1/meetings/{mid}/audio")["data"]
    print("audio list", [(a["id"], a["duration_s"], a["url"]) for a in audio_list])

    profile = tempfile.mkdtemp(prefix="camp-edge-")
    proc = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                             "--autoplay-policy=no-user-gesture-required",
                             f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    i = 1
    try:
        for _ in range(80):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
                break
            except Exception:
                time.sleep(0.3)

        def new_tab(url):
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?{url}", method="PUT")
            tab = json.loads(urllib.request.urlopen(req, timeout=10).read())
            return create_connection(tab["webSocketDebuggerUrl"], timeout=60, suppress_origin=True)

        # ---- 1) 详情页：音频播放 ----
        ws = new_tab(f"{BASE}/detail.html?id={mid}")
        state = {"mid": i}

        def send(conn, method, params=None):
            conn.send(json.dumps({"id": state["mid"], "method": method, "params": params or {}}))
            while True:
                m = json.loads(conn.recv())
                if m.get("id") == state["mid"]:
                    state["mid"] += 1
                    return m

        def js(conn, expr):
            r = send(conn, "Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
            return r.get("result", {}).get("result", {}).get("value")

        send(ws, "Page.enable")
        send(ws, "Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(100):
            if js(ws, "document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(2.0)
        print("audio card visible:", js(ws, "!document.querySelector('#audioCard').classList.contains('hidden')"))
        print("audio src:", js(ws, "document.querySelector('#audioEl').src"))
        js(ws, "document.querySelector('#audioPlay').click()")
        time.sleep(2.0)
        print("currentTime:", js(ws, "document.querySelector('#audioEl').currentTime"))
        print("button:", repr(js(ws, "document.querySelector('#audioPlay').textContent")))
        r = send(ws, "Page.captureScreenshot", {"format": "png"})
        (OUT / "v130_audio.png").write_bytes(base64.b64decode(r["result"]["data"]))
        print("saved v130_audio.png")
        ws.close()

        # ---- 2) 新建弹窗：映射 ----
        ws = new_tab(f"{BASE}/")
        state["mid"] = i + 100
        send(ws, "Page.enable")
        send(ws, "Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(100):
            if js(ws, "document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(1.0)
        sample = text
        js(ws, "document.querySelector('#btnNew').click()")
        time.sleep(0.4)
        js(ws, "(() => { const t=document.querySelector('#fContent'); t.value=%s; t.dispatchEvent(new Event('input',{bubbles:true})); })()" % json.dumps(sample))
        time.sleep(1.0)
        print("spkmap visible:", js(ws, "!document.querySelector('#spkMap').classList.contains('hidden')"))
        print("spk inputs:", js(ws, "[...document.querySelectorAll('#spkMap input')].map(i=>i.dataset.spk)"))
        js(ws, "(() => { const m={1:'陈晨',2:'王悦',3:'赵宁'}; document.querySelectorAll('#spkMap input').forEach(i=>{ i.value = m[i.dataset.spk] || ''; }); document.querySelector('#spkApply').click(); })()")
        time.sleep(0.6)
        print("text after map:", repr(js(ws, "document.querySelector('#fContent').value")))
        r = send(ws, "Page.captureScreenshot", {"format": "png"})
        (OUT / "v130_spkmap.png").write_bytes(base64.b64decode(r["result"]["data"]))
        print("saved v130_spkmap.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

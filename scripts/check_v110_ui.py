"""v1.1.0：语音输入闭环的真实操作截图（CDP 选文件 → 等转写 → 截图）。"""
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
WAV = str(ROOT / "samples" / "voice_demo.wav")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9225


def main():
    profile = tempfile.mkdtemp(prefix="camp-edge-")
    proc = subprocess.Popen([
        EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--no-first-run", f"--user-data-dir={profile}",
        f"--remote-debugging-port={PORT}", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mid = 1
    try:
        for _ in range(80):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
                break
            except Exception:
                time.sleep(0.3)
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?http://127.0.0.1:8000", method="PUT")
        tab = json.loads(urllib.request.urlopen(req, timeout=10).read())
        ws = create_connection(tab["webSocketDebuggerUrl"], timeout=120, suppress_origin=True)

        def call(method, params=None):
            nonlocal mid
            ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get("id") == mid:
                    mid += 1
                    return msg

        def js(expr):
            r = call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
            return r.get("result", {}).get("result", {}).get("value")

        def shot(name):
            r = call("Page.captureScreenshot", {"format": "png"})
            (OUT / name).write_bytes(base64.b64decode(r["result"]["data"]))

        def wait_for(expr, timeout=90):
            end = time.time() + timeout
            while time.time() < end:
                if js(expr):
                    return True
                time.sleep(0.5)
            return False

        call("Page.enable")
        call("DOM.enable")
        call("Runtime.enable")
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        wait_for("document.readyState==='complete'", 30)
        time.sleep(1.2)

        # --- 新建会议：选音频，等自动填好逐字稿
        js("document.querySelector('#btnNew').click()")
        time.sleep(0.4)
        node = call("Runtime.evaluate", {"expression": "document.querySelector('#fVoice')"})
        call("DOM.setFileInputFiles", {"files": [WAV], "objectId": node["result"]["result"]["objectId"]})
        ok = wait_for("(document.querySelector('#fContent').value||'').length > 10")
        print("index filled:", ok, "| chars:", js("(document.querySelector('#fContent').value||'').length"))
        print("title:", js("document.querySelector('#fTitle').value"))
        time.sleep(0.6)
        shot("v110_index_voice.png")

        # --- 详情页：补充录音
        call("Page.navigate", {"url": "http://127.0.0.1:8000/detail.html?id=21"})
        wait_for("document.readyState==='complete'", 30)
        time.sleep(1.5)
        js("document.querySelector('#btnVoice').click()")
        node = call("Runtime.evaluate", {"expression": "document.querySelector('#fVoice')"})
        call("DOM.setFileInputFiles", {"files": [WAV], "objectId": node["result"]["result"]["objectId"]})
        ok = wait_for("(document.querySelector('#toast')?.textContent||'').includes('版本') || (document.querySelector('#toast')?.textContent||'').includes('版')", 90)
        print("detail toast shown:", ok, "| toast:", js("document.querySelector('#toast')?.textContent||''"))
        time.sleep(0.4)
        shot("v110_detail_voice.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

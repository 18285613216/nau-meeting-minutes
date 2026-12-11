"""v0.8.3 截图：会议原文合并 + 截止时间换算成年月日。"""
import base64
import json
import pathlib
import subprocess
import tempfile
import time
import urllib.request

from websocket import create_connection

ROOT = pathlib.Path(r"D:\NAU-AI-Camp")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9223


def main():
    profile = tempfile.mkdtemp(prefix="camp-edge-")
    proc = subprocess.Popen([
        EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--no-first-run", f"--user-data-dir={profile}",
        f"--remote-debugging-port={PORT}", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mid = 1
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
                break
            except Exception:
                time.sleep(0.3)
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?http://127.0.0.1:8000/detail.html?id=1", method="PUT")
        tab = json.loads(urllib.request.urlopen(req, timeout=10).read())
        ws = create_connection(tab["webSocketDebuggerUrl"], timeout=90, suppress_origin=True)

        def call(method, params=None):
            nonlocal mid
            ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get("id") == mid:
                    mid += 1
                    return msg

        def js(expr):
            r = call("Runtime.evaluate", {"expression": expr, "returnByValue": True})
            return r.get("result", {}).get("result", {}).get("value")

        call("Page.enable")
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1250, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(80):
            if js("document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(1.2)
        # 点第一条，让上半部分显示原文
        js("document.querySelector('.item')?.click()")
        time.sleep(0.8)
        geo = js("JSON.stringify({side:document.querySelector('.side').getBoundingClientRect(), left:document.querySelector('.main-col').getBoundingClientRect(), trans:document.querySelector('#fullText').getBoundingClientRect()})")
        print("geo:", geo)
        got = js("Array.from(document.querySelectorAll('#actions .ft')).map(e=>e.textContent.trim()).join(' || ')")
        print("fields:", got)
        call("Page.bringToFront")
        r = call("Page.captureScreenshot", {"format": "png"})
        (ROOT / "evidence" / "v083_detail.png").write_bytes(base64.b64decode(r["result"]["data"]))
        # 再截一张全页，看右侧是否与行动项底部对齐
        h = js("document.body.scrollHeight")
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": min(int(h), 2600), "deviceScaleFactor": 1, "mobile": False})
        time.sleep(0.6)
        r = call("Page.captureScreenshot", {"format": "png"})
        (ROOT / "evidence" / "v083_detail_full.png").write_bytes(base64.b64decode(r["result"]["data"]))
        print("saved screenshots, page height", h)
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

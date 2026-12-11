"""v0.8.2：新建弹窗粘贴真实逐字稿，检查会议名称也自动填上，并截图。"""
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
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?http://127.0.0.1:8000", method="PUT")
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
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(80):
            if js("document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(1.0)

        content = (ROOT / "samples/meeting_01.txt").read_text(encoding="utf-8")
        js("document.querySelector('#btnNew').click()")
        time.sleep(0.4)
        js("(() => { const t=document.querySelector('#fContent'); t.value=%s; t.dispatchEvent(new Event('input',{bubbles:true})); })()"
           % json.dumps(content))
        time.sleep(1.8)
        print("title:", js("document.querySelector('#fTitle').value"))
        print("date :", js("document.querySelector('#fDate').value"))
        print("who  :", js("document.querySelector('#fParticipants').value"))
        call("Page.bringToFront")
        r = call("Page.captureScreenshot", {"format": "png"})
        (OUT / "v082_prefill.png").write_bytes(base64.b64decode(r["result"]["data"]))
        print("saved v082_prefill.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

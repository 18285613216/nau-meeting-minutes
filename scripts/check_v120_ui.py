"""v1.2.0 校对界面：打开有语音版本的会议 → 校对弹窗 → 改字保存 → 状态变已校对。"""
import base64
import json
import os
import pathlib
import subprocess
import tempfile
import time
import urllib.request

from websocket import create_connection

OUT = pathlib.Path(r"D:\NAU-AI-Camp\evidence")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9229
MEETING_ID = int(os.environ.get("MID", "21"))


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
        req = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/json/new?http://127.0.0.1:8000/detail.html?id={MEETING_ID}", method="PUT")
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
            r = call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
            res = r.get("result", {}).get("result", {})
            if res.get("subtype") == "error":
                print("JS ERROR:", res.get("description", "")[:300])
            return res.get("value")

        def shot(name):
            r = call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
            (OUT / name).write_bytes(base64.b64decode(r["result"]["data"]))
            print("saved", name)

        call("Page.enable")
        call("Runtime.enable")
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(80):
            if js("document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(2.5)

        print("ver:", js("document.querySelector('#srcVer').textContent"))
        print("btn visible:", js("!document.querySelector('#btnProof').classList.contains('hidden')"))
        shot("v120_detail_before.png")

        js("document.querySelector('#btnProof').click()")
        time.sleep(1.2)
        print("modal open:", js("!document.querySelector('#modalMask').classList.contains('hidden')"))
        print("textarea len:", js("document.querySelector('#proofText').value.length"))
        shot("v120_proof_modal.png")

        text = js("document.querySelector('#proofText').value")
        fixed = text.replace("晨晨", "陈晨").replace("王岳", "王悦").replace("三零一市", "301")
        js("(() => { const t=document.querySelector('#proofText'); t.value=%s; })()" % json.dumps(fixed))
        print("edited:", fixed[:40])
        js("document.querySelector('#modalOk').click()")
        time.sleep(3.0)
        print("toast:", js("document.querySelector('#toast')?.textContent || ''"))
        print("ver after:", js("document.querySelector('#srcVer').textContent"))
        shot("v120_detail_after.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

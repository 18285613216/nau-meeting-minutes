"""v1.7.0 截图：跨会议建议卡片 + 项目页待确认数。"""
import base64
import json
import pathlib
import subprocess
import tempfile
import time
import urllib.request

from websocket import create_connection

OUT = pathlib.Path(r"D:\NAU-AI-Camp\evidence")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
MID = int((pathlib.Path(r"D:\NAU-AI-Camp\.mid")).read_text().strip())


def main():
    prof = tempfile.mkdtemp(prefix="camp-edge-")
    port = 9247
    proc = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                             f"--user-data-dir={prof}", f"--remote-debugging-port={port}", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mid = 1
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2)
                break
            except Exception:
                time.sleep(0.3)
        req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?http://127.0.0.1:8000/detail.html?id={MID}", method="PUT")
        tab = json.loads(urllib.request.urlopen(req, timeout=10).read())
        ws = create_connection(tab["webSocketDebuggerUrl"], timeout=90, suppress_origin=True)

        def call(m, p=None):
            nonlocal mid
            ws.send(json.dumps({"id": mid, "method": m, "params": p or {}}))
            while True:
                r = json.loads(ws.recv())
                if r.get("id") == mid:
                    mid += 1
                    return r

        def js(e):
            return call("Runtime.evaluate", {"expression": e, "returnByValue": True})["result"]["result"].get("value")

        call("Page.enable")
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(80):
            if js("document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(2.0)
        print("panel hidden?", js("document.getElementById('sugPanel').classList.contains('hidden')"))
        print("count:", js("document.getElementById('nSug').textContent"))
        print("rows:", js("document.querySelectorAll('#sugList .sug').length"))
        print("first:", js("(document.querySelector('#sugList .sug')||{}).innerText"))
        # 让建议卡片露出、摘要滚动到顶部
        js("document.getElementById('itemsScroll').scrollTop = 0")
        call("Page.bringToFront")
        r = call("Page.captureScreenshot", {"format": "png"})
        (OUT / "v170_suggestions.png").write_bytes(base64.b64decode(r["result"]["data"]))
        print("saved v170_suggestions.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

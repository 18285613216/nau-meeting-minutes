"""v1.8.0 截图：建议卡片「采纳/忽略」+ 采纳后的任务变化。"""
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


def api(path):
    return json.loads(urllib.request.urlopen("http://127.0.0.1:8000" + path, timeout=10).read())["data"]


def main():
    print("tasks before:", [(t["id"], t["status"]) for t in api("/api/v1/tasks")["items"]])
    prof = tempfile.mkdtemp(prefix="camp-edge-")
    port = 9257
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

        def call(m, p=None, timeout=30):
            nonlocal mid
            ws.send(json.dumps({"id": mid, "method": m, "params": p or {}}))
            deadline = time.time() + timeout
            while time.time() < deadline:
                msg = json.loads(ws.recv())
                if msg.get("method") == "Page.javascriptDialogOpening":
                    ws.send(json.dumps({"id": 90000, "method": "Page.handleJavaScriptDialog",
                                        "params": {"accept": True}}))
                    continue
                if msg.get("id") == mid:
                    mid += 1
                    return msg
            raise TimeoutError(m)

        def js(e):
            return call("Runtime.evaluate", {"expression": e, "returnByValue": True})["result"]["result"].get("value")

        call("Page.enable")
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(80):
            if js("document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(2.0)
        print("cards:", js("[...document.querySelectorAll('#sugList .sug')].map(c=>c.querySelector('.sug-tag').textContent+':'+(c.querySelector('[data-accept]')||{}).dataset.accept)"))

        call("Page.bringToFront")
        (OUT / "v180_before.png").write_bytes(base64.b64decode(
            call("Page.captureScreenshot", {"format": "png"})["result"]["data"]))

        # ① 采纳第一条「完成」；② 采纳「新增」那条
        js("document.querySelector('#sugList [data-accept]').click()")
        time.sleep(2.0)
        js("""(() => {
          const card = [...document.querySelectorAll('#sugList .sug')]
            .find(c => c.querySelector('.sug-tag').textContent.includes('新增'));
          if (card) card.querySelector('[data-accept]').click();
        })()""")
        time.sleep(2.2)

        print("cards after:", js("[...document.querySelectorAll('#sugList .sug')].length"))
        print("toast:", js("(document.getElementById('toast')||{}).textContent"))
        (OUT / "v180_after.png").write_bytes(base64.b64decode(
            call("Page.captureScreenshot", {"format": "png"})["result"]["data"]))
        print("saved")
        ws.close()
    finally:
        proc.terminate()
    print("tasks after:", [(t["id"], t["status"], t["title"][:12]) for t in api("/api/v1/tasks")["items"]])


if __name__ == "__main__":
    main()

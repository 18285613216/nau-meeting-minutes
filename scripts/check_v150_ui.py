"""v1.5.0 界面核查：任务跟踪页 + 多材料问答弹窗，出三张图。"""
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
PORT = 9236
MID = 13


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

        def new_tab(url):
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?{url}", method="PUT")
            return json.loads(urllib.request.urlopen(req, timeout=10).read())

        def connect(tab):
            return create_connection(tab["webSocketDebuggerUrl"], timeout=120, suppress_origin=True)

        def call(ws, method, params=None):
            nonlocal mid
            ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get("id") == mid:
                    mid += 1
                    return msg

        def js(ws, expr):
            r = call(ws, "Runtime.evaluate", {"expression": expr, "returnByValue": True})
            return r.get("result", {}).get("result", {}).get("value")

        def shot(ws, name):
            call(ws, "Page.bringToFront")
            r = call(ws, "Page.captureScreenshot", {"format": "png"})
            (OUT / name).write_bytes(base64.b64decode(r["result"]["data"]))

        def prep(ws, url):
            call(ws, "Page.enable")
            call(ws, "Emulation.setDeviceMetricsOverride",
                 {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
            call(ws, "Page.navigate", {"url": url})
            for _ in range(120):
                if js(ws, "document.readyState") == "complete":
                    break
                time.sleep(0.2)
            time.sleep(1.2)

        # ---- 任务跟踪页 ----
        ws = connect(new_tab("http://127.0.0.1:8000/tasks.html"))
        prep(ws, "http://127.0.0.1:8000/tasks.html")
        print("tasks:", js(ws, "document.querySelectorAll('.task').length"), "stats:",
              js(ws, "document.querySelector('#stats').innerText.replace(/\\n/g,' ')"))
        shot(ws, "v150_tasks.png")

        js(ws, "(document.querySelector('.task [data-act=\\'start\\']')||{click(){}}).click()")
        time.sleep(1.2)
        print("after start:", js(ws, "document.querySelector('#stats').innerText.replace(/\\n/g,' ')"))
        shot(ws, "v150_tasks_after.png")

        js(ws, "(document.querySelector('.task [data-act=\\'events\\']')||{click(){}}).click()")
        time.sleep(0.8)
        print("events rows:", js(ws, "document.querySelectorAll('#evtBody .evt').length"))
        shot(ws, "v150_task_events.png")
        ws.close()

        # ---- 多材料问答 ----
        ws = connect(new_tab(f"http://127.0.0.1:8000/detail.html?id={MID}"))
        prep(ws, f"http://127.0.0.1:8000/detail.html?id={MID}")
        js(ws, "document.querySelector('#btnQA').click()")
        time.sleep(1.0)
        print("materials:", js(ws, "document.querySelectorAll('#matList .mat-row').length"))
        js(ws, "(() => { const q=document.querySelector('#qaQ'); q.value='场地最多能坐多少人？预算上限是多少？'; })()")
        js(ws, "document.querySelector('#qaAsk').click()")
        for _ in range(90):
            if js(ws, "(document.querySelector('#qaLog').innerText||'').includes('答') && !document.querySelector('#qaLog').innerText.includes('检索中')"):
                break
            time.sleep(0.5)
        print("answer:", (js(ws, "document.querySelector('#qaLog').innerText") or "")[:160].replace("\n", " | "))
        print("chips:", js(ws, "document.querySelectorAll('#qaLog .chip').length"))
        shot(ws, "v150_qa.png")

        js(ws, "document.querySelector('#qaLog .chip[data-start]:not([data-start=\"\"])').click()")
        time.sleep(0.6)
        print("selection len:", js(ws, "String(window.getSelection()).length"))
        shot(ws, "v150_qa_locate.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

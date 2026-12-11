"""v1.5.2 截图：摘要正好四行 + 返回列表在最左。"""
import base64
import json
import subprocess
import tempfile
import time
import urllib.request

from websocket import create_connection

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT = r"D:\NAU-AI-Camp\evidence"


def main():
    port = 9257
    prof = tempfile.mkdtemp(prefix="camp-edge-")
    proc = subprocess.Popen(
        [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
         f"--user-data-dir={prof}", f"--remote-debugging-port={port}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    mid = 1
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2)
                break
            except Exception:
                time.sleep(0.3)
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/json/new?http://127.0.0.1:8000/detail.html?id=13",
            method="PUT")
        tab = json.loads(urllib.request.urlopen(req, timeout=10).read())
        ws = create_connection(tab["webSocketDebuggerUrl"], timeout=60, suppress_origin=True)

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
        call("Emulation.setDeviceMetricsOverride",
             {"width": 1400, "height": 900, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(80):
            if js("document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(1.5)
        print(js("""(() => {
          const b = document.querySelector('#summary');
          const cs = getComputedStyle(b);
          const lines = Math.floor((b.clientHeight - 24) / parseFloat(cs.lineHeight));
          return JSON.stringify({clientH: b.clientHeight, lineHeight: cs.lineHeight, fullLines: lines});
        })()"""))
        print("nav:", js("[...document.querySelectorAll('.top .btn')].map(x=>x.innerText.trim()).join(' | ')"))
        call("Page.bringToFront")
        data = call("Page.captureScreenshot", {"format": "png"})["result"]["data"]
        open(rf"{OUT}\v152_detail.png", "wb").write(base64.b64decode(data))
        print("saved v152_detail.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

"""v1.6.0 截图：项目列表/详情、详情页“第 N 场”。"""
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
PORT = 9237


def main():
    prof = tempfile.mkdtemp(prefix="camp-edge-")
    proc = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                             "--no-first-run", f"--user-data-dir={prof}",
                             f"--remote-debugging-port={PORT}", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mid = 1
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
                break
            except Exception:
                time.sleep(0.3)
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?http://127.0.0.1:8000/projects.html?id=2", method="PUT")
        tab = json.loads(urllib.request.urlopen(req, timeout=10).read())
        ws = create_connection(tab["webSocketDebuggerUrl"], timeout=90, suppress_origin=True)

        def call(m, p=None):
            nonlocal mid
            ws.send(json.dumps({"id": mid, "method": m, "params": p or {}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get("id") == mid:
                    mid += 1
                    return msg

        def js(e):
            return call("Runtime.evaluate", {"expression": e, "returnByValue": True})["result"]["result"].get("value")

        def shot(name):
            call("Page.bringToFront")
            r = call("Page.captureScreenshot", {"format": "png"})
            (OUT / name).write_bytes(base64.b64decode(r["result"]["data"]))
            print("saved", name)

        call("Page.enable")
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(80):
            if js("document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(1.5)
        print("projects:", js("document.querySelectorAll('.pitem').length"))
        print("selected:", js("document.querySelector('.pitem.on .n').textContent"))
        print("meetings:", js("document.querySelectorAll('.mrow').length"))
        shot("v160_projects.png")

        js("(document.querySelector('.mrow a[href^=\\'/detail.html\\']')||{click(){}}).click()")
        time.sleep(2.0)
        print("url:", js("location.href"))
        print("projline:", js("(document.querySelector('#projLine')||{}).innerText"))
        shot("v160_detail_line.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

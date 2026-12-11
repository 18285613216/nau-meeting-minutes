"""v1.1.1：新建会议表单去掉示例文字，截图确认。"""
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
PORT = 9227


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
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 900, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(60):
            if js("document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(1.0)
        js("document.querySelector('#btnNew').click()")
        time.sleep(0.5)
        print("placeholders left:", js("[...document.querySelectorAll('.form input, .form textarea')].map(e=>e.placeholder).filter(Boolean)"))
        print("labels:", js("[...document.querySelectorAll('.form label')].map(e=>e.textContent.trim().slice(0,12))"))
        r = call("Page.captureScreenshot", {"format": "png"})
        (OUT / "v111_newmodal.png").write_bytes(base64.b64decode(r["result"]["data"]))
        print("saved v111_newmodal.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

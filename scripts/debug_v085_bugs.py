"""复现 v0.8.5 两个 bug：历史弹窗关闭无效、保存按钮卡在"保存中…"。

用 CDP 打开详情页，注入错误收集，点「历史记录」→「关闭」，再点「保存」，
打印按钮文案变化和控制台异常。
"""
import json
import subprocess
import tempfile
import time
import urllib.request

from websocket import create_connection

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9226


def main():
    profile = tempfile.mkdtemp(prefix="camp-edge-")
    proc = subprocess.Popen([
        EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--no-first-run", f"--user-data-dir={profile}",
        f"--remote-debugging-port={PORT}", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mid = 1
    errors = []
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
                break
            except Exception:
                time.sleep(0.3)
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?http://127.0.0.1:8000/detail.html?id=13", method="PUT")
        tab = json.loads(urllib.request.urlopen(req, timeout=10).read())
        ws = create_connection(tab["webSocketDebuggerUrl"], timeout=120, suppress_origin=True)

        def call(method, params=None):
            nonlocal mid
            ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get("method") == "Runtime.exceptionThrown":
                    errors.append(msg["params"]["exceptionDetails"].get("text", "") + " " +
                                  str(msg["params"]["exceptionDetails"].get("exception", {}).get("description", ""))[:300])
                if msg.get("method") == "Runtime.consoleAPICalled" and msg["params"]["type"] in ("error", "warning"):
                    errors.append("console: " + " ".join(str(a.get("value", "")) for a in msg["params"]["args"])[:300])
                if msg.get("id") == mid:
                    mid += 1
                    return msg

        def js(expr):
            r = call("Runtime.evaluate", {"expression": expr, "returnByValue": True})
            return r.get("result", {}).get("result", {}).get("value")

        call("Runtime.enable")
        call("Page.enable")
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(100):
            if js("document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(1.2)
        print("page errors:", errors)

        # 1) 历史记录关闭
        print("histClose exists:", js("!!document.querySelector('#histClose')"))
        js("document.querySelector('#btnHistory').click()")
        time.sleep(0.6)
        print("mask open:", js("!document.querySelector('#histMask').classList.contains('hidden')"))
        js("document.querySelector('#histClose').click()")
        time.sleep(0.4)
        print("mask after close click:", js("!document.querySelector('#histMask').classList.contains('hidden')"))

        # 2) 保存按钮
        print("save text before:", js("document.querySelector('#btnSave').textContent"))
        js("document.querySelector('#btnSave').click()")
        for i in range(6):
            time.sleep(0.7)
            print(f"  t+{(i+1)*0.7:.1f}s text:", js("document.querySelector('#btnSave').textContent"),
                  "disabled:", js("document.querySelector('#btnSave').disabled"))
        print("errors during:", errors[-8:])
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

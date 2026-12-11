"""v0.8.1 截图：按钮对调后的列表页 + 勾选模式（点小方块要真的打勾）。"""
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


def start_edge():
    profile = tempfile.mkdtemp(prefix="camp-edge-")
    proc = subprocess.Popen([
        EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--no-first-run", f"--user-data-dir={profile}",
        f"--remote-debugging-port={PORT}", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
            return proc
        except Exception:
            time.sleep(0.3)
    raise RuntimeError("Edge 调试端口没起来")


def new_tab(url):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?{url}", method="PUT")
    return json.loads(urllib.request.urlopen(req, timeout=10).read())


def ws_for(tab):
    return create_connection(tab["webSocketDebuggerUrl"], timeout=90, suppress_origin=True)


def call(ws, mid, method, params=None):
    ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == mid:
            return msg


def wait_ready(ws, mid):
    for _ in range(120):
        r = call(ws, mid, "Runtime.evaluate", {
            "expression": "document.readyState", "returnByValue": True})
        if r["result"]["result"]["value"] == "complete":
            return
        time.sleep(0.2)
    raise RuntimeError("页面没加载完")


def shot(ws, mid, name, width=1400, height=1000):
    call(ws, mid, "Page.bringToFront")
    r = call(ws, mid, "Page.captureScreenshot", {"format": "png"})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_bytes(base64.b64decode(r["result"]["data"]))
    print("saved", name)


def js(ws, mid, expr):
    r = call(ws, mid, "Runtime.evaluate", {"expression": expr, "returnByValue": True})
    return r.get("result", {}).get("result", {}).get("value")


def main():
    proc = start_edge()
    mid = 1
    try:
        tab = new_tab("http://127.0.0.1:8000")
        ws = ws_for(tab)
        call(ws, mid, "Page.enable"); mid += 1
        call(ws, mid, "Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False}); mid += 1
        call(ws, mid, "Runtime.enable"); mid += 1
        wait_ready(ws, mid); mid += 1
        time.sleep(1.5)
        js(ws, mid, "document.querySelectorAll('.mt-item').length"); mid += 1
        shot(ws, mid, "v081_index.png"); mid += 1

        # 进入勾选模式，点第 1 个和第 3 个小方块，检查真的打勾
        js(ws, mid, "document.querySelector('#btnDel').click()"); mid += 1
        time.sleep(0.4)
        js(ws, mid, "document.querySelectorAll('.mt-item .pick')[0].click()"); mid += 1
        js(ws, mid, "document.querySelectorAll('.mt-item .pick')[2].click()"); mid += 1
        time.sleep(0.4)
        checked = js(ws, mid, "[...document.querySelectorAll('.mt-item .pick')].map(c=>c.checked).join(',')"); mid += 1
        count = js(ws, mid, "document.querySelector('#selCount').textContent"); mid += 1
        print("checked =", checked, "| selcount =", count)

        # 取消创建流程不应卡住：开弹窗再取消，按钮必须可再点
        js(ws, mid, "document.querySelector('#btnDel').click()"); mid += 1   # 退出勾选
        js(ws, mid, "document.querySelector('#btnNew').click()"); mid += 1
        time.sleep(0.3)
        js(ws, mid, "document.querySelector('#btnCancel').click()"); mid += 1
        time.sleep(0.2)
        state = js(ws, mid, "document.querySelector('#mask').classList.contains('hidden')"); mid += 1
        print("mask hidden after cancel =", state)
        js(ws, mid, "document.querySelector('#btnDel').click()"); mid += 1   # 再进勾选拍照
        time.sleep(1.0)                                                     # 等列表重渲染完
        js(ws, mid, "document.querySelectorAll('.mt-item .pick')[0].click()"); mid += 1
        time.sleep(0.15)
        js(ws, mid, "document.querySelectorAll('.mt-item .pick')[2].click()"); mid += 1
        time.sleep(0.6)
        print("final checked/picked =", js(ws, mid, "[...document.querySelectorAll('.mt-item .pick')].map(c=>c.checked).join(',')"))
        mid += 1
        print("selCount =", js(ws, mid, "document.querySelector('#selCount').textContent"))
        mid += 1
        shot(ws, mid, "v081_select.png"); mid += 1
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

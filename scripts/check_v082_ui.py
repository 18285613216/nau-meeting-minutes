"""v0.8.2 验证与截图：全选开关、会议参会人叫法、行动项负责人/截止时间状态框。"""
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


def call(ws, mid, method, params=None):
    ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == mid:
            return msg


def js(ws, mid, expr):
    r = call(ws, mid, "Runtime.evaluate", {"expression": expr, "returnByValue": True})
    res = r.get("result", {})
    if "exceptionDetails" in res:
        print("JS ERROR:", res["exceptionDetails"].get("text"))
    return res.get("result", {}).get("value")


def shot(ws, mid, name):
    call(ws, mid, "Page.bringToFront")
    r = call(ws, mid, "Page.captureScreenshot", {"format": "png"})
    (OUT / name).write_bytes(base64.b64decode(r["result"]["data"]))
    print("saved", name)


def open_page(url, width=1400, height=1000):
    """新开标签页并等加载完，返回 (ws, mid)。"""
    tab = new_tab(url)
    ws = create_connection(tab["webSocketDebuggerUrl"], timeout=90, suppress_origin=True)
    mid = 1
    call(ws, mid, "Page.enable"); mid += 1
    call(ws, mid, "Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False}); mid += 1
    for _ in range(80):
        if js(ws, mid, "document.readyState") == "complete":
            break
        time.sleep(0.2)
    return ws, mid + 1


def main():
    proc = start_edge()
    try:
        # 1) 行动项状态框
        ws, mid = open_page("http://127.0.0.1:8000/detail.html?id=11", height=1700)
        time.sleep(1.5)
        statuses = js(ws, mid, "[...document.querySelectorAll('.ft')].map(e=>e.innerText.replace(/\\n/g,' ')).join(' || ')"); mid += 1
        print("fields:", statuses)
        shot(ws, mid, "v082_tasks.png"); mid += 1
        # 会议信息弹窗的叫法
        js(ws, mid, "document.querySelector('#btnInfo').click()"); mid += 1
        time.sleep(0.4)
        label = js(ws, mid, "document.querySelector('#modalBody') ? document.querySelector('#modalBody').innerText.slice(0,30) : 'NO MODAL'"); mid += 1
        print("info modal text:", label)
        if "会议参会人" in (label or ""):
            shot(ws, mid, "v082_info.png"); mid += 1
        ws.close()

        # 2) 全选开关
        ws, mid = open_page("http://127.0.0.1:8000")
        time.sleep(1.2)
        js(ws, mid, "document.querySelector('#btnDel').click()"); mid += 1
        time.sleep(0.8)
        js(ws, mid, "document.querySelector('#btnSelAll').click()"); mid += 1
        time.sleep(0.3)
        on1 = js(ws, mid, "[...document.querySelectorAll('.mt-item .pick')].filter(c=>c.checked).length"); mid += 1
        n1 = js(ws, mid, "document.querySelectorAll('.mt-item .pick').length"); mid += 1
        print("after 全选:", on1, "/", n1)
        shot(ws, mid, "v082_selectall.png"); mid += 1
        js(ws, mid, "document.querySelector('#btnSelAll').click()"); mid += 1
        time.sleep(0.3)
        on2 = js(ws, mid, "[...document.querySelectorAll('.mt-item .pick')].filter(c=>c.checked).length"); mid += 1
        print("after 再点全选:", on2, "/", n1)
        print("RESULT:", "PASS" if on1 == n1 and on2 == 0 else "FAIL")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

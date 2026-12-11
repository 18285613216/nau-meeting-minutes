"""v0.8.5：列表页模型标签、会议导出按钮、历史记录（看+删）、原文定位只描框。"""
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
PORT = 9225
API = "http://127.0.0.1:8000/api/v1"


def api(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())["data"]


def main():
    mid = api("/meetings", "POST", {"content": "陈晨：今天把分享会的事过一下。\n王悦：时间定 12 月 11 号下午两点到四点。\n", "title": "历史记录演示"})["id"]
    iid = api(f"/meetings/{mid}/items", "POST", {"item_type": "ACTION", "title": "把海报初稿发出来", "owner_name": "王悦"})["id"]
    api(f"/items/{iid}", "PATCH", {"title": "把海报初稿发出来（含报名表）"})

    profile = tempfile.mkdtemp(prefix="camp-edge-")
    proc = subprocess.Popen([
        EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--no-first-run", f"--user-data-dir={profile}",
        f"--remote-debugging-port={PORT}", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tab_seq = 1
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
            ws = create_connection(tab["webSocketDebuggerUrl"], timeout=90, suppress_origin=True)
            state = {"id": 1}

            def call(method, params=None):
                ws.send(json.dumps({"id": state["id"], "method": method, "params": params or {}}))
                while True:
                    msg = json.loads(ws.recv())
                    if msg.get("id") == state["id"]:
                        state["id"] += 1
                        return msg

            def js(expr):
                r = call("Runtime.evaluate", {"expression": expr, "returnByValue": True})
                return r.get("result", {}).get("result", {}).get("value")

            call("Page.enable")
            call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
            return ws, call, js

        # 1) 列表页：模型标签在标题行
        ws, call, js = connect(new_tab("http://127.0.0.1:8000/"))
        for _ in range(80):
            if js("document.querySelectorAll('.mt-item').length > 0"):
                break
            time.sleep(0.3)
        time.sleep(0.8)
        print("title_badge:", js("(document.querySelector('.mt-item .t .badge')||{}).textContent"))
        call("Page.bringToFront")
        r = call("Page.captureScreenshot", {"format": "png"})
        (OUT / "v085_index.png").write_bytes(base64.b64decode(r["result"]["data"]))
        ws.close()

        # 2) 详情页：按钮 + 历史记录弹窗 + 删除记录
        ws, call, js = connect(new_tab(f"http://127.0.0.1:8000/detail.html?id={mid}"))
        for _ in range(80):
            if js("!!window.DATA && (window.DATA.items||{}).actions"):
                break
            time.sleep(0.3)
        time.sleep(1.0)
        print("btn_export:", js("document.querySelector('#btnExport').textContent"))
        print("btn_history:", js("document.querySelector('#btnHistory').textContent"))
        js("document.querySelector('#btnHistory').click()")
        time.sleep(1.2)
        print("hist_rows:", js("document.querySelectorAll('#histBody .hist-row').length"))
        print("hist_first:", js("(document.querySelector('#histBody .hist-title')||{}).textContent"))
        call("Page.bringToFront")
        r = call("Page.captureScreenshot", {"format": "png"})
        (OUT / "v085_history.png").write_bytes(base64.b64decode(r["result"]["data"]))
        js("window.confirm = () => true; document.querySelector('.btn-hist-del').click()")
        time.sleep(1.5)
        print("hist_rows_after_delete:", js("document.querySelectorAll('#histBody .hist-row').length"))
        ws.close()

        # 3) 原文定位：只描框，不做琥珀底色
        ws, call, js = connect(new_tab("http://127.0.0.1:8000/detail.html?id=1"))
        for _ in range(80):
            if js("!!window.DATA && (window.DATA.items||{}).actions"):
                break
            time.sleep(0.3)
        time.sleep(1.2)
        aid = js("(DATA.items.actions[0]||{}).id")
        js(f"document.querySelector('.item[data-id=\"{aid}\"]').click()")
        time.sleep(1.2)
        print("flash_bg:", js("(() => { const m=document.querySelector('#srcText mark.flash'); return m ? getComputedStyle(m).backgroundColor : null; })()"))
        print("flash_outline:", js("(() => { const m=document.querySelector('#srcText mark.flash'); return m ? getComputedStyle(m).outlineColor : null; })()"))
        call("Page.bringToFront")
        r = call("Page.captureScreenshot", {"format": "png"})
        (OUT / "v085_flash.png").write_bytes(base64.b64decode(r["result"]["data"]))
        ws.close()
        print("saved screenshots")
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

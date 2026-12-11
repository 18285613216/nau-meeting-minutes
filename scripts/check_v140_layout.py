"""v1.4.0：详情页双栏滚动 —— 页面不滚、两栏底部对齐、点条目只滚原文面板。"""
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
PORT = 9224


def api(path):
    return json.loads(urllib.request.urlopen("http://127.0.0.1:8000" + path, timeout=10).read())


def main():
    rows = api("/api/v1/meetings?q=")["data"]["items"]
    rows.sort(key=lambda m: sum(m["counts"].values()), reverse=True)
    mid = rows[0]["id"]
    print("meeting", mid, rows[0]["title"], rows[0]["counts"])

    profile = tempfile.mkdtemp(prefix="camp-edge-")
    proc = subprocess.Popen([
        EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--no-first-run", f"--user-data-dir={profile}",
        f"--remote-debugging-port={PORT}", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mid_req = 1
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
                break
            except Exception:
                time.sleep(0.3)
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?http://127.0.0.1:8000/detail.html?id={mid}", method="PUT")
        tab = json.loads(urllib.request.urlopen(req, timeout=10).read())
        ws = create_connection(tab["webSocketDebuggerUrl"], timeout=90, suppress_origin=True)

        def call(method, params=None):
            nonlocal mid_req
            ws.send(json.dumps({"id": mid_req, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get("id") == mid_req:
                    mid_req += 1
                    return msg

        def js(expr):
            r = call("Runtime.evaluate", {"expression": expr, "returnByValue": True})
            return r.get("result", {}).get("result", {}).get("value")

        call("Page.enable")
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 900, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(80):
            if js("document.readyState") == "complete" and js("document.querySelectorAll('.item').length") >= 3:
                break
            time.sleep(0.25)
        time.sleep(0.8)

        before = js("""(() => {
          const l = document.querySelector('.main-col'); const s = document.querySelector('.side');
          const ls = document.querySelector('#itemsScroll');
          return {pageY: window.scrollY,
                  pageScrollable: document.documentElement.scrollHeight - window.innerHeight,
                  leftBottom: Math.round(l.getBoundingClientRect().bottom),
                  rightBottom: Math.round(s.getBoundingClientRect().bottom),
                  itemsScrollable: ls.scrollHeight > ls.clientHeight + 2,
                  transScrollable: (() => {const t=document.querySelector('#srcText'); return t.scrollHeight > t.clientHeight + 2;})()};
        })()""")
        print("before:", before)

        js("document.querySelector('.item').click()")
        time.sleep(0.9)
        after = js("""(() => ({
          pageY: window.scrollY,
          transTop: Math.round(document.querySelector('#srcText').scrollTop),
          flash: !!document.querySelector('mark.flash')
        }))()""")
        print("after :", after)

        call("Page.bringToFront")
        r = call("Page.captureScreenshot", {"format": "png"})
        (OUT / "v140_layout.png").write_bytes(base64.b64decode(r["result"]["data"]))

        # 三个清单区域自己能不能滚
        js("document.querySelector('#itemsScroll').scrollTop = 420")
        time.sleep(0.5)
        mid_state = js("({itemsScrollTop: Math.round(document.querySelector('#itemsScroll').scrollTop), pageY: window.scrollY})")
        print("scroll items:", mid_state)
        (OUT / "v140_scrolled.png").write_bytes(base64.b64decode(
            call("Page.captureScreenshot", {"format": "png"})["result"]["data"]))
        print("saved v140_layout.png / v140_scrolled.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

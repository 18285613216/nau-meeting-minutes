"""v0.8.4：点条目→原文高亮跳转 的实机验证 + 未定位样式截图。"""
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
        req = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/json/new?http://127.0.0.1:8000/detail.html?id=1", method="PUT"
        )
        tab = json.loads(urllib.request.urlopen(req, timeout=10).read())
        ws = create_connection(tab["webSocketDebuggerUrl"], timeout=90, suppress_origin=True)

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
        call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        for _ in range(80):
            if js("!!window.DATA && (window.DATA.items||{}).actions"):
                break
            time.sleep(0.3)
        time.sleep(1.2)

        print("marks:", js("document.querySelectorAll('#srcText mark').length"))
        print("legend:", js("document.querySelectorAll('.legend .lg').length"))
        print("summary_len:", js("(DATA.minutes.summary||'').length"))
        print("src_scrollable:", js("(() => { const e=document.querySelector('#srcText'); return e.scrollHeight>e.clientHeight; })()"))

        aid = js("(DATA.items.actions[0]||{}).id")
        print("click action id:", aid)
        js(f"document.querySelector('.item[data-id=\"{aid}\"]').click()")
        time.sleep(1.4)
        print("flash:", js("!!document.querySelector('#srcText mark.flash')"))
        print("key_text:", js("document.querySelector('#srcKey').textContent"))
        print("scrollTop:", js("document.querySelector('#srcText').scrollTop"))
        call("Page.bringToFront")
        r = call("Page.captureScreenshot", {"format": "png"})
        (OUT / "v084_locate.png").write_bytes(base64.b64decode(r["result"]["data"]))
        print("saved v084_locate.png")

        # 未定位样式：把一条的真实区间标成 UNVERIFIED（虚线框），仅用于截图说明样式
        js(
            "(() => { const id = '" + str(aid) + "';"
            " (DATA.items_flat||[]).forEach(x => { if (String(x.id) === id) x.trace_status = 'UNVERIFIED'; });"
            " ['conclusions','questions','actions'].forEach(k => (DATA.items[k]||[]).forEach(x => { if (String(x.id) === id) x.trace_status = 'UNVERIFIED'; }));"
            " renderTranscript(DATA);"
            " document.querySelector('.item[data-id=\"' + id + '\"]').click(); })()"
        )
        time.sleep(1.0)
        js("document.querySelectorAll('#srcText mark.flash').forEach(m=>m.classList.remove('flash'))")
        print("guess marks:", js("document.querySelectorAll('#srcText mark.hl-guess').length"))
        r = call("Page.captureScreenshot", {"format": "png"})
        (OUT / "v084_guess.png").write_bytes(base64.b64decode(r["result"]["data"]))
        print("saved v084_guess.png")
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()

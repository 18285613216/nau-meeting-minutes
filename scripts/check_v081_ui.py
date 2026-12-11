"""v0.8.1 交互验证：新建后自动保存、保存只弹提示、详情不显示未保存。"""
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
CONTENT = """AI 应用实践分享会筹备会议
2026年12月11日 下午两点到四点，教二楼 301
陈晨：人到齐了，开始吧。
王悦：先说时间吧。
陈晨：那就定 12 月 11 日下午两点到四点。
王悦：地点教二楼 301，能坐八十人。
李航：嘉宾我来联系，周四晚上八点前反馈。
陈晨：预算一千二封顶，先不买礼品。
王悦：抽奖先记着，今天不定。"""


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
    r = call(ws, mid, "Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
    res = r.get("result", {})
    if "exceptionDetails" in res:
        print("JS ERROR:", res["exceptionDetails"].get("text"))
    return res.get("result", {}).get("value")


def main():
    proc = start_edge()
    mid = 1
    ok = True
    try:
        tab = new_tab("http://127.0.0.1:8000")
        ws = create_connection(tab["webSocketDebuggerUrl"], timeout=120, suppress_origin=True)
        call(ws, mid, "Page.enable"); mid += 1
        call(ws, mid, "Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False}); mid += 1
        call(ws, mid, "Runtime.enable"); mid += 1
        for _ in range(80):
            if js(ws, mid, "document.readyState") == "complete":
                break
            time.sleep(0.2)
        mid += 1

        # 新建：填内容 → 等自动填充 → 创建
        js(ws, mid, "document.querySelector('#btnNew').click()"); mid += 1
        time.sleep(0.4)
        js(ws, mid, "(() => { const t=document.querySelector('#fContent'); t.value=%s; t.dispatchEvent(new Event('input',{bubbles:true})); })()" % json.dumps(CONTENT)); mid += 1
        time.sleep(1.6)
        print("prefill title:", js(ws, mid, "document.querySelector('#fTitle').value")); mid += 1
        print("prefill date :", js(ws, mid, "document.querySelector('#fDate').value")); mid += 1
        print("prefill who  :", js(ws, mid, "document.querySelector('#fParticipants').value")); mid += 1
        js(ws, mid, "document.querySelector('#btnCreate').click()"); mid += 1

        # 等跳转到详情页（真实模型约 5-10 秒）
        url = ""
        for _ in range(120):
            url = js(ws, mid, "location.pathname + location.search") or ""
            if "detail.html" in url:
                break
            time.sleep(0.5)
        mid += 1
        print("detail url:", url)
        if "detail.html" not in url:
            print("FAIL: 没跳到详情页"); return 1

        time.sleep(1.2)
        stats = js(ws, mid, "document.querySelector('#stats').innerText.replace(/\\n/g,' | ')"); mid += 1
        print("stats:", stats)
        if "尚未保存" in stats:
            ok = False; print("FAIL: 详情还显示尚未保存")

        # 保存：只弹提示，不改按钮文字/不加"已保存"
        js(ws, mid, "document.querySelector('#btnSave').click()"); mid += 1
        time.sleep(1.0)
        toast = js(ws, mid, "(() => { const t=document.querySelector('#toast'); return t ? (t.classList.contains('show') ? t.textContent : 'HIDDEN:'+t.textContent) : 'NONE'; })()"); mid += 1
        print("toast:", toast)
        save_text = js(ws, mid, "document.querySelector('#btnSave').textContent"); mid += 1
        print("save btn text:", save_text)
        stats2 = js(ws, mid, "document.querySelector('#stats').innerText.replace(/\\n/g,' | ')"); mid += 1
        print("stats after save:", stats2)

        r = call(ws, mid, "Page.captureScreenshot", {"format": "png"}); mid += 1
        (OUT / "v081_saved.png").write_bytes(base64.b64decode(r["result"]["data"]))
        print("saved v081_saved.png")
        print("RESULT:", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        proc.terminate()


if __name__ == "__main__":
    raise SystemExit(main())

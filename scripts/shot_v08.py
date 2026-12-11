# -*- coding: utf-8 -*-
"""v0.8.0 截图：列表删除模式、新建弹窗自动填充、逐字稿分行、会议信息弹窗。

用 Edge 的无头模式 + CDP 驱动，脚本只做演示用途，不进产品。
"""
from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from pathlib import Path

import websocket

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT = Path(__file__).resolve().parents[1] / "evidence"
PORT = 9223
BASE = "http://127.0.0.1:8000"


def wait(ms: int = 400) -> None:
    time.sleep(ms / 1000)


class CDP:
    def __init__(self) -> None:
        proc = subprocess.Popen(
            [EDGE, "--headless=new", f"--remote-debugging-port={PORT}",
             r"--user-data-dir=C:\Users\CJY\AppData\Local\Temp\edge-shot-v08",
             "--no-first-run", "--disable-gpu", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.proc = proc
        for _ in range(60):
            try:
                pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list"))
                if pages:
                    break
            except Exception:
                pass
            wait(250)
        ws_url = pages[0]["webSocketDebuggerUrl"]
        self.ws = websocket.create_connection(ws_url, timeout=90, max_size=64 * 1024 * 1024)
        self.mid = 0
        self.send("Page.enable")
        self.send("Runtime.enable")
        self.send("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})

    def send(self, method: str, params: dict | None = None) -> dict:
        self.mid += 1
        self.ws.send(json.dumps({"id": self.mid, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.mid:
                return msg

    def js(self, expr: str):
        r = self.send("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
        return r.get("result", {}).get("result", {}).get("value")

    def goto(self, url: str, settle: int = 800) -> None:
        self.send("Page.bringToFront")
        self.send("Page.navigate", {"url": url})
        wait(settle)
        for _ in range(40):
            if self.js("document.readyState") == "complete":
                break
            wait(200)
        wait(400)

    def shot(self, name: str) -> None:
        self.send("Page.bringToFront")
        r = self.send("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        import base64
        (OUT / name).write_bytes(base64.b64decode(r["result"]["data"]))
        print("saved", name)

    def close(self) -> None:
        try:
            self.ws.close()
        finally:
            self.proc.kill()


def main() -> None:
    # 找一场有多行逐字稿的会议
    meetings = json.load(urllib.request.urlopen(BASE + "/api/v1/meetings?limit=50"))["data"]["items"]
    target = None
    for m in meetings:
        detail = json.load(urllib.request.urlopen(BASE + f"/api/v1/meetings/{m['id']}"))["data"]
        if "\n" in (detail.get("content") or ""):
            target = m["id"]
            break
    assert target, "没有多行逐字稿的会议"

    c = CDP()
    try:
        c.goto(BASE + "/")
        c.shot("v08_index.png")

        c.js('document.querySelector("#btnDel").click()')
        wait(900)
        c.shot("v08_select.png")

        c.js('document.querySelector("#btnSelCancel").click()')
        wait(500)
        c.js('document.querySelector("#btnNew").click()')
        wait(400)
        content = "AI 应用实践分享会筹备会议\\n2026年12月11日 下午两点到四点，教二楼 301\\n陈晨：人都到齐了，开始吧。\\n王悦：先说时间吧。"
        c.js(f'document.querySelector("#fContent").value = "{content}"; document.querySelector("#fContent").dispatchEvent(new Event("input"))')
        wait(1800)
        c.shot("v08_newmodal.png")

        c.goto(BASE + f"/detail.html?id={target}")
        c.js('document.querySelector("#btnFull").click()')
        wait(600)
        c.shot("v08_transcript.png")
        c.js('document.querySelector("#btnInfo").click()')
        wait(600)
        c.shot("v08_info.png")
    finally:
        c.close()


if __name__ == "__main__":
    main()

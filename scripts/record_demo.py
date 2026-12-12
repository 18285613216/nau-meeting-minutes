"""录制一段 UI 演示视频（CDP screencast + ffmpeg 合成）。

不做后期剪辑：脚本按顺序操作页面，screencast 原样抓帧，最后按时间戳合成 mp4。
底部字幕条由注入的 DOM 提供，静音，方便之后自己配音或直接放。

用法：app/.venv/Scripts/python.exe scripts/record_demo.py
产物：dist/演示视频_v2.0.0.mp4（帧缓存在 dist/_frames/，成功后删除）
"""
from __future__ import annotations

import base64
import json
import pathlib
import shutil
import subprocess
import tempfile
import time
import urllib.request

from websocket import create_connection
import imageio_ffmpeg

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "演示视频_v2.0.0.mp4"
FRAMES = ROOT / "dist" / "_frames"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9301
W, H = 1280, 800

CAPTION_JS = """
(() => {
  let box = document.getElementById('__demoCap');
  if (!box) {
    box = document.createElement('div');
    box.id = '__demoCap';
    box.style.cssText = 'position:fixed;left:50%;bottom:26px;transform:translateX(-50%);' +
      'max-width:86%;padding:10px 18px;border-radius:999px;background:rgba(15,23,42,.88);' +
      'color:#fff;font:14px/1.5 system-ui,"Microsoft YaHei";z-index:99999;' +
      'box-shadow:0 8px 28px rgba(15,23,42,.35);white-space:nowrap;overflow:hidden;text-overflow:ellipsis';
    document.body.appendChild(box);
  }
  box.textContent = __CAPTION_TEXT__;
})()
"""


class Recorder:
    def __init__(self) -> None:
        self.mid = 1
        self.frames: list[tuple[pathlib.Path, float]] = []
        self.n = 0
        self.on = False
        prof = tempfile.mkdtemp(prefix="camp-rec-")
        self.proc = subprocess.Popen(
            [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
             "--autoplay-policy=no-user-gesture-required",
             f"--user-data-dir={prof}", f"--remote-debugging-port={PORT}",
             f"--window-size={W},{H}", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        for _ in range(80):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
                break
            except Exception:
                time.sleep(0.3)
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")
        tab = json.loads(urllib.request.urlopen(req, timeout=10).read())
        self.ws = create_connection(tab["webSocketDebuggerUrl"], timeout=120, suppress_origin=True)
        self.ws.settimeout(0.2)
        self.call("Page.enable")
        self.call("Emulation.setDeviceMetricsOverride",
                  {"width": W, "height": H, "deviceScaleFactor": 1, "mobile": False})

    # ---------- CDP plumbing ----------
    def call(self, method, params=None, timeout=60.0):
        rid = self.mid
        self.mid += 1
        self.ws.send(json.dumps({"id": rid, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            msg = self._recv()
            if msg and msg.get("id") == rid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError(method)

    def _recv(self):
        try:
            raw = self.ws.recv()
        except Exception:
            return None
        if not raw:
            return None
        try:
            msg = json.loads(raw)
        except Exception:
            return None
        if msg.get("method") == "Page.screencastFrame":
            p = msg["params"]
            self.call_later_ack(p["sessionId"])
            if self.on:
                self.n += 1
                f = FRAMES / f"f{self.n:05d}.jpg"
                f.write_bytes(base64.b64decode(p["data"]))
                self.frames.append((f, p.get("metadata", {}).get("timestamp", time.time())))
        return msg

    def call_later_ack(self, sid):
        # 必须在下一帧前 ack，否则浏览器会暂停送帧
        self.ws.send(json.dumps({"id": 10_000_000 + self.n, "method": "Page.screencastFrameAck",
                                 "params": {"sessionId": sid}}))

    def js(self, expr):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        return r.get("result", {}).get("value")

    def pump(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self._recv()

    def go(self, url, wait=2.0):
        self.call("Page.navigate", {"url": url})
        end = time.time() + 20
        while time.time() < end:
            if self.js("document.readyState") == "complete":
                break
            self.pump(0.2)
        self.pump(wait)

    def cap(self, text):
        self.js(CAPTION_JS.replace("__CAPTION_TEXT__", json.dumps(text, ensure_ascii=False)))

    def start(self):
        self.on = True
        self.call("Page.startScreencast",
                  {"format": "jpeg", "quality": 72, "maxWidth": W, "maxHeight": H, "everyNthFrame": 1})

    def stop(self):
        self.pump(0.3)
        self.on = False
        try:
            self.call("Page.stopScreencast")
        except Exception:
            pass

    def close(self):
        try:
            self.ws.close()
        finally:
            self.proc.terminate()


def build_video(rec: Recorder):
    if not rec.frames:
        raise RuntimeError("没有抓到任何帧")
    lines = []
    fps = 10
    for i, (path, ts) in enumerate(rec.frames):
        nxt = rec.frames[i + 1][1] if i + 1 < len(rec.frames) else ts + 0.4
        dur = max(1.0 / fps, min(2.0, nxt - ts))
        lines.append(f"file '{path.as_posix()}'")
        lines.append(f"duration {dur:.3f}")
    lines.append(f"file '{rec.frames[-1][0].as_posix()}'")
    listfile = FRAMES / "list.txt"
    listfile.write_text("\n".join(lines), encoding="utf-8")
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ff, "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
           "-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
                  f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps={fps}",
           "-pix_fmt", "yuv420p",
           "-c:v", "libx264", "-crf", "24", "-preset", "veryfast", str(OUT)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "")[-800:])
    return OUT


def main():
    shutil.rmtree(FRAMES, ignore_errors=True)
    FRAMES.mkdir(parents=True, exist_ok=True)
    rec = Recorder()
    try:
        intro = (
            "data:text/html;charset=utf-8,"
            + urllib.parse.quote(
                "<body style='margin:0;background:#0f172a;color:#fff;font-family:system-ui,"
                "\"Microsoft YaHei\";display:flex;flex-direction:column;justify-content:center;"
                "align-items:center;height:100vh'>"
                "<div style='font-size:44px;font-weight:700;letter-spacing:2px'>会议纪要助手</div>"
                "<div style='margin-top:14px;font-size:20px;color:#93c5fd'>T1 + T2 演示 · v2.0.0</div>"
                "<div style='margin-top:26px;font-size:16px;color:#cbd5e1;line-height:2'>"
                "逐字稿/录音 → 可核对纪要 → 任务 → 跨会议建议 → 人确认</div></body>"
            )
        )
        rec.go(intro, 0.5)
        rec.start()
        rec.pump(3.0)

        # 1) 会议列表
        rec.go("http://127.0.0.1:8000/", 2.5)
        rec.cap("① 一个项目 4 场会：12/1 筹备、12/4 进展、12/11 碰头、真实录音")
        rec.pump(3.2)

        # 2) 新建 + 粘贴自动填充（只演示，不落库）
        rec.js("document.querySelector('#btnNew').click()")
        rec.pump(1.2)
        content = (ROOT / "samples/meeting_01.txt").read_text(encoding="utf-8")
        rec.js("(() => { const t=document.querySelector('#fContent'); t.value=%s; t.dispatchEvent(new Event('input',{bubbles:true})); })()"
               % json.dumps(content))
        rec.cap("② 粘贴逐字稿：名称、时间、参会人自动填好")
        rec.pump(3.2)

        # 3) 异常：空内容
        rec.js("document.querySelector('#fContent').value=''; document.querySelector('#fContent').dispatchEvent(new Event('input',{bubbles:true}))")
        rec.pump(0.6)
        rec.js("document.querySelector('#btnCreate').click()")
        rec.cap("③ 异常：空内容直接拦下，不浪费一次模型调用")
        rec.pump(2.6)
        rec.js("document.querySelector('#btnCancel').click()")
        rec.pump(0.9)

        # 4) 已整理的会议（T1 主流程）
        rec.go("http://127.0.0.1:8000/detail.html?id=12", 2.8)
        rec.cap("④ T1：结论 / 待确认 / 行动项三类，每条带原文依据")
        rec.pump(3.2)
        rec.js("document.querySelectorAll('#itemsScroll .mt-item')[0].click()")
        rec.cap("⑤ 点条目 → 右侧原文定位并高亮；匹配不上会标「需人工核对」")
        rec.pump(3.2)
        rec.js("document.querySelector('#btnSave').click()")
        rec.cap("⑥ 保存只弹提示；刷新、重启都不丢")
        rec.pump(2.2)

        # 4.5) 多材料问答
        rec.go("http://127.0.0.1:8000/detail.html?id=13", 2.6)
        rec.js("document.querySelector('#btnQA').click()")
        rec.pump(1.2)
        rec.js("(() => { const i=document.querySelector('#qaQ'); i.value='场地最多能坐多少人？预算上限是多少？'; i.dispatchEvent(new Event('input',{bubbles:true})); })()")
        rec.cap("⑦ 材料问答：逐字稿 + 纪要 + 上传材料一起检索")
        rec.pump(1.6)
        rec.js("document.querySelector('#qaAsk').click()")
        end = time.time() + 25
        while time.time() < end:
            if rec.js("!!document.querySelector('#qaLog .chip')"):
                break
            rec.pump(0.3)
        rec.cap("⑧ 回答带 [M1]/[I209]/[S0008] 编号，点一下就跳到原文位置")
        rec.pump(3.4)
        rec.js("document.querySelector('#qaMask').classList.add('hidden')")
        rec.pump(0.6)

        # 5) 项目页 + 时间线
        rec.go("http://127.0.0.1:8000/projects.html?id=2", 2.4)
        rec.cap("⑨ T2：项目页 —— 统计 + 会议时间线（按会议日期，不是录入时间）")
        rec.pump(3.2)
        rec.js("window.scrollTo(0, 520)")
        rec.pump(2.2)
        rec.js("[...document.querySelectorAll('#tltabs .tab')].find(b=>b.dataset.k==='suggestion').click()")
        rec.cap("⑩ 发展过程：筛到「建议」，完成×3 + 新增×1")
        rec.pump(2.6)

        # 6) 跨会议建议
        rec.go("http://127.0.0.1:8000/detail.html?id=35", 2.6)
        rec.js("document.querySelector('#itemsScroll').scrollTop = 0")
        rec.cap("⑪ 跨会议建议：先建议、不写库；点「采纳」才改任务并留痕")
        rec.pump(3.6)

        # 7) 真实录音 + 校对
        rec.go("http://127.0.0.1:8000/detail.html?id=43", 2.6)
        rec.js("document.querySelector('#audioPlay').click()")
        rec.cap("⑫ 真实录音 4:53：本地转写，音频只在本机，不上传模型")
        rec.pump(3.2)
        rec.js("document.querySelector('#btnProof').click()")
        rec.cap("⑬ 人工校对：左 ASR 原文留底，右边改；同音字必须人过一遍")
        rec.pump(3.2)
        rec.js("document.querySelector('#modalMask').classList.add('hidden'); document.querySelector('.modal-card').classList.remove('wide')")
        rec.pump(0.8)
        rec.js("document.querySelector('#itemsScroll').scrollTop = 0")
        rec.cap("⑭ 校对后结果：6 结论 / 2 待确认 / 6 行动项，14 条可定位到原文")
        rec.pump(3.2)

        # 8) 任务
        rec.go("http://127.0.0.1:8000/tasks.html", 2.4)
        rec.cap("⑮ 任务跟踪：四态 + 变更记录（采纳建议也会写一条）")
        rec.pump(3.0)

        # 9) 收尾
        rec.go("http://127.0.0.1:8000/", 2.2)
        rec.cap("⑯ AI 只提议、程序做校验、人做决定 —— 谢谢")
        rec.pump(3.0)
    finally:
        rec.stop()
        rec.close()

    path = build_video(rec)
    shutil.rmtree(FRAMES, ignore_errors=True)
    print("video:", path, round(path.stat().st_size / 1e6, 1), "MB", "frames", len(rec.frames))


if __name__ == "__main__":
    import urllib.parse  # noqa: E402  (intro 用)
    main()

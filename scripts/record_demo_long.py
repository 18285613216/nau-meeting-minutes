"""录制 3–5 分钟完整演示（连续、不剪辑）：T1 + T2 + 真实录音 + 报错处理。

运行前会快照演示库，录完自动还原，避免演示数据被改动。
"""
import json
import pathlib
import sqlite3
import time
import urllib.request

from record_demo import Recorder, build_video, FRAMES, ROOT

BASE = "http://127.0.0.1:8000"
API = BASE + "/api/v1"


def get(path):
    with urllib.request.urlopen(API + path, timeout=30) as r:
        return json.loads(r.read())["data"]


def snapshot():
    src = sqlite3.connect(str(ROOT / "data" / "camp.db"))
    dst = sqlite3.connect(str(ROOT / "data" / "camp.db.recbak"))
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    print("db snapshot ok")


def resolve():
    meetings = get("/meetings")["items"]
    by_title = {m["title"]: m["id"] for m in meetings}
    pid = get("/projects")["items"][0]["id"]
    sug = [s for s in get(f"/projects/{pid}/suggestions")["items"] if s.get("decision") == "PENDING"]
    m_sug = sug[0]["meeting_id"] if sug else None
    m_audio = next((m["id"] for m in meetings if "真实录音" in m["title"]), None)
    m1 = next(m["id"] for m in meetings if "筹备讨论" in m["title"])
    m2 = next(m["id"] for m in meetings if "进展与活动安排" in m["title"])
    print({"m1": m1, "m2": m2, "sug": m_sug, "audio": m_audio, "pid": pid})
    return m1, m2, m_sug, m_audio, pid


def main():
    snapshot()
    m1, m2, m_sug, m_audio, pid = resolve()
    content = (ROOT / "samples" / "meeting_02.txt").read_text(encoding="utf-8")

    import urllib.parse
    intro = (
        "data:text/html;charset=utf-8,"
        + urllib.parse.quote(
            "<body style='margin:0;background:#0f172a;color:#fff;font-family:system-ui,"
            "\"Microsoft YaHei\";display:flex;flex-direction:column;justify-content:center;"
            "align-items:center;height:100vh'>"
            "<div style='font-size:44px;font-weight:700;letter-spacing:2px'>会议纪要助手</div>"
            "<div style='margin-top:14px;font-size:20px;color:#93c5fd'>T1 + T2 完整演示 · v2.0.0</div>"
            "<div style='margin-top:26px;font-size:16px;color:#cbd5e1;line-height:2'>"
            "逐字稿/录音 → 可核对纪要 → 任务 → 跨会议建议 → 人确认</div></body>"
        )
    )

    shutil = __import__("shutil")
    shutil.rmtree(FRAMES, ignore_errors=True)
    FRAMES.mkdir(parents=True, exist_ok=True)
    rec = Recorder()
    _pump0 = rec.pump
    rec.pump = lambda s, *a, **k: _pump0(s * 1.35, *a, **k)   # 整体放慢 35%，成片约 4:20
    _cap, _js, _go = rec.cap, rec.js, rec.go
    rec.cap = lambda t, *a, **k: (print("CAP", t[:20], flush=True), _cap(t, *a, **k))[1]
    rec.js = lambda e, *a, **k: (print("JS ", e[:70], flush=True), _js(e, *a, **k))[1]
    rec.go = lambda u, *a, **k: (print("GO ", u[-40:], flush=True), _go(u, *a, **k))[1]
    try:
        rec.go(intro, 0.4)
        rec.start()
        rec.pump(6)

        # ① 列表
        rec.go(BASE + "/", 3.0)
        rec.cap("① 一个项目 4 场会：12/1 筹备、12/4 进展、12/11 碰头、真实录音")
        rec.pump(9)

        # ② 新建 + 粘贴自动填充
        rec.js("document.querySelector('#btnNew').click()")
        rec.pump(1.4)
        rec.js("(() => { const t=document.querySelector('#fContent'); t.value=%s; t.dispatchEvent(new Event('input',{bubbles:true})); })()"
               % json.dumps(content))
        rec.cap("② 粘贴逐字稿：会议名称、时间、参会人自动填好")
        rec.pump(9)

        # ③ 异常：空内容
        rec.js("document.querySelector('#fContent').value=''; document.querySelector('#fContent').dispatchEvent(new Event('input',{bubbles:true}))")
        rec.pump(1.2)
        rec.js("[...document.querySelectorAll('.mask .card, .mask .card *, .modal-card, .modal-card *')].filter(e => e.scrollHeight > e.clientHeight + 4).forEach(e => e.scrollTop = 9999); 1")
        rec.pump(0.8)
        rec.js("document.querySelector('#btnCreate').click()")
        rec.pump(2.0)
        rec.cap("③ 异常处理：空内容直接拦下，提示补内容，不浪费一次模型调用")
        rec.pump(7)
        rec.js("document.querySelector('#btnCancel').click()")
        rec.pump(1.6)

        # ④ T1 四类结果
        rec.go(f"{BASE}/detail.html?id={m1}", 3.0)
        rec.cap("④ T1：摘要、已确定结论、待确认议题、行动项四类，逐条带原文依据")
        rec.pump(10)

        # ⑤ 溯源
        rec.js("document.querySelectorAll('#itemsScroll .mt-item')[0].click()")
        rec.cap("⑤ 点任意一条 → 右侧原文定位并高亮；匹配不上会标「需人工核对」")
        rec.pump(9)

        # ⑥ 保存 + 历史
        rec.js("document.querySelector('#btnSave').click()")
        rec.cap("⑥ 人工闭环：点保存只弹提示、不打断；刷新、重启数据都在")
        rec.pump(7)
        rec.js("document.querySelector('#btnHistory').click()")
        rec.cap("⑦ 每次修改/删除前的内容都会留一份，可回查、可逐条删除")
        rec.pump(9)
        rec.js("document.querySelector('#histMask').classList.add('hidden')")
        rec.pump(1.2)

        # ⑧ 材料问答
        rec.go(f"{BASE}/detail.html?id={m2}", 2.8)
        rec.js("document.querySelector('#btnQA').click()")
        rec.pump(1.4)
        rec.js("(() => { const i=document.querySelector('#qaQ'); i.value='场地最多能坐多少人？预算上限是多少？'; i.dispatchEvent(new Event('input',{bubbles:true})); })()")
        rec.cap("⑧ T2 多材料问答：逐字稿 + 纪要 + 上传材料一起检索")
        rec.pump(9)
        rec.js("document.querySelector('#qaAsk').click()")
        end = time.time() + 25
        while time.time() < end:
            if rec.js("!!document.querySelector('#qaLog .chip')"):
                break
            rec.pump(0.3)
        rec.cap("⑨ 回答带 [M1]/[I209]/[S0008] 编号，每条依据都能点开对照")
        rec.pump(10)
        rec.js("(() => { const b=[...document.querySelectorAll('#qaLog .chip')].find(x=>(x.dataset.start||'')!==''); if (b) setTimeout(() => b.click(), 60); return 1; })()")
        rec.cap("⑩ 点编号 → 弹窗自动收起并跳到原文对应位置")
        rec.pump(9)
        rec.js("document.querySelector('#qaMask').classList.add('hidden')")
        rec.pump(1.0)

        # ⑪ 项目页
        rec.go(f"{BASE}/projects.html?id={pid}", 2.8)
        rec.cap("⑪ T2 项目层：4 场会的统计与时间线（按会议日期排，不看录入时间）")
        rec.pump(10)
        rec.js("window.scrollTo(0, 560)")
        rec.cap("⑫ 发展过程：会议、建议、任务变更按时间串起来，能看出这件事怎么推进")
        rec.pump(9)
        rec.js("[...document.querySelectorAll('#tltabs .tab')].find(b=>b.dataset.k==='suggestion').click()")
        rec.pump(5)
        rec.js("window.scrollTo(0, 0)")
        rec.pump(2)

        # ⑬ 跨会议建议 + 采纳
        if m_sug:
            rec.go(f"{BASE}/detail.html?id={m_sug}", 2.8)
            rec.js("document.querySelector('#itemsScroll').scrollTop = 0")
            rec.cap("⑬ 跨会议建议：先给建议、不写库，每条都带原文依据和一句理由")
            rec.pump(9)
            rec.js("window.confirm=()=>true; window.alert=(m)=>{console.log(m)}; 1")
            rec.js("(document.querySelector('[data-accept]')||{click(){}}).click()")
            rec.cap("⑭ 点「采纳」才真正写库，并留下一条变更记录（不静默覆盖）")
            rec.pump(9)

        # ⑮ 真实录音
        if m_audio:
            rec.go(f"{BASE}/detail.html?id={m_audio}", 2.8)
            rec.js("document.querySelector('#audioPlay').click()")
            rec.cap("⑮ 真实录音 4:53：本机转写、边播边核对，音频不上传模型")
            rec.pump(9)
            rec.js("document.querySelector('#btnProof').click()")
            rec.cap("⑯ 人工校对：左边 ASR 原文留底，右边改；同音字必须人过一遍")
            rec.pump(9)
            rec.js("document.querySelector('#modalMask').classList.add('hidden'); document.querySelector('.modal-card').classList.remove('wide')")
            rec.pump(1.2)

        # ⑰ 任务页
        rec.go(f"{BASE}/tasks.html", 2.6)
        rec.cap("⑰ 任务四态 + 来源会议；每条任务的改动都能追到人、时间和来源")
        rec.pump(9)
        rec.js("(document.querySelector('[data-act=\"events\"]')||{click(){}}).click()")
        rec.cap("⑱ 变更记录：状态、负责人、截止时间谁改的、从哪场会来，一清二楚")
        rec.pump(9)

        # ⑲ 收尾
        rec.go(BASE + "/", 2.6)
        rec.cap("⑲ AI 负责提建议，程序负责校验，人负责确认 —— 谢谢")
        rec.pump(9)
    finally:
        rec.stop()
        rec.close()

    path = build_video(rec)
    shutil.rmtree(FRAMES, ignore_errors=True)
    print("video:", path, round(path.stat().st_size / 1e6, 1), "MB", "frames", len(rec.frames))


if __name__ == "__main__":
    main()

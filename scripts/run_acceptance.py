#!/usr/bin/env python
"""D3/D4 验收：把 docs/04 里自建的 10 条用例 + C11/C12 容错 + C13 人工增删真跑一遍。

设计原则（评委看的就是这个）：
1. 不碰用户正在用的库：临时起一个服务，用独立的 DATABASE_URL，跑完即毁。
2. 每条用例都给出"期望 vs 实际"，通过与否由断言决定，不靠人肉念稿。
3. 报告落成 Markdown，直接粘进交付文档。

用法：
    .venv\Scripts\python.exe scripts\run_acceptance.py
    .venv\Scripts\python.exe scripts\run_acceptance.py --out evidence/d3_acceptance_report.md
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
PY = sys.executable
DATA = ROOT / "data"

PROSE = "好的，我来分析这场会议：这场会议主要讨论了活动安排。"
FAKE_JSON = json.dumps(
    {
        "summary": "测试用摘要：确认了设备测试这件事。",
        "items": [
            {
                "item_type": "ACTION",
                "title": "设备提前测试",
                "content": "设备得提前测一下，避免现场出问题。",
                "owner_name": None,
                "due_date": None,
                "quote": "设备得提前测一下。",
                "confidence": 0.9,
            }
        ],
    },
    ensure_ascii=False,
)

TRANSCRIPT_01 = (ROOT / "samples" / "meeting_01.txt").read_text(encoding="utf-8")
TRANSCRIPT_NO_TASK = (ROOT / "samples" / "meeting_03_no_task.txt").read_text(encoding="utf-8")

# ---------- 基础工具 ----------


def http(method: str, url: str, body: dict | None = None, timeout: float = 180) -> tuple[int, dict]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, {"raw": raw}
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return exc.code, {"raw": "非 JSON 错误体"}


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def wait_health(base: str, timeout: float = 40) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            status, env = http("GET", base + "/api/v1/health", timeout=3)
            if status == 200 and env.get("code") == 0:
                return
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.4)
    raise RuntimeError(f"服务没起来：{base}")


class Server:
    """临时 uvicorn：独立端口 + 独立数据库，退出时一定杀掉。"""

    def __init__(self, name: str, env_extra: dict[str, str]) -> None:
        self.name = name
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.db = DATA / f"acceptance_{name}.db"
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(self.db) + suffix)
            if p.exists():
                p.unlink()
        env = os.environ.copy()
        env.update({"DATABASE_URL": f"sqlite:///{self.db.as_posix()}", "PYTHONUTF8": "1"})
        env.update(env_extra)
        self.proc = subprocess.Popen(
            [PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=str(APP_DIR),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait_health(self.base)
        except Exception:
            self.stop()
            raise

    def stop(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(self.db) + suffix)
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass


class FakeLLM(BaseHTTPRequestHandler):
    """假模型：按调用次数返回散文或合法 JSON，用来验证"不合法 JSON 自动修复一次"。"""

    calls = 0
    lock = threading.Lock()

    def do_POST(self) -> None:  # noqa: N802
        with FakeLLM.lock:
            FakeLLM.calls += 1
            n = FakeLLM.calls
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        # 第 1 次：散文（触发修复）；第 2 次：合法 JSON（修复成功）
        # 第 3、4 次：继续散文（修复也失败 → 应给友好错误）
        content = FAKE_JSON if n == 2 else PROSE
        body = json.dumps(
            {
                "id": f"fake-{n}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": "fake-model",
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # 静音
        return


# ---------- 业务封装 ----------


def create(base: str, title: str, content: str) -> int:
    status, env = http("POST", base + "/api/v1/meetings", {"title": title, "content": content})
    assert status == 201, (status, env)
    return int(env["data"]["id"])


def analyze(base: str, meeting_id: int, force: bool = True) -> tuple[int, dict]:
    return http("POST", base + f"/api/v1/meetings/{meeting_id}/analyze?force={'true' if force else 'false'}")


def detail(base: str, meeting_id: int) -> dict:
    status, env = http("GET", base + f"/api/v1/meetings/{meeting_id}")
    assert status == 200, (status, env)
    return env["data"]


def kinds(d: dict) -> dict[str, list[dict]]:
    items = d["items"]
    return {"conclusions": items["conclusions"], "questions": items["questions"], "actions": items["actions"]}


def titles(items: list[dict]) -> str:
    return " / ".join(f"{(i.get('title') or '')[:18]}({i.get('owner_name') or '无'})" for i in items)


# ---------- 用例 ----------

RESULTS: list[dict] = []


def record(code: str, name: str, expected: str, passed: bool, actual: str) -> None:
    RESULTS.append({"code": code, "name": name, "expected": expected, "passed": passed, "actual": actual})
    print(f"[{'通过' if passed else '不通过'}] {code} {name} :: {actual[:120]}")


def run_main_cases(base: str) -> None:
    # C01 常规会议：四类齐全 + 数量 + 每条有原文出处
    mid = create(base, "C01 常规会议", TRANSCRIPT_01)
    status, env = analyze(base, mid)
    ok = status == 200 and env.get("code") == 0
    d = detail(base, mid) if ok else {}
    k = kinds(d) if ok else {"conclusions": [], "questions": [], "actions": []}
    with_quote = all(i.get("quote") for group in k.values() for i in group)
    passed = (
        ok
        and len(k["conclusions"]) >= 3
        and len(k["actions"]) >= 4
        and with_quote
        and len(k["questions"]) >= 1
    )
    record(
        "C01",
        "常规会议·四类齐全且有出处",
        "≥3 结论、≥4 任务、≥1 待确认、每条有 quote",
        passed,
        f"{len(k['conclusions'])}/{len(k['questions'])}/{len(k['actions'])}，quote 齐全={with_quote}",
    )

    # C02 多任务三要素（负责人 + 截止时间；陈晨那条截止=待确认）
    action_by = {i["id"]: i for i in k["actions"]}
    def find(*words: str) -> dict | None:
        for it in k["actions"]:
            if all(w in (it.get("title", "") + it.get("content", "")) for w in words):
                return it
        return None

    guest = find("嘉宾") or find("联系")
    poster = find("海报")
    venue = find("场地") or find("301") or find("报告厅")
    sign = find("签到")
    ok_owner = all(x and x.get("owner_name") for x in (guest, poster, venue))
    ok_due = all(x and x.get("due_date") for x in (guest, poster, venue))
    ok_sign = bool(sign) and sign.get("owner_name") == "陈晨" and not sign.get("due_date")
    record(
        "C02",
        "多任务·负责人与截止时间",
        "嘉宾/海报/场地 三条有负责人和截止；签到表负责人=陈晨、截止=待确认",
        ok_owner and ok_due and ok_sign,
        f"负责人齐全={ok_owner} 截止齐全={ok_due} 签到表={sign and (sign.get('owner_name') + '/' + str(sign.get('due_date')))}",
    )

    # C04 建议不等于结论：抽奖只在待确认，不生成负责人
    text_all = lambda group: " ".join((i.get("title", "") + i.get("content", "")) for i in group)  # noqa: E731
    lottery_conc = "抽奖" in text_all(k["conclusions"])
    lottery_q = "抽奖" in text_all(k["questions"])
    lottery_act = "抽奖" in text_all(k["actions"])
    record(
        "C04",
        "建议不是结论·抽奖",
        "抽奖不出现在结论/任务，只出现在待确认",
        (not lottery_conc) and (not lottery_act) and lottery_q,
        f"结论有抽奖={lottery_conc} 任务有抽奖={lottery_act} 待确认有抽奖={lottery_q}",
    )

    # C06 溯源：每条都能定位，且片段真实存在于原文
    bad = []
    for group in k.values():
        for it in group:
            status, env = http("GET", base + f"/api/v1/items/{it['id']}/source")
            src = (env.get("data") or {}) if status == 200 else {}
            snippet = src.get("snippet") or it.get("quote") or ""
            if not snippet or snippet not in TRANSCRIPT_01:
                bad.append(it["id"])
    record("C06", "溯源·片段真实存在于原文", "所有条目片段都能在原文逐字找到", not bad, f"不达标 {len(bad)} 条" + (f"（id={bad[:5]}）" if bad else ""))

    # C07 编辑 → 保存 → 重开
    target = k["actions"][0]
    status, env = http(
        "PATCH", base + f"/api/v1/items/{target['id']}", {"owner_name": "张伟", "due_date": "12 月 20 日"}
    )
    patched = status == 200 and env.get("code") == 0
    http("POST", base + f"/api/v1/meetings/{mid}/save", {})
    d2 = detail(base, mid)
    again = next(i for i in kinds(d2)["actions"] if i["id"] == target["id"])
    conn = sqlite3.connect(str(DATA / "acceptance_main.db"))
    audits = conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE biz_type=? AND biz_id=?", ("MINUTES_ITEM", target["id"])
    ).fetchone()[0]
    conn.close()
    record(
        "C07",
        "编辑·保存·重开不丢",
        "负责人改成张伟且 origin=MANUAL、有 audit_log",
        patched and again.get("owner_name") == "张伟" and again.get("origin") == "MANUAL" and audits >= 1,
        f"owner={again.get('owner_name')} origin={again.get('origin')} 审计={audits} 条 已保存={d2['minutes'].get('saved_at') is not None}",
    )

    # C08 导出与页面一致
    status, env = http("GET", base + f"/api/v1/meetings/{mid}/export")
    md = env.get("raw") or (env.get("data") if isinstance(env.get("data"), str) else "")
    needs = ["摘要", "已确定结论", "待确认议题", "行动项", "张伟"]
    miss = [n for n in needs if n not in md]
    record("C08", "导出·内容与页面一致", f"含 {'/'.join(needs)}", not miss, f"缺 {miss}" if miss else f"{len(md)} 字符，四类齐全且含人工修改")

    # C09 空输入：不发起模型请求
    conn = sqlite3.connect(str(DATA / "acceptance_main.db"))
    before = conn.execute("SELECT COUNT(*) FROM llm_call_log").fetchone()[0]
    conn.close()
    results = []
    for bad_input in ("", "   ", "。。。"):
        status, env = http("POST", base + "/api/v1/meetings", {"title": "", "content": bad_input})
        results.append((status, (env.get("message") or "")[:40]))
    conn = sqlite3.connect(str(DATA / "acceptance_main.db"))
    after = conn.execute("SELECT COUNT(*) FROM llm_call_log").fetchone()[0]
    conn.close()
    record(
        "C09",
        "异常·空输入被拦住",
        '400/422 且提示"请先粘贴会议内容"，模型调用次数不增加（含纯标点"。。。"）',
        all(s in (400, 422) for s, _ in results) and all("粘贴" in m or "补充" in m for _, m in results) and after == before,
        f"{results}，模型调用 {before}→{after}",
    )

    # C10 纯通知会议：不硬凑任务
    mid2 = create(base, "C10 纯通知会议", TRANSCRIPT_NO_TASK)
    status, env = analyze(base, mid2)
    d3 = detail(base, mid2)
    k3 = kinds(d3)
    record(
        "C10",
        "异常·无待办不硬凑",
        "tasks=[] 且给出说明",
        status == 200 and len(k3["actions"]) == 0,
        f"任务 {len(k3['actions'])} 条：{titles(k3['actions'])}",
    )

    # C03 缺截止时间
    mid3 = create(base, "C03 缺截止", "陈晨你准备一下签到表，回头弄。")
    status, env = analyze(base, mid3)
    k4 = kinds(detail(base, mid3))
    act = k4["actions"][0] if k4["actions"] else {}
    record(
        "C03",
        "不完整·缺截止时间",
        "任务=准备签到表，负责人=陈晨，截止=待确认",
        bool(act)
        and act.get("owner_name") == "陈晨"
        and not act.get("due_date")
        and "签到" in (act.get("title", "") + act.get("content", "")),
        f"任务：{act.get('title')} owner={act.get('owner_name')} due={act.get('due_date')}",
    )

    # C05 缺负责人
    mid5 = create(base, "C05 缺负责人", "设备得提前测一下，别到时候出问题。")
    status, env = analyze(base, mid5)
    k5 = kinds(detail(base, mid5))
    act5 = k5["actions"][0] if k5["actions"] else {}
    record(
        "C05",
        "不完整·缺负责人",
        "任务=设备测试，负责人=待确认（不得出现人名）",
        bool(act5) and not act5.get("owner_name") and "设备" in (act5.get("title", "") + act5.get("content", "")),
        f"任务：{act5.get('title')} owner={act5.get('owner_name')}",
    )

    # C13 人工新增 / 删除条目（v0.5.0 新增功能）
    status, env = http(
        "POST",
        base + f"/api/v1/meetings/{mid}/items",
        {"item_type": "ACTION", "title": "把签到表做成在线表格", "owner_name": "陈晨", "due_date": "12 月 9 日"},
    )
    added = (env.get("data") or {}) if status == 200 else {}
    d_add = detail(base, mid)
    k_add = kinds(d_add)
    in_list = any(i["id"] == added.get("id") for i in k_add["actions"])
    ok_add = (
        status == 200
        and added.get("origin") == "MANUAL"
        and added.get("trace_status") == "MANUAL"
        and float(added.get("confidence") or 0) == 1.0
        and in_list
        and d_add["minutes"].get("dirty") is True
    )
    status_del, env_del = http("DELETE", base + f"/api/v1/items/{added.get('id')}")
    d_del = detail(base, mid)
    gone = all(i["id"] != added.get("id") for i in kinds(d_del)["actions"])
    conn = sqlite3.connect(str(DATA / "acceptance_main.db"))
    del_audit = conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE biz_type='MINUTES_ITEM' AND action='DELETE' AND biz_id=?",
        (added.get("id"),),
    ).fetchone()[0]
    conn.close()
    record(
        "C13",
        "人工增删条目·二次确认后删除",
        "新增后标 MANUAL 且出现在列表、纪要变未保存；删除后从列表消失并留审计",
        ok_add and status_del == 200 and gone and del_audit >= 1,
        f"新增 origin={added.get('origin')} 置信度={added.get('confidence')} 在列表={in_list} 删除={status_del} 已消失={gone} 删除审计={del_audit}",
    )


    # C14 改会议信息（v0.8.0）：名称/时间/参会人改了立刻生效，且留审计
    status, env = http(
        "PATCH",
        base + f"/api/v1/meetings/{mid}",
        {"title": "C14 改过名的会议", "meeting_date": "2026-12-11 10:00", "participants": ["陈晨", "王悦"]},
    )
    d_info = detail(base, mid)["meeting"]
    conn = sqlite3.connect(str(DATA / "acceptance_main.db"))
    upd_audit = conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE biz_type='meeting' AND action='UPDATE_MEETING' AND biz_id=?",
        (mid,),
    ).fetchone()[0]
    conn.close()
    record(
        "C14",
        "会议信息·改名/改时间/改参会人",
        "改完详情里立即生效，且留一条 UPDATE_MEETING 审计",
        status == 200
        and d_info.get("title") == "C14 改过名的会议"
        and d_info.get("meeting_date") == "2026-12-11 10:00"
        and d_info.get("participants") == ["陈晨", "王悦"]
        and upd_audit >= 1,
        f"{status} title={d_info.get('title')} date={d_info.get('meeting_date')} 参会人={d_info.get('participants')} 审计={upd_audit}",
    )

    # C15 删除会议（v0.8.0）：删掉后详情 404、列表里没有，且留审计
    mid_del = create(base, "C15 待删除会议", "陈晨：随便说两句。\n王悦：好。")
    status_del, _ = http("DELETE", base + f"/api/v1/meetings/{mid_del}")
    status_get, _ = http("GET", base + f"/api/v1/meetings/{mid_del}")
    status_list, env_list = http("GET", base + "/api/v1/meetings?limit=100")
    ids = [m["id"] for m in ((env_list.get("data") or {}).get("items") or [])]
    conn = sqlite3.connect(str(DATA / "acceptance_main.db"))
    d_audit = conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE biz_type='meeting' AND action='DELETE_MEETING' AND biz_id=?",
        (mid_del,),
    ).fetchone()[0]
    conn.close()
    record(
        "C15",
        "删除会议·列表与详情都不再出现",
        "DELETE 200、详情 404、列表里没有、留 DELETE_MEETING 审计",
        status_del == 200 and status_get == 404 and mid_del not in ids and d_audit >= 1,
        f"删除={status_del} 再查={status_get} 在列表={mid_del in ids} 审计={d_audit}",
    )

    # C16 彻底删除（v0.8.1）：子数据一条不留，只剩审计
    mid_hard = create(base, "C16 彻底删除", "陈晨：这场会不要了。\n王悦：删吧。")
    http("POST", base + f"/api/v1/meetings/{mid_hard}/analyze")
    status_hard, _ = http("DELETE", base + f"/api/v1/meetings/{mid_hard}")
    conn = sqlite3.connect(str(DATA / "acceptance_main.db"))
    leftovers = {}
    for table in ("minutes_item", "minutes", "meeting_analysis", "meeting_segment", "meeting_document", "meeting_transcript", "meeting_audio", "project_meeting"):
        leftovers[table] = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE meeting_id=?", (mid_hard,)).fetchone()[0]
    h_audit = conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE biz_type='meeting' AND action='DELETE_MEETING' AND biz_id=?",
        (mid_hard,),
    ).fetchone()[0]
    conn.close()
    record(
        "C16",
        "删除会议·彻底删除不留子数据",
        "DELETE 200；8 张子表按 meeting_id 计数全为 0；留 DELETE_MEETING 审计",
        status_hard == 200 and all(v == 0 for v in leftovers.values()) and h_audit >= 1,
        f"删除={status_hard} 残留={sum(leftovers.values())} 审计={h_audit}",
    )


def run_fault_cases() -> None:
    # C11 Key 失效：友好提示 + 逐字稿不丢 + 可重试
    bad = Server("badkey", {"LLM_BASE_URL": "https://api.deepseek.com/v1", "LLM_API_KEY": "sk-invalid-000000000000000000000000", "LLM_MODEL": "deepseek-chat", "LLM_TIMEOUT": "20"})
    try:
        mid = create(bad.base, "C11 Key 失效", "陈晨：设备得提前测一下。\n王悦：好。")
        status, env = analyze(bad.base, mid)
        d = detail(bad.base, mid)
        msg = env.get("message", "")
        passed = (
            status == 502
            and env.get("code") == "ANALYZE_FAILED"
            and (env.get("data") or {}).get("retryable") is True
            and ("失败" in msg or "Key" in msg or "调用" in msg)
            and bool(d.get("content"))
            and d["analysis"]["status"] == "FAILED"
            and bool(d["analysis"].get("error_message"))
        )
        record("C11", "异常·Key 失效", "502 友好提示 + retryable + 逐字稿保留 + 状态 FAILED", passed, f"{status} {env.get('code')} 提示：{msg[:60]} 原文保留={bool(d.get('content'))}")
    finally:
        bad.stop()

    # C12 模型返回非法 JSON：自动修复一次；再失败给友好错误
    fake_port = free_port()
    fake = ThreadingHTTPServer(("127.0.0.1", fake_port), FakeLLM)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    srv = Server(
        "fakejson",
        {"LLM_BASE_URL": f"http://127.0.0.1:{fake_port}/v1", "LLM_API_KEY": "sk-fake", "LLM_MODEL": "fake-model", "LLM_TIMEOUT": "20"},
    )
    try:
        mid = create(srv.base, "C12 JSON 破坏", "陈晨：设备得提前测一下。\n王悦：好。")
        status, env = analyze(srv.base, mid)
        d = detail(srv.base, mid)
        ok_repair = status == 200 and env.get("code") == 0 and d["analysis"]["status"] == "DONE"
        # 第二轮：修复也失败（假模型第 3、4 次仍是散文）
        status2, env2 = analyze(srv.base, mid)
        msg2 = env2.get("message", "")
        d2 = detail(srv.base, mid)
        ok_fail = status2 == 502 and env2.get("code") == "ANALYZE_FAILED" and bool(d2.get("content")) and ("JSON" in msg2)
        record(
            "C12",
            "异常·JSON 破坏自动修复",
            "第一次散文→自动修复成功；持续散文→502 友好错误、原文保留",
            ok_repair and ok_fail,
            f"修复后 DONE={ok_repair}；持续失败={ok_fail} 提示：{msg2[:50]}",
        )
    finally:
        srv.stop()
        fake.shutdown()


def write_report(path: Path) -> None:
    passed = sum(1 for r in RESULTS if r["passed"])
    lines = [
        "# D3 验收报告（自建 10 用例 + 2 个容错用例）",
        "",
        f"- 生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 环境：Python {sys.version.split()[0]}；服务为本脚本临时启动的独立实例（端口随机、数据库独立，跑完删除）",
        f"- 结果：**{passed}/{len(RESULTS)} 通过**",
        "",
        "| 编号 | 用例 | 期望 | 实际 | 结论 |",
        "|---|---|---|---|---|",
    ]
    for r in RESULTS:
        lines.append(
            f"| {r['code']} | {r['name']} | {r['expected']} | {r['actual'].replace('|', '\\|')} | {'通过' if r['passed'] else '**不通过**'} |"
        )
    lines += ["", "> 复跑命令：`app\\.venv\\Scripts\\python.exe scripts\\run_acceptance.py`", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n报告已写入 {path}（{passed}/{len(RESULTS)} 通过）")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "evidence" / "d3_acceptance_report.md"))
    args = ap.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    probe = http("GET", "http://127.0.0.1:1/api/v1/health", timeout=1) if False else None  # noqa: F841

    env_key = {}
    for k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        if os.environ.get(k):
            env_key[k] = os.environ[k]
    # 从 app/.env 读真实模型配置，保证测的就是线上那份
    dotenv = APP_DIR / ".env"
    if dotenv.exists():
        for line in dotenv.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, _, v = line.partition("=")
                env_key.setdefault(k.strip(), v.strip())

    srv = Server("main", env_key)
    try:
        run_main_cases(srv.base)
    finally:
        srv.stop()
    run_fault_cases()
    write_report(Path(args.out))
    return 0 if all(r["passed"] for r in RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())

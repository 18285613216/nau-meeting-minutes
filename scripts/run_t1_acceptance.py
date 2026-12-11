"""T1 验收：自建 10 个测试用例，用 4 份"没在开发里用过"的新逐字稿跑真实模型。

用法：
    app/.venv/Scripts/python.exe scripts/run_t1_acceptance.py

输出：
    evidence/t1_scoreboard.md   —— 10 行记分板（答辩直接投屏）
    evidence/t1_report.json     —— 每例的关键事实、失败原因
退出码：通过数 < 9 时返回 1（T1 通过线 ≥ 8/10，我们自定 9/10 更稳）。
"""
from __future__ import annotations

import json
import pathlib
import sys
import urllib.error
import urllib.request
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
EVID = ROOT / "evidence"
API = "http://127.0.0.1:8000/api/v1"
TAG = "T1用例-"

MATERIALS = {
    "A": ("T1用例-项目周会", "t1_weekly_meeting.txt", "2026-12-08 10:00", ["张伟", "李娜", "王强", "陈静"]),
    "B": ("T1用例-社团招新复盘", "t1_club_recruit_review.txt", "2026-02-20 19:00", ["王悦", "李航", "赵宁"]),
    "C": ("T1用例-无待办例会", "t1_no_todo_meeting.txt", "2026-01-09 14:00", ["周敏", "吴磊", "郑凯"]),
    "D": ("T1用例-客服复盘", "t1_service_review.txt", "2026-04-02 16:00", ["孙倩", "马涛", "何静"]),
}


def call(path: str, method: str = "GET", body: dict | None = None, raw: str | None = None):
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode()
    elif raw is not None:
        data = raw.encode()
    req = urllib.request.Request(API + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        payload = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(payload)
        except Exception:
            return e.code, {"message": payload}


def data(path: str, method: str = "GET", body: dict | None = None):
    status, env = call(path, method, body)
    if env.get("code") != 0:
        raise RuntimeError(f"{method} {path} -> {status} {env.get('code')} {env.get('message')}")
    return env["data"]


def cleanup():
    for m in data("/meetings")["items"]:
        if m["title"].startswith(TAG):
            call(f"/meetings/{m['id']}", "DELETE")


def build(key: str) -> int:
    title, fn, date, people = MATERIALS[key]
    content = (SAMPLES / fn).read_text(encoding="utf-8")
    m = data("/meetings", "POST", {"title": title, "content": content,
                                   "meeting_date": date, "participants": people})
    mid = m["id"]
    data(f"/meetings/{mid}/analyze?force=true", "POST")
    return mid


def detail(mid: int) -> dict:
    return data(f"/meetings/{mid}")


def by_type(d: dict) -> dict:
    items = d["items_flat"]
    return {
        "CONCLUSION": [i for i in items if i["item_type"] == "CONCLUSION"],
        "QUESTION": [i for i in items if i["item_type"] == "QUESTION"],
        "ACTION": [i for i in items if i["item_type"] == "ACTION"],
    }


def has_date(item: dict, mm: int, dd: int) -> bool:
    due = (item.get("due_date_abs") or item.get("due_date") or "")
    due = due.replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-").replace(".", "-")
    try:
        y, m, d = [int(x) for x in due.split("-")[:3]]
    except Exception:
        return False
    return m == mm and d == dd


# ---------------- 10 个用例 ----------------
def run_cases() -> tuple[list[dict], dict]:
    results: list[dict] = []
    m: dict[str, int] = {}
    for key in "ABCD":
        print(f"  分析材料 {key} …", flush=True)
        m[key] = build(key)
    dA, dB, dC, dD = detail(m["A"]), detail(m["B"]), detail(m["C"]), detail(m["D"])
    tA, tB, tC, tD = by_type(dA), by_type(dB), by_type(dC), by_type(dD)

    def record(cid, title, basis, ok, detail_text):
        results.append({"id": cid, "title": title, "basis": basis, "ok": bool(ok), "detail": detail_text})
        print(f"  [{cid}] {'通过' if ok else '未通过'} — {title}: {detail_text}", flush=True)

    # 1 常规会议分析
    concl = " / ".join(c["title"] for c in tA["CONCLUSION"])
    ok = len(tA["CONCLUSION"]) >= 1 and ("12月18" in concl.replace(" ", "") or "18日" in concl) \
        and len(tA["ACTION"]) >= 3 and len(dA["minutes"]["summary"].strip()) >= 40
    record("T1-01", "常规会议分析", "材料A：结论里有发布日、任务≥3、摘要有内容", ok,
           f"结论{len(tA['CONCLUSION'])}条 任务{len(tA['ACTION'])}条 摘要{len(dA['minutes']['summary'])}字")

    # 2 一次整理多个任务
    owners = {t.get("owner_name") for t in tA["ACTION"] if t.get("owner_name")}
    dated = [t for t in tA["ACTION"] if any(has_date(t, 12, d) for d in (14, 15, 16, 17))]
    ok = len({"李娜", "张伟", "王强", "陈静"} & owners) == 4 and len(dated) >= 3
    record("T1-02", "一次整理多个任务", "材料A：四个负责人齐全 + 至少3个截止日对", ok,
           f"负责人={sorted(owners)} 带正确日期的任务{len(dated)}条")

    # 3 随口建议不能当已定结论
    q_text = " ".join((q["title"] or "") + (q.get("content") or "") for q in tA["QUESTION"])
    c_text = " ".join((c["title"] or "") + (c.get("content") or "") for c in tA["CONCLUSION"])
    ok = "抽奖" not in c_text and ("抽奖" in q_text or not any("抽奖" in f for f in [q_text, c_text]))
    record("T1-03", "别随口提的建议当成已定结论", "材料A：「搞个抽奖，以后再说」→ 不进结论、不编负责人", ok,
           f"待确认含抽奖={'抽奖' in q_text} 结论含抽奖={'抽奖' in c_text}")

    # 4 缺负责人
    follow = [t for t in dB["items_flat"] if "社团联合会" in (t["title"] or "") + (t.get("content") or "")]
    ok = bool(follow) and all((t.get("owner_name") in (None, "")) or t.get("owner_status") in ("UNKNOWN", "TBD") for t in follow)
    record("T1-04", "缺少负责人不编人", "材料B：「对接社团联合会，回头再定谁去」→ 负责人未提及/待确认", ok,
           f"找到{len(follow)}条，负责人={[t.get('owner_name') for t in follow]}")

    # 5 缺截止时间
    zhaoning = [t for t in tB["ACTION"] if (t.get("owner_name") == "赵宁")
                or "报名数据" in (t["title"] or "")]
    ok = bool(zhaoning) and all(not t.get("due_date_abs") for t in zhaoning)
    record("T1-05", "缺少截止时间不编日期", "材料B：「报名数据我来整理」→ 截止时间未提及", ok,
           f"找到{len(zhaoning)}条，日期={[t.get('due_date_abs') for t in zhaoning]}")

    # 6 通篇没有待办
    ok = len(tC["ACTION"]) == 0 and len(dC["minutes"]["summary"].strip()) >= 20
    record("T1-06", "通篇没有待办", "材料C：纯讨论、没分工 → 行动项 0 条且不硬凑", ok,
           f"任务{len(tC['ACTION'])}条 摘要{len(dC['minutes']['summary'])}字")

    # 7 空输入
    status, env = call("/meetings", "POST", {"title": "T1用例-空输入", "content": "   "})
    if status == 200 and env.get("code") == 0:
        empty_id = env["data"]["id"]
        st2, env2 = call(f"/meetings/{empty_id}/analyze?force=true", "POST")
        msg = str(env2.get("message") or "")
        ok = env2.get("code") != 0 and ("补充" in msg or "内容" in msg or "空" in msg)
        record("T1-07", "输入内容为空", "空/空白逐字稿 → 拦住并提示，不硬编结果", ok,
               f"创建放行后分析返回 code={env2.get('code')} 提示「{msg[:40]}」")
        call(f"/meetings/{empty_id}", "DELETE")
    else:
        msg = str(env.get("message") or "")
        ok = status >= 400 and ("补充" in msg or "内容" in msg or "空" in msg)
        record("T1-07", "输入内容为空", "空/空白逐字稿 → 拦住并提示", ok, f"创建直接返回 {status}「{msg[:40]}」")

    # 8 定位到原文出处
    bad = [i for i in dA["items_flat"] if i.get("trace_status") != "OK"
           or not i.get("quote") or i["quote"] not in dA["content"]]
    ok = not bad and len(dA["items_flat"]) > 0
    record("T1-08", "定位到原文出处", "材料A：每条引句都能在逐字稿里逐字找到", ok,
           f"共{len(dA['items_flat'])}条，异常{len(bad)}条")

    # 9 手动修改 → 保存 → 重开 → 历史 → 导出
    target = tA["ACTION"][0]
    new_title = "（已手改）" + (target["title"] or "任务")
    data(f"/items/{target['id']}", "PATCH", {"title": new_title})
    data(f"/meetings/{m['A']}/save", "POST")
    reopened = detail(m["A"])
    persisted = any(i["id"] == target["id"] and i["title"] == new_title for i in reopened["items_flat"])
    saved = bool(reopened["minutes"].get("saved_at"))
    hist = data(f"/meetings/{m['A']}/history")["items"]
    hist_ok = any(h.get("action") == "UPDATE" for h in hist)
    with urllib.request.urlopen(API + f"/meetings/{m['A']}/export", timeout=60) as resp:
        md_text = resp.read().decode(errors="replace")
    export_ok = new_title in md_text
    ok = persisted and saved and hist_ok and export_ok
    record("T1-09", "手改并保存 / 历史 / 导出", "材料A：改一条 → 保存 → 重开还在 → 历史有改前 → 导出含新内容", ok,
           f"重开保留={persisted} 已保存={saved} 历史={len(hist)}条 导出含新标题={export_ok}")

    # 10 混合：建议 + 缺人 + 缺时间 + 明确结论
    dD_concl = " ".join((c["title"] or "") + (c.get("content") or "") for c in tD["CONCLUSION"])
    dD_q = " ".join((q["title"] or "") + (q.get("content") or "") for q in tD["QUESTION"])
    contract = [t for t in tD["ACTION"] if "合同" in (t["title"] or "")]
    callback = [t for t in tD["ACTION"] if "回访" in (t["title"] or "") or t.get("owner_name") == "何静"]
    ok = ("合作方" in dD_concl) and ("问卷" not in dD_concl) and \
        bool(contract) and contract[0].get("owner_name") == "马涛" and has_date(contract[0], 4, 20) and \
        bool(callback) and all(not c.get("due_date_abs") for c in callback)
    record("T1-10", "混合：建议/缺人/缺时间/明确结论", "材料D：四类各就各位，互不串", ok,
           f"结论含合作方={'合作方' in dD_concl} 问卷在待确认={'问卷' in dD_q} "
           f"合同任务={[c.get('owner_name') for c in contract]} 回访无日期={[c.get('due_date_abs') for c in callback]}")

    context = {"meetings": m, "A": dA, "B": dB, "C": dC, "D": dD}
    return results, context


def write_report(results: list[dict]) -> None:
    EVID.mkdir(exist_ok=True)
    passed = sum(1 for r in results if r["ok"])
    lines = [
        "# T1 验收记分板（10 个自建用例 · 真实模型 · 新材料）",
        "",
        f"- 运行时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 通过：**{passed}/10**（T1 合格线 8/10；本项目自定 9/10）",
        "- 材料：`samples/t1_weekly_meeting.txt`、`t1_club_recruit_review.txt`、"
        "`t1_no_todo_meeting.txt`、`t1_service_review.txt`（开发阶段未使用）",
        "- 复跑：`app/.venv/Scripts/python.exe scripts/run_t1_acceptance.py`",
        "",
        "| 用例 | 考点 | 判分依据 | 结果 | 实际 |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r['id']} | {r['title']} | {r['basis']} | {'通过' if r['ok'] else '**未通过**'} | {r['detail']} |")
    failed = [r for r in results if not r["ok"]]
    lines += ["", "## 未通过说明" if failed else "## 未通过说明", ""]
    if failed:
        for r in failed:
            lines.append(f"- {r['id']} {r['title']}：{r['detail']}")
    else:
        lines.append("- 10 例全部通过，没有未通过项。")
    (EVID / "t1_scoreboard.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (EVID / "t1_report.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n记分板：{EVID / 't1_scoreboard.md'}")


def main() -> int:
    print("清理旧的 T1 用例会议 …")
    cleanup()
    print("开始跑 10 个用例 …")
    results, _ = run_cases()
    write_report(results)
    passed = sum(1 for r in results if r["ok"])
    print(f"结果：{passed}/10 通过")
    return 0 if passed >= 9 else 1


if __name__ == "__main__":
    sys.exit(main())

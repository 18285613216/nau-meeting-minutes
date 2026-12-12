"""一键造演示数据：1 个项目 + 3 场会，自动整理并保存。

不联网也能跑：没有配置 API Key 时走规则模式(mock)；配了 Key 就用真实模型（约 20 秒）。
用法（在项目根目录）：
    .venv\\Scripts\\python scripts\\seed_demo.py
    .venv\\Scripts\\python scripts\\seed_demo.py --reset   # 先清空本机数据库再造
"""
from __future__ import annotations

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from app.db.base import SessionLocal, engine, init_db  # noqa: E402
from app.db.models import Base  # noqa: E402
from app.services import meetings as M  # noqa: E402
from app.services import projects as P  # noqa: E402

DEMO = [
    ("meeting_01.txt", "AI 应用实践分享会筹备讨论"),
    ("meeting_02.txt", "筹备进展与活动安排调整"),
    ("meeting_03_no_task.txt", "12月11日碰头会（进度核对）"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="先清空本机数据库")
    args = ap.parse_args()

    if args.reset:
        Base.metadata.drop_all(bind=engine)
        print("[..] 已清空本机数据库")
    init_db()

    db = SessionLocal()
    try:
        proj = P.create_project(db, "AI 应用实践分享会（答辩演示）", "演示用：3 场会，前后有进展变化")
        print(f"[OK] 项目 #{proj['id']} {proj['name']}")

        for name, title in DEMO:
            path = ROOT / "samples" / name
            if not path.is_file():
                print(f"[!!] 缺少样例 {name}，跳过")
                continue
            content = path.read_text(encoding="utf-8")
            m = M.create_meeting(db, content=content, title=title, project_id=proj["id"])
            r = M.analyze_meeting(db, m.id)
            M.save_minutes(db, m.id)
            rows = db.execute(__import__("sqlalchemy").text(
                "select item_type, count(*) from minutes_item "
                "where minutes_id = (select max(id) from minutes where meeting_id=:mid) "
                "group by item_type"), {"mid": m.id}).all()
            c = {k: v for k, v in rows}
            print(f"[OK] 会议 #{m.id} {title}：结论 {c.get('CONCLUSION', 0)} / "
                  f"待确认 {c.get('QUESTION', 0)} / 行动项 {c.get('ACTION', 0)}")

        sug = db.execute(
            __import__("sqlalchemy").text(
                "select count(*) from task_suggestion where decision='PENDING'"
            )
        ).scalar()
        tasks = db.execute(__import__("sqlalchemy").text("select count(*) from task")).scalar()
        print(f"[OK] 待确认建议 {sug} 条、任务 {tasks} 条")
        print("\n启动：start.bat   然后打开 http://127.0.0.1:8000")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())

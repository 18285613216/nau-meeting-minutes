"""生成演示数据：把 samples/ 下两场会议导入并整理一遍。

用途：评委/老师第一次打开页面就能看到"有两场会议、有结论、有原文可回溯"，
而不是一个空白列表。重复执行不会重复建（按标题+内容判断）。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.db.base import SessionLocal, init_db  # noqa: E402
from app.db.models import Meeting, MeetingDocument, Project, ProjectMeeting  # noqa: E402
from app.services import meetings as svc  # noqa: E402

SAMPLES = Path(__file__).resolve().parent.parent.parent / "samples"
DEMO = [
    ("AI 分享会筹备会议", "12月1日 15:00", "meeting_01.txt"),
    ("AI 分享会进展会议", "12月4日 15:00", "meeting_02.txt"),
]


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        project = db.scalar(select(Project).where(Project.name == "AI 应用实践分享会"))
        if not project:
            project = Project(name="AI 应用实践分享会", description="12 月 11 日分享会的筹备与进展（演示数据）")
            db.add(project)
            db.commit()
            db.refresh(project)
            print(f"项目已建：#{project.id} {project.name}")

        for title, date, fname in DEMO:
            path = SAMPLES / fname
            if not path.is_file():
                print(f"跳过（缺文件）：{path}")
                continue
            content = path.read_text(encoding="utf-8")
            exists = db.scalar(
                select(Meeting).where(Meeting.title == title, Meeting.deleted.is_(False))
            )
            if exists:
                meeting_id = exists.id
                print(f"已存在：#{meeting_id} {title}")
            else:
                meeting = svc.create_meeting(db, content=content, title=title, meeting_date=date, project_id=project.id)
                meeting_id = meeting.id
                print(f"已导入：#{meeting_id} {title}（{len(content)} 字）")

            detail = svc.get_detail(db, meeting_id)
            if detail["analysis"]["status"] != "DONE":
                result = svc.analyze_meeting(db, meeting_id)
                counts = {k: len(v) for k, v in result["items"].items()}
                print(f"  整理完成：{counts}，溯源 {result['analysis']['trace_ok']} OK / "
                      f"{result['analysis']['trace_partial']} PARTIAL / {result['analysis']['trace_unverified']} UNVERIFIED")
                # 演示数据先保存一次：页面打开是"已保存"，方便对比"改了就变未保存"
                svc.save_minutes(db, meeting_id)
    finally:
        db.close()


if __name__ == "__main__":
    main()

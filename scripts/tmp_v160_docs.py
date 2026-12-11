"""v1.6.0（S1 项目层）文档：功能清单、测试用例、README、协作日志、计划打勾。"""
import pathlib

root = pathlib.Path(r"D:\NAU-AI-Camp")

p = list((root / "docs").glob("01_*.md"))[0]
s = p.read_text(encoding="utf-8").rstrip()
s += """

| F55 | 项目层：一个项目串多场会议 | T2 | 项目列表（会议数 / 任务统计 / 待确认建议）、项目详情（会议时间线按 seq、结论/待确认/行动项统计、任务状态统计）、新建/改名项目、把已有会议移入项目 | `GET/POST /projects`、`GET/PATCH /projects/{id}`、`POST /projects/{id}/meetings`、`DELETE /projects/{id}/meetings/{mid}` | 每场会议必须有项目：创建时没指定就落到"默认项目"；一场会议只能在一个项目里 |
| F56 | 会议归属与"第几场" | T2 | 详情页标题下显示「本项目第 N 场（共 M 场）· 项目名 · 上一场：xxx」，点项目名回项目页；换项目时任务跟着走，移出后 seq 自动重排 1..N | 详情接口新增 `project{project_id,name,seq,total,prev}` | `project_meeting.meeting_id` 唯一，避免同一场会算两次进度 |
"""
p.write_text(s + "\n", encoding="utf-8")

p = list((root / "docs").glob("04_*.md"))[0]
s = p.read_text(encoding="utf-8").rstrip()
s += """

### C35 项目时间线与会议归属（v1.6.0）

- **前置**：新建项目「分享会筹备」，把 3 场会议移入
- **预期**：
  1. 项目页按 1、2、3 顺序列出会议，显示每场"已整理/未整理"和结论/待确认/行动项条数；
  2. 统计卡正确显示本项目任务总数与待办/进行中/完成/取消；
  3. 详情页标题下显示「本项目第 2 场（共 3 场）」，有"上一场"链接；
  4. 同一场会议移到另一个项目后，旧项目里不再出现（不会两边都算）；
  5. 把会议移出项目后，剩下会议序号重排成 1..N，不留空号。

### C36 换项目任务跟着走

- **步骤**：会议 A 整理并保存（产生任务）→ 把 A 移到另一个项目
- **预期**：新项目任务统计里出现 A 的任务，旧项目统计里减掉；任务本身的来源会议不变。
"""
p.write_text(s + "\n", encoding="utf-8")

p = root / "README.md"
s = p.read_text(encoding="utf-8")
anchor = "## v1.5.2 摘要框正好四行、返回列表移到最左、补 T2 映射表"
entry = """## v1.6.0 项目层：一个项目串多场会议

T2 第 2 条核心（G5/G6）落地：

- 新增项目页 `/projects.html`：左边项目列表，右边项目详情——会议时间线（第 1/2/3 场）、
  结论/待确认/行动项统计、任务状态统计、项目改名、把已有会议移进项目。
- **每场会议必须属于一个项目**：创建时没指定就落到"默认项目"，老数据一次性补齐归属。
- 详情页标题下多了「本项目第 N 场（共 M 场）· 上一场：xxx」，点项目名回项目页。
- 会议换项目时，它同步出来的任务一起跟过去；移出会议后序号自动重排，不留空号。
- 新接口：`GET/POST /projects`、`GET/PATCH /projects/{id}`、`POST /projects/{id}/meetings`、
  `DELETE /projects/{id}/meetings/{mid}`；`pytest` 78 passed。
- 截图：`evidence/v160_projects.png`、`v160_detail_line.png`。

"""
assert anchor in s
s = s.replace(anchor, entry + anchor, 1)
p.write_text(s, encoding="utf-8")

p = root / "AI协作日志.md"
s = p.read_text(encoding="utf-8").rstrip()
row = ("| 2026-12-12 | v1.6.0（S1 项目层） | 项目服务/接口/项目页/会议归属与第几场/换项目任务跟随/移出重排；"
       "老会议一次性 backfill 到默认项目 | AI 写 service+API+页面+6 条用例；人工定规则（每场会必须归属、"
       "只允许一个项目、移出后重排） | `pytest` 78 passed；实测项目页 3 场会、统计 5 任务；"
       "详情页显示「本项目第 1 场（共 3 场）」 | 踩坑：TaskSuggestion 用的是 decision 不是 status；"
       "setsid 在 MSYS 不可用，服务改用后台 job 启动 |")
p.write_text(s + "\n" + row + "\n", encoding="utf-8")

p = root / "docs/09_T2收口与提交计划.md"
s = p.read_text(encoding="utf-8")
s = s.replace("### S1 项目层（半天）", "### S1 项目层（半天）——✅ v1.6.0 完成")
p.write_text(s, encoding="utf-8")
print("docs ok")

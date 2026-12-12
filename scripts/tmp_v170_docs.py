"""v1.7.0 文档：S2 跨会议差异建议。"""
import pathlib

root = pathlib.Path(r"D:\NAU-AI-Camp")

# 版本号
p = root / "app/app/config.py"
s = p.read_text(encoding="utf-8").replace('version: str = "1.6.0"', 'version: str = "1.7.0"', 1)
p.write_text(s, encoding="utf-8")

# docs/01 功能清单
p = list((root / "docs").glob("01_*.md"))[0]
s = p.read_text(encoding="utf-8").rstrip()
s += """

| F57 | 跨会议差异建议 | T2 | 每场会整理完自动对比项目里的未完成任务：出现"已经/已发/已确认/测过"→ 建议完成；"不做了/取消了"→ 建议取消；负责人/规范日期变了→ 建议更新；项目里没有的新行动项 → 建议新增。全部只写 `task_suggestion`（PENDING），任务本身一条都不动 | `GET /meetings/{id}/suggestions`、`GET /projects/{id}/suggestions` | 本场新行动项保存时自动建任务，对应"新增"建议归档为自动采纳（AUTO），避免已建任务还挂着建议 |
"""
p.write_text(s + "\n", encoding="utf-8")

# docs/01 映射表更新
p = list((root / "docs").glob("01_*.md"))[0]
s = p.read_text(encoding="utf-8")
s = s.replace("| G7 差异比对 | **未做**：跨会议\"进度更新/已完成/新增/取消\"建议还没有 | 缺 | T2 分差重点 |",
              "| G7 差异比对 | 跨会议建议：完成/取消/更新/新增四类，带原文依据 | 已有 | F57；v1.7.0 |", 1)
s = s.replace("| G8 确认后写入 | **未做**：建议默认 pending、点确认才写库，这套还没有 | 缺 | T2 分差重点 |",
              "| G8 确认后写入 | 建议已默认 PENDING；**确认/忽略按钮还没做**（S3） | 部分 | F57；S3 补 |", 1)
s = s.replace("| G5 项目管理 | **未做**：目前一场会议一条记录，没有\"项目\"这一层 | 缺 | T2 必做，需补 Project 表与项目页 |",
              "| G5 项目管理 | 项目页 + 时间线，会议可归项目 | 已有 | F55/F56；v1.6.0 |", 1)
s = s.replace("| G6 多对多归属 | **未做** | 缺 | 依赖 G5 |",
              "| G6 多对多归属 | 一场会只挂一个项目（有意收紧，避免重复计数） | 部分 | 与官方\"多对多\"不同，答辩要说明取舍 |", 1)
p.write_text(s, encoding="utf-8")

# docs/04 测试用例
p = list((root / "docs").glob("04_*.md"))[0]
s = p.read_text(encoding="utf-8").rstrip()
s += """

### C37 跨会议差异建议（v1.7.0）

- **前置**：项目里第 1 场已整理并保存出任务；第 2 场逐字稿包含"已经…/已发…/不做了"等说法
- **步骤**：第 2 场点「重新整理」
- **预期**：
  1. 详情页出现「跨会议建议 N 条待确认」，标签分「完成/取消/新增/更新」；
  2. 每条带依据原文引文 + 一句理由（如"本场说'已发'，而这条任务上一场还是「DOING」"）；
  3. **任务列表一条都没变**（建议只写 `task_suggestion`，decision=PENDING）；
  4. 项目页「待确认建议」数与建议条数一致；
  5. 同一场重复「重新整理」不产生重复建议（按 meeting_id+fingerprint 去重）；
  6. 本场新行动项保存后自动建任务，对应"新增"建议变 ACCEPTED（confirmation_type=AUTO）。
- **实测**：第 3 场（12/11 碰头会）生成 4 条——完成 ×3（海报/嘉宾/设备）+ 新增 ×1（报名名单最终版），任务状态未被改动。
- **自动化**：`app/tests/test_suggestions.py`（4 条）。
"""
p.write_text(s + "\n", encoding="utf-8")

# README
p = root / "README.md"
s = p.read_text(encoding="utf-8")
anchor = "## v1.6.0 项目层：一个项目串多场会议"
entry = """## v1.7.0 跨会议差异建议：先建议，后写库

T2 的第二块核心——**跨会议进度比对**，原则是"绝不静默覆盖"：

- 每场会整理完，自动拿本场条目和项目里未完成的任务比：
  - 出现「已经 / 已发 / 已确认 / 测过 / 定了」→ 建议「完成」；
  - 出现「不做了 / 取消了 / 暂停」→ 建议「取消」；
  - 负责人变了、或拿到规范日期（YYYY-MM-DD）→ 建议「更新」；
  - 项目里没有的新行动项 → 建议「新增」。
- **建议只写 `task_suggestion`（PENDING），任务表一条都不动**；详情页新增「跨会议建议」卡片，
  每条带依据引文和一句理由。
- 本场新行动项在保存时仍自动建任务（不算跨会议覆盖），对应"新增"建议自动归档为
  `ACCEPTED / AUTO`，不会一边有任务一边挂着建议。
- 幂等：同一场重复「重新整理」，按 `meeting_id + fingerprint` 去重，不会翻倍。
- 实测：第 3 场碰头会生成 4 条（完成 ×3 + 新增 ×1），任务状态没被改动；`pytest` 82 passed。
- 新接口：`GET /meetings/{id}/suggestions`、`GET /projects/{id}/suggestions`。

"""
assert anchor in s
s = s.replace(anchor, entry + anchor, 1)
s = s.replace("| 跨会议差异建议 | ⬜ T2 |", "| 跨会议差异建议 | ✅ v1.7.0（建议-确认待 S3） |", 1)
p.write_text(s, encoding="utf-8")

# 协作日志
p = root / "AI协作日志.md"
s = p.read_text(encoding="utf-8").rstrip()
row = ("| 2026-12-12 | v1.7.0 | S2 跨会议差异建议：`services/suggestions.py` 生成完成/取消/更新/新增四类建议，"
       "只写 task_suggestion（PENDING）；详情页建议卡片；项目页待确认计数 | "
       "AI 设计评分/去重/门槛；人工定原则（建议不动任务、新增自动采纳） | "
       "`pytest` 82 passed；实测第 3 场 4 条建议、任务零改动 | "
       "教训：匹配用二字组+去动词噪声，'发群/群里'这类口头语会把两件事误判成一件，必须进填充词表 |")
p.write_text(s + "\n" + row + "\n", encoding="utf-8")

# docs/09 打勾
p = list((root / "docs").glob("09_*.md"))[0]
s = p.read_text(encoding="utf-8")
s = s.replace("**S2 跨会议差异**", "**S2 跨会议差异（✅ v1.7.0）**", 1)
p.write_text(s, encoding="utf-8")
print("docs ok")

"""v1.2.0 文档：功能清单、测试用例、README、协作日志。"""
import pathlib

root = pathlib.Path(r"D:\NAU-AI-Camp")

# ---- docs/01 功能清单 ----
p = list((root / "docs").glob("01_*.md"))[0]
s = p.read_text(encoding="utf-8").rstrip()
s += """

| F49 | 逐字稿版本与人工校对 | T2 | 原文面板显示「逐字稿 第 N 版 · 未校对/已校对」；点「校对文字」打开左右对照弹窗：左边 ASR 原文只读留底，右边可改；保存后替换逐字稿并重建分句，原 ASR 文本留在 `meeting_transcript.original_content`，审计记 `TRANSCRIPT_CORRECT` | `PATCH /api/v1/meetings/{id}/transcripts/{tid}`、`GET /api/v1/meetings/{id}/transcripts/{tid}` | 保存后提示「需要再点重新整理」，不自动重跑分析（避免悄悄改结论） |
"""
p.write_text(s + "\n", encoding="utf-8")

# ---- docs/04 测试用例 ----
p = list((root / "docs").glob("04_*.md"))[0]
s = p.read_text(encoding="utf-8").rstrip()
s += """

### C29 语音转写后人工校对（v1.2.0）

- **前置**：新建会议（有手打逐字稿）；`POST /meetings/{id}/audio` 上传一段短音频（≤25MB，mp3/wav/m4a/flac/ogg/webm/aac/mp4）
- **步骤**：打开详情 → 原文面板出现「逐字稿 第 N 版 · 未校对」→ 点「校对文字」→ 改掉同音错字 → 保存校对
- **预期**：
  1. 弹窗左边是 ASR 原文（只读），右边是可编辑文本；
  2. 保存后提示「已保存第 N 版校对稿」，面板变「已校对」；
  3. 逐字稿内容被替换、分句重建；
  4. `meeting_transcript.original_content` 保留原 ASR 文本，审计有 `TRANSCRIPT_CORRECT`；
  5. 空内容保存被拒（400，提示不能为空）；
  6. 别的会议的逐字稿 id 不能拿来改（404）。
- **实测**：13.5 秒中文音频 CPU `small/int8` 转写 2.9 秒；校对后内容与分句同步更新。
- **自动化**：`app/tests/test_transcript_correct.py`（2 条）。
"""
p.write_text(s + "\n", encoding="utf-8")

# ---- README ----
p = root / "README.md"
s = p.read_text(encoding="utf-8")
anchor = "## v1.1.2 新建会议提示语贴合当前行为"
entry = """## v1.2.0 语音接入核查 + 逐字稿人工校对

T2 第一块（语音）从“能转写”补到“能校对”：

- **核查结论**：短音频上传（mp3/wav/m4a/flac/ogg/webm/aac/mp4，单个 ≤25MB）已可用；
  本地 faster-whisper CPU 转写，13.5 秒中文音频约 2.9 秒出稿（`small/int8`），
  同音字会有误差（陈晨/晨晨、教二楼/叫二楼），所以校对这一步是必须的。
- **新增校对界面**：详情页原文面板显示「逐字稿 第 N 版 · 未校对/已校对」，
  点「校对文字」弹出左右对照：左 ASR 原文只读留底，右可改；保存后替换逐字稿、重建分句，
  原 ASR 文本存进 `meeting_transcript.original_content`，审计记 `TRANSCRIPT_CORRECT`。
- 保存后提示「再点重新整理」，**不自动重跑分析**——避免用户没同意就改了结论。
- 新接口：`GET /meetings/{id}/transcripts/{tid}`（取对照用全文）、
  `PATCH /meetings/{id}/transcripts/{tid}`（保存校对）；`pytest` 66 passed。
- 截图：`evidence/v120_proof_modal.png`、`v120_detail_before.png`、`v120_detail_after.png`。

"""
assert anchor in s
s = s.replace(anchor, entry + anchor, 1)
p.write_text(s, encoding="utf-8")

# ---- 协作日志 ----
p = root / "AI协作日志.md"
s = p.read_text(encoding="utf-8").rstrip()
row = ("| 2026-12-11 | v1.2.0 | 语音接入核查 + 逐字稿人工校对：新增 GET/PATCH transcript 接口、"
       "校对弹窗（ASR 原文对照）、已校对状态显示；原 ASR 文本留底，审计 TRANSCRIPT_CORRECT | "
       "AI 写后端服务/路由/测试与前端弹窗；人工定交互（左原文右可改、保存不自动重跑分析） | "
       "`pytest` 66 passed；真实音频 13.5s→2.9s；CDP 实测：弹窗打开、47 字可改、保存后状态变「已校对」 | "
       "教训：新增面板控件先确认原有 DOM 节点（删 srcKey 导致 render 抛错、按钮全挂） |")
p.write_text(s + "\n" + row + "\n", encoding="utf-8")
print("docs ok")

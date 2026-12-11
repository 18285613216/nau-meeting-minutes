# AI 协作日志

> 规则：每天至少一行。四列缺一不可，尤其最后一列——评委问"这是你做的还是 AI 做的"时，这份日志就是答案。
> 建议每天收工前花 15 分钟补，不要周末一次性编（编的痕迹很明显）。

| 日期 | 我让 AI 做什么（任务/原话） | AI 产出 | 我改了什么 / 怎么验证的 |
|---|---|---|---|
| 2026-12-11 | 读 6 份课程材料与赛题规则，拆 T1/T2 功能与验收点 | 规则要点、评分映射、两周排期 | 我把"10 个用例"落到具体输入上，补了抽奖/缺负责人/空输入的判定标准；核对了 PDF 原文第 3 页的通过线 |
| 2026-12-11 | 执行 Step 0：目录归位、装 Python 3.12、建 venv、写最小骨架 | `run.py`/`main.py`/`envelope.py`/`start.bat`/`requirements.txt`/原生页面 | 我坚持"先跑通再写业务"：逐条 curl 验证 `code=0`、`/docs` 200、`pytest` 4 passed；把"没 Key"改成 mock 模式，避免演示时因缺 Key 挂掉 |
| 2026-12-11 | 让 faster-whisper 在本机跑通（T2 语音链路） | 定位 `av>=17` 删除 `metadata_errors` 导致 TypeError；给出 `av==15.1.0` 与启动预检提示 | 用讲师 demo 里的真实会议录音（293 秒）实测：165 段 / 105 秒 / 2.8× 实时；发现同音错字（差率、掩饰、圆形、礼航），据此确定"转写→人工校对→整理"三步，不让 AI 直接吃错字 |
| 2026-12-11 | 写提交物 README（评委照它启动） | 三步启动、FAQ 6 条、已实现/未实现对照表 | 我按"没装过的人照做"重排顺序，把 mock 模式与 ASR 可选组件写进首页；每条坑都是今天真踩过的，不是猜的 |
| 2026-12-11 | D1：把 PRD 落成代码（15 张表 + 新建/整理/溯源接口 + 两个页面） | `models.py` 15 张表、`segmenter.py` 切句、`trace.py` 四态溯源、`provider/mock.py` 规则引擎、`meetings.py` 业务、`index.html`/`detail.html`、`seed_demo.py`、12 条测试 | 我抽查了两场样例会议的整理结果：先发现"同句后半截丢说话人"导致任务没有负责人，以及"12 月 9 号之前"因空格匹配不到截止时间，都改掉后重跑；`pytest tests -q` 12 passed；curl 验证 `/`、`/detail.html?id=1`、`/api/v1/meetings` 都是 200，health 显示 15 张表、llm_mode=mock |
| 2026-12-11 | D2：把『能看』做成『能改、能存、能导出』 | 行内编辑（结论/问题/任务/摘要）、`PATCH /items/{id}`、`PATCH /meetings/{id}/summary`、`POST /save`、`GET /export`（Markdown）、未保存角标与离开拦截 | 我要求『改完必须能证明是人工改的』：改过就标『已人工修改』并写 audit_log；第一次用 `updated_at > saved_at` 判断脏，保存时 onupdate 又刷新时间导致永远脏，改成显式 dirty 列才对；导出前有未保存修改会先提醒；新增 6 条测试，`pytest` 18 passed |
| 2026-12-11 | 把 DeepSeek 真实模型接进来（用户给的 Key 放在桌面 txt 里，项目里的同名文件是空的） | `scripts/set_llm_key.py`（读 Key → 写 `app/.env` → 当场探测，空文件直接报错）、`scripts/probe_llm.py` 修好 .env 路径、`evidence/probe_deepseek_20261211.txt`；重跑用户新建的两场会（#3、#4）并对比 mock 与 live | 我先核对 Key 文件是 0 字节，没把空文件当成功；探测 3 次全通（346/427/447ms、JSON 全可解析）后才重启服务，`health` 确认 `llm_mode=live`/`deepseek-chat`；对比发现『待确认』从 12/6 条降到 3/3 条（规则模式见疑问句就记一条），溯源 11 条仍全部 OK，说明换模型没牺牲可核对性 |
| 2026-12-11 | D3：把 10 条自建用例 + 2 条容错用例做成可复跑脚本，真模型跑一遍 | `scripts/run_acceptance.py`（自起临时服务+独立库，跑完删库）、`evidence/d3_acceptance_report.md`（12/12）；顺带修 4 个真问题：纯标点没拦住、无负责人被误判成议题、通知会议硬凑任务、失败原因页面不显示；新增非法 JSON 自动修复重试 1 次 | 我坚持每修一处就重跑整轮，最后 12/12；用 `CAMP_NO_DOTENV=1` 把单测钉回 mock（否则真 Key 会把 18 条测试变成真调用）；所有用例的『实际结果』都取接口返回值/数据库计数，不手填 |
| 2026-12-11 | v0.5.0：条目新增/删除（用户提的需求） | `POST /meetings/{id}/items`、`DELETE /items/{id}`、detail.html 三个分区「+ 添加」按钮与删除二次确认弹窗、`create_item`/`delete_item`/`_minutes_block`、`test_items_crud.py` 5 条测试、验收脚本加 C13 | 这是我按用户原话「结论、待确认和任务添加删除功能（弹出二次提示删除）」做的。先把「没整理过也能先记一条」做掉，否则用户手动记的东西会因详情页只在有分析结果时回条目而消失；人工条目强制 trace_status=MANUAL，不给假出处；删除走硬删+审计，前端弹窗先显示要删的是哪条再执行；pytest 23 passed（1.06s），验收 13/13，截图 evidence/v05_detail.png |
| 2026-12-11 | v0.6.0：置信度显示（用户要求放在文本框右下角） | `detail.html` 卡片右下角 `.conf` 徽标（绿/黄/红/灰四态 + 悬停说明）、`_conf()` 把模型值收口到 0–1、live provider 同步 clamp、`test_confidence.py` 3 条 | 我先查了模型实际返回值：live 给的是 0.95/0.90 这类小数，但规则模式与个别模型会给百分数或 null，所以在服务端统一 clamp，前端只负责显示；人工条目固定 1.0 并直接标"人工添加"，避免把"我手填的"说成"模型有把握"；悬停文案按置信度三档写，答辩时能解释"为什么 95% 仍要核对原文" |
| 2026-12-11 | v0.7.0：版面四项（摘要标题出框、改名、分区外框、条目编号） | `detail.html` 重构左栏为 4 个 `<section class="panel">`、`TYPE_LABEL` 改名、`itemHtml(it, seq)` 与 `seqOf()` 编号（编辑态保留）、`app.css` 新增 `.panel/.summary-box/.seq`；导出标题同步改名，`scripts/run_acceptance.py` C08 期望词更新；新增 `test_ui_labels.py` 4 条守结构 | 用户要的是"看得清、指得准"：标题出框和外框是同一件事（把"这块是什么"和"这块内容"分开）；改名不只是文案——"议题"比"问题"更贴合会议语境，"行动项"是项目管理通行说法，导出件同名才不会前后不一致；编号只加在显示态会让编辑时"第 2 条"跳走，所以编辑态也保留 |

# 会议纪要助手（AI 训练营 T1 + T2）

把一段会议逐字稿或录音，整理成**可核对的纪要**：摘要、已确定结论、待确认问题、任务清单。
每条结论都能回到原文，缺失的负责人/时间标"待确认"，不编造。

- **T1（必做）**：文字逐字稿 → 四类整理结果 → 人工核对修改 → 保存/导出
- **T2（进阶）**：多材料问答 + 语音输入（录音直接转文字再整理）

> 当前进度（v1.1.0）：**T1 全流程已达标；T2 语音输入已进界面（上传/补充录音 → 自动逐字稿）**，接 **DeepSeek 真实模型**（没 Key 自动退回规则模式，照样能演示）。
> **T1 验收：10 个自建用例 10/10 通过**（`scripts/run_t1_acceptance.py` 可复跑，记分板见 `evidence/t1_scoreboard.md`）。
> 完整排期与验收矩阵见 [docs/00](docs/00_作战总览与两周排期.md)、[docs/01](docs/01_需求与验收矩阵.md)。

---

## 0. 交付说明（先看这 6 条）

### ① 电脑需要什么环境

| 项目 | 要求 | 说明 |
|---|---|---|
| 系统 | Windows 10 / 11 | 本机实测 Windows 11 |
| Python | **3.12**（3.11 也行） | `winget install -e --id Python.Python.3.12` |
| 网络 | 首次装依赖、调用模型需要 | 语音识别模型首次下载约 464MB |
| 可选 | ffmpeg（只影响音频格式兼容） | `winget install Gyan.FFmpeg` |

不需要装数据库、不需要 Node、不需要 Docker——数据就在 `data/camp.db`（SQLite）。
跑自动化测试另需 `pip install -r app/requirements-dev.txt`（只多一个 pytest）。

### ② 怎么一键启动

**双击根目录的 `start.bat`** 即可。它会自动：找 Python → 建虚拟环境 → 装依赖 → 问你要不要填 API Key → 起服务 → 打开浏览器。
第一次约 1–3 分钟，之后再启动约 5 秒。停止就按 `Ctrl+C`。

手动方式（不想用 bat）：

```bat
cd D:\NAU-AI-Camp\app
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe run.py
```

### ③ 在哪里填自己的 API Key

填在 **`app\.env`** 这一个文件里（模板是 `app\.env.example`）：

```ini
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat
LLM_API_KEY=sk-你的Key
```

三种填法任选：
1. 第一次双击 `start.bat` 时按提示粘贴；
2. 双击 `scripts\set_key.bat`，按提示粘贴（会自动写好 base/model，不会把 Key 打印出来）；
3. 手动复制 `app\.env.example` 为 `app\.env` 再改。

**不填也能跑**：`/api/v1/health` 会显示 `llm_mode: mock`，用的是规则模式，演示流程完整。
换别家模型（通义、Kimi、GLM 等）：改 `LLM_BASE_URL` + `LLM_MODEL` 即可，只要兼容 OpenAI 协议。

### ④ 脱敏测试样例

- `samples/` 下 8 份逐字稿全是**虚构材料**，没有真实姓名/电话（说明见 [samples/README.md](samples/README.md)）；
- `samples/expected_output.md` 是 `meeting_01.txt` 用真实模型跑出的**样例输出**，可直接对照；
- 10 个验收用例与记分板：[docs/08_T1验收10用例.md](docs/08_T1验收10用例.md)、[evidence/t1_scoreboard.md](evidence/t1_scoreboard.md)。

### ⑤ 安全提醒（重要）

- **不要提交 `app\.env`**、任何 `*Key*.txt`、`data\*.db`、真实会议记录。它们都已在 `.gitignore` 里；本仓库历史里也没有任何 Key（可用 `git grep -I "sk-" $(git rev-list --all)` 自查）。
- 打包脚本 `scripts/package_release.py` 会自动排除 `.venv/`、`data/`、`logs/`、`.env`、`*Key*.txt`、`*.db` 和 `.git/`，并在生成后自检有没有漏进去的 `sk-` 字符串。
- 真实会议记录属于敏感数据：进仓库/发人之前，先把人名、电话、公司、金额替换成虚构值（`samples/` 就是这么处理的）。

### ⑥ 提交到 GitHub / Gitee

```bat
git remote add origin https://github.com/你的用户名/nau-meeting-minutes.git
git push -u origin main
git push --tags
```

Gitee 同理，把地址换成 `https://gitee.com/你的用户名/...`。不想用仓库就打包：

```bat
app\.venv\Scripts\python.exe scripts\package_release.py
:: 产出 dist\NAU-AI-Camp-v1.0.0.zip（含完整源码、文档、样例、截图，不含 Key 和数据）
```

---

## 一、快速开始（不想看长文就这一节）

前提：**Python 3.12**（命令行执行 `py -0p` 应能看到 `-V:3.12`；没有就 `winget install -e --id Python.Python.3.12`）。

**最省事：双击根目录 `start.bat`。** 下面是等价的手动命令。

```bat
cd D:\NAU-AI-Camp\app
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe run.py
```

然后浏览器打开 **http://127.0.0.1:8000** ，接口文档在 **http://127.0.0.1:8000/docs** 。

也可以双击 `app\start.bat`（内部就是上面最后一条命令，已处理中文控制台编码）。

### 验证是否真的起来了

```bat
curl http://127.0.0.1:8000/api/v1/time
curl http://127.0.0.1:8000/api/v1/health
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest tests -q
```

期望：`time` 返回 `{"code":0,...,"trace_id":"..."}`；`health` 里 `llm_mode` 为 `mock` 或 `live`；跑测试前先 `pip install -r requirements-dev.txt`，然后 `.venv\Scripts\python.exe -m pytest tests -q` 应为 **60 passed**。

### 可选：语音识别（T2，不需要任何厂商 Key）

```bat
.venv\Scripts\python.exe -m pip install -r requirements-asr.txt
set HF_ENDPOINT=https://hf-mirror.com
.venv\Scripts\python.exe run.py
```

首次调用会自动下载模型（约 464MB，实测 25 秒），之后可离线使用。
上传音频：

```bat
curl -F "file=@samples\meeting.mp3" "http://127.0.0.1:8000/api/v1/asr"
```

模型 `small` 在纯 CPU 上的实测速度：**293 秒音频 → 105 秒转写**（2.8× 实时）。

> 实测转写会有同音错字（"差旅费→差率""演示→掩饰""原型→圆形""李航→礼航"），
> 所以语音链路必须是 **转写 → 人工校对 → 再整理**，校对结果落 `meeting_transcript.corrected`，
> 不能让 AI 拿错字直接生成纪要。

### 可选：接真实大模型

把 Key 粘进 `会议纪要助手Key.txt`（一行，只放 Key），然后在根目录运行：

```bat
app\.venv\Scripts\python scripts\set_llm_key.py --preset deepseek
```

`--preset` 可选 deepseek / siliconflow / dashscope / ark / zhipu，也可以 `--base-url … --model …` 自己填。
脚本会写 `app\.env`、当场探测接口，失败会直接说卡在哪一步。

或者手工复制 `app\.env.example` 为 `app\.env`，填三行：

```ini
LLM_BASE_URL=https://your-provider/v1
LLM_API_KEY=sk-xxx
LLM_MODEL=your-model
```

**不填也能跑**：程序自动进入 mock 模式（`/api/v1/health` 会如实显示 `llm_mode: mock`），演示不会因为没 Key 挂掉。
填好后用 `scripts\probe_llm.py` 验证模型能不能稳定返回可解析 JSON。

---

## 二、目录

```text
D:\NAU-AI-Camp\
├── app\                 提交物主体
│   ├── app\main.py      入口：统一信封 + trace_id + 静态托管
│   ├── app\envelope.py  {code,message,data,trace_id}
│   ├── app\db\          models.py（15 张表）+ base.py（连接/建表）
│   ├── app\api\v1\      asr / meetings / projects
│   ├── app\services\    asr / segmenter（切句）/ trace（溯源）/ meetings（业务）/ provider（mock+live）
│   ├── web\index.html   会议列表页（原生 JS，无需 Node）
│   ├── web\detail.html  整理结果 + 原文回跳页
│   ├── scripts\          seed_demo.py（一键造演示数据）、probe_llm.py
│   ├── tests\            12 条自动化测试
│   ├── data\             SQLite 临时库（测试用，不提交）
│   ├── run.py / start.bat / requirements*.txt / .env.example
├── docs\                00–07 设计与验收文档
├── samples\             会议逐字稿样例（含一段真实录音的转写）
├── scripts\             环境体检、模型探测
├── evidence\            Step 0 证据、测试记录
└── reference\           官方 demo / 语音课件（只读参考，不提交）
```
```

---

## 三、已实现 / 未实现（如实标注）

| 能力 | 状态 | 说明 |
|---|---|---|
| 统一响应信封 + trace_id | ✅ | 每个响应都有 `X-Trace-Id`，异常也有中文 message |
| 异常兜底 | ✅ | 404/422/500 都返回信封，不把堆栈丢给前端 |
| 静态页面托管 | ✅ | 不依赖 Node 构建 |
| 语音转文字 | ✅ | 本地 faster-whisper，无 Key 可用 |
| 新建会议 + 逐字稿入库 | ✅ | 空输入 400、超长 400，切句带精确字符偏移 |
| 逐字稿四类结果整理 | ✅（mock 规则版 + DeepSeek live） | 摘要 / 已确定结论 / 待确认问题 / 任务；有 Key 走真模型，无 Key 走规则 |
| 原文溯源定位 | ✅ | 每条结果带 quote + 句子编号 + 字符区间；核对面板可点回原文高亮 |
| 结果置信与不编造 | ✅ | 负责人/时间缺失留空显示"待确认"，不猜 |
| 人工修改（结论/问题/任务/摘要） | ✅ | 行内编辑；改过标「已人工修改」，操作进 audit_log |
| 保存 + 未保存提醒 | ✅ | 顶部「未保存」角标；刷新/关闭页面前拦截；保存后才算交付内容 |
| 导出 Markdown | ✅ | `GET /api/v1/meetings/{id}/export`，带负责人/截止时间/原文出处；有未保存修改时先提醒 |
| 多材料问答 | ✅ v1.5.0 | 上传 txt/md/docx/pdf（单个 ≤25MB），答案带 [S]/[I]/[M] 编号，点编号回原文 |
| 任务跟踪 | ✅ v1.5.0 | 行动项保存即同步成任务，四态 + 变更记录 + 统计筛选；重复同步不重复建 |
| 项目层（多会议） | ✅ v1.6.0 | 一个项目串多场会议，按第 1/2/3 场排；任务与条目按项目汇总统计 |
| 跨会议差异建议 | ✅ v1.8.0（含确认写入） | 下一步：对比上一场生成"更新/新增/取消"建议，人工确认后才写库 |

### 现在就能试的三步

```bash
# 1. 造演示数据（建一个项目 + 导入两场会议 + 自动整理）
.venv\Scripts\python scripts\seed_demo.py

# 2. 启动
start.bat      # 或 .venv\Scripts\python -m uvicorn app.main:app --port 8000

# 3. 打开
http://127.0.0.1:8000/            # 会议列表
http://127.0.0.1:8000/detail.html?id=1   # 整理结果 + 原文回跳
```

接口一览：`POST/GET /api/v1/meetings`、`GET /api/v1/meetings/{id}`、`POST /api/v1/meetings/{id}/analyze`、
`PATCH /api/v1/items/{id}`（改条目）、`PATCH /api/v1/meetings/{id}/summary`（改摘要）、
`POST /api/v1/meetings/{id}/save`（保存）、`GET /api/v1/meetings/{id}/export`（导出 Markdown）、
`GET /api/v1/meetings/{id}/minutes`、`GET /api/v1/items/{id}/source`、`POST/GET /api/v1/projects`、`POST /api/v1/asr`。

---

## 四、常见问题

| 现象 | 原因与处理 |
|---|---|
| 端口被占用 | `run.py --port 8001`；或先关掉旧的 python 进程 |
| `open() got an unexpected keyword argument 'metadata_errors'` | `av` 升到 17+ 了，执行 `pip install av==15.1.0` |
| `Form data requires "python-multipart"` | `pip install python-multipart` |
| 模型下载卡住 | 必须设 `HF_ENDPOINT=https://hf-mirror.com`（huggingface.co 国内直连不通） |
| 控制台中文乱码 | 用 `start.bat` 启动，或先 `chcp 65001` |
| pip 安装很慢 | 加 `-i https://pypi.tuna.tsinghua.edu.cn/simple` |
| 点导出没让我选位置 | 普通下载走的是浏览器默认下载夹（一般在「下载/Downloads」）。新版 Chrome/Edge 打开本项目时会弹「另存为」能自己选；用其他浏览器或旧版，可在浏览器设置里勾「下载前询问每个文件的保存位置」 |
| 需要装 Node 吗？ | **提交物不需要**，启动只要 Python。本机装了 Node 26 只是为了跑 `reference\` 里的官方 Vue 前端做交互对照 |

---

## 五、文档索引

| 文件 | 内容 |
|---|---|
| [00 作战总览与排期](docs/00_作战总览与两周排期.md) | 规则、评分对齐、14 天计划 |
| [01 需求与验收矩阵](docs/01_需求与验收矩阵.md) | 逐条打勾的自查表 |
| [02 PRD](docs/02_PRD_T1T2.md) | 六步法需求文档，答辩可直接讲 |
| [03 技术方案](docs/03_技术方案与数据结构.md) | 分层、Prompt、错误处理 |
| [04 测试用例](docs/04_测试用例与记录.md) | 24 条用例 + 记录模板 |
| [05 演示与答辩](docs/05_演示与答辩.md) | 录屏脚本、问答准备 |
| [06 参考表结构](docs/06_参考表结构与枚举.md) | 13 张表 + 英文枚举（建表照它） |
| [07 环境基线](docs/07_环境与能力基线_Step0.md) | Step 0 全部实测结果与踩坑 |

## 六、三条红线

1. **不编造**：负责人/时间缺失一律"待确认"，每条结论可回到原文片段。
2. **不静默覆盖**：更新建议未确认前不写库，写入必留来源会议与原文。
3. **不剪辑**：演示录屏一镜到底，且必须包含一次异常处理。

## v1.9.0 项目发展过程：一条时间线讲清"这事怎么推进的"

T2 官方验收里「G13 发展过程」的落地：

- 项目页新增「发展过程」卡片：把 会议新建 / 整理完成 / 建议产生 / 采纳 / 任务新建 / 任务完成
  按时间串成一条线；
- 日期轴用**会议日期**（不是录入时间），所以三场会按 12/1 → 12/4 → 12/11 展开，
  讲得出"第一场定场地 → 第二场改场地 → 第三场核对完成"的推进；
- 同一场会重复整理只留最新一条（详情写"整理了 N 次，最新一版 16 条可定位"），不刷屏；
- 顶部「全部 / 会议 / 建议 / 任务」筛选，点任一条跳到对应会议或任务页；
- 新接口：`GET /projects/{id}/timeline?kinds=meeting,suggestion,task`；`pytest` 90 passed。

## v1.8.0 建议的确认与忽略：写库只发生在点「采纳」那一刻

S2 把建议摆出来，S3 才允许它动库：

- 建议卡片右侧「采纳 / 忽略」；
- **采纳**才真正改任务：
  - 完成 → 任务状态改「已完成」；
  - 取消 → 改「已取消」；
  - 更新 → 改负责人 / 截止时间；
  - 新增 → 建一条任务（自动编号 T-xxx，负责人、截止时间、原文出处一并带上）；
  - 每次都写一条 `task_event`，备注「采纳跨会议建议 #id：xxx」，任务页「记录」里能看见。
- **忽略**只把建议标 REJECTED，任务一个字不动。
- 同一条建议重复采纳返回 400；采纳一条后，同一任务的其它待确认建议自动关掉，避免重复点。
- 新接口：`POST /suggestions/{id}/accept`、`POST /suggestions/{id}/reject`。
- 实测：第 3 场 4 条建议，采纳「海报完成」+「新增报名名单」→ 剩余 2 条；T-001 变已完成、
  新增 T-024，变更记录显示「采纳跨会议建议 #28」；`pytest` 86 passed。

## v1.7.0 跨会议差异建议：先建议，后写库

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

## v1.6.0 项目层：一个项目串多场会议

T2 第 2 条核心（G5/G6）落地：

- 新增项目页 `/projects.html`：左边项目列表，右边项目详情——会议时间线（第 1/2/3 场）、
  结论/待确认/行动项统计、任务状态统计、项目改名、把已有会议移进项目。
- **每场会议必须属于一个项目**：创建时没指定就落到"默认项目"，老数据一次性补齐归属。
- 详情页标题下多了「本项目第 N 场（共 M 场）· 上一场：xxx」，点项目名回项目页。
- 会议换项目时，它同步出来的任务一起跟过去；移出会议后序号自动重排，不留空号。
- 新接口：`GET/POST /projects`、`GET/PATCH /projects/{id}`、`POST /projects/{id}/meetings`、
  `DELETE /projects/{id}/meetings/{mid}`；`pytest` 78 passed。
- 截图：`evidence/v160_projects.png`、`v160_detail_line.png`。

## v1.4.2 摘要模块：右缘对齐 + 高度减半 + 框内滚动

- 摘要卡片右边距与下方三个清单区对齐（都在同一条竖直线，实测 856px）；
- 摘要框高度减半（220 → 110px），内容长了在框内滚动，不再把整页撑高；
- 截图：`evidence/v142_layout.png`、`v142_scrolled.png`。

## v1.4.0 详情页双栏滚动：定位原文不再整页跳

内容一多，页面整页滚动、点条目找原文时还会把整页带跑。改成：

- 摘要和「会议音频」固定在左栏顶部；**已确定结论 / 待确认议题 / 行动项清单共用一个滚动区**；
- 左右两栏等高、底部对齐；整页锁定高度不再滚动；
- 点条目定位原文时，只滚右侧原文面板内部（换成容器 scroll，不再用 `scrollIntoView`）；
- 窄屏（≤900px）自动退回原来的整页滚动。
- 实测：`window.scrollY` 恒 0，左右底部同为 887px，点第 13 条时 `#srcText.scrollTop=358`。
- 截图：`evidence/v140_layout.png`、`v140_scrolled.png`。

## v1.3.0 语音逐字稿：发言人编号 + 人工映射 + 会议音频播放

语音这条线补齐"谁说的"和"回听"：

- **发言人编号**：转写先按能量静音切成"一句话"，再用 MFCC + 音高做聚类，
  给每句打 `1：/2：/3：`（行首编号，不是人名）。用户可以在「发言人数量」里
  选 2..6 人（默认自动判断），37 秒 4 人示例自动判断也是 4 人。
- **人工映射**：新建弹窗、校对弹窗都有「发言人映射」面板——把 1/2/3 填成人名，
  一键替换整篇；没有人工确认前，编号绝不会被当成参会人或在报告里写成人名
  （分析提示词 v4 明确：行首编号不是人名）。
- **会议音频播放**：详情页摘要上方新增「会议音频」卡片，播放/暂停、进度条可点、
  显示时长；音频只存本地 `data/audio/`，不上传云。
- `pytest` 68 passed；截图 `evidence/v130_audio.png`、`evidence/v130_spkmap.png`。

## v1.5.0 T2 两块：任务跟踪 + 多材料问答

一次把 T2 的两个进阶项做完，答辩时可以连着讲“从一次会议到一串会议”：

**任务跟踪（会议之间接起来）**
- 保存纪要时自动把「行动项清单」同步成任务；同一项目内按 负责人+标题 去重，反复保存不会重复建；
- `/tasks.html`：看总数/待办/进行中/已完成/已取消、按状态和关键词筛、点「开始/完成」改状态；
- 每次改动写 `TaskEvent`（新建 / 状态变更 / 信息更新），「记录」里能看到“待办 → 进行中”这种人话；
- 任务保留来源会议链接，点回去看当时怎么定的。

**多材料问答（回答必须有出处）**
- 会议可上传补充材料（txt/md/csv/json/docx/pdf，抽纯文本存库，同内容去重）；
- 提问在「逐字稿分句 + 纪要条目 + 材料段落」里检索（BM25，中文按字+二元组切，不引向量库）；
- 回答必须带 `[S####]` / `[I##]` / `[M##]` 编号，**点编号自动跳回原文并选中对应句子**；
- 检索不到就回“材料里没有找到相关信息”，不让模型硬答——这是答辩最容易被问的点。

**顺手改的**：详情页摘要框固定“刚好四行”高度（136px），超出在框内滚动，不再挤压下方清单。

- 测试：`pytest` 71 passed（新增 3 条 T2 用例）；
- 截图：`evidence/v150_tasks.png`、`v150_task_events.png`、`v150_qa.png`、`v150_qa_locate.png`。

## v1.2.0 语音接入核查 + 逐字稿人工校对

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

## v1.1.2 新建会议提示语贴合当前行为

- 会议名称 →「可留空，粘贴逐字稿后自动命名」
- 会议时间 →「中文写法也行，粘贴后自动识别」
- 只改文案，功能不变

## v1.1.1 收尾：补版本记录、精简新建表单

- 补上 README 里缺的两个版本记录（v0.9.0 T1 十例、v1.0.0 交付包），版本线现在连续
- 新建会议表单去掉输入框里的示例文字（「例：…」），只留标签说明，界面更干净

## v1.1.0 语音输入进界面（T2 第一块）

以前只能粘贴文字。现在两处可以录/传音频，转成文字后走原来的「自动填 → 人工确认 → 整理」流程：

- **新建会议**：点「🎙 上传录音，自动转成文字」，选 mp3/wav/m4a（≤25MB）→ 几秒后逐字稿框自动填好，
  会议名称/时间/参会人照旧自动识别。转错了直接改文字，再点「创建并整理」。
- **已有会议**：「补充录音」→ 上传后自动存一版新逐字稿（第 2 版、第 3 版…），提示你点「重新整理」。
  旧逐字稿不丢：存在 `meeting_transcript.original_content`，音频文件留档在 `data/audio/<会议id>/`。
- 语音模型是本地的 faster-whisper，不需要任何厂商 Key，断网也能跑；默认 `small`（快，人名偶尔听错），
  现场想更准可以设环境变量 `WHISPER_MODEL=medium` 再启动（CPU 慢 2–3 倍）。
- 依赖是可选的：`app/requirements-asr.txt`。`start.bat` 会自动装；装不上只影响语音，文字功能照常用。

实测：13.5 秒中文录音，CPU 转写 **2.9 秒**（small, int8）。截图 `evidence/v110_index_voice.png`、`v110_detail_voice.png`。

## v1.0.0 可运行交付包（一键启动 + Key 配置 + 打包自检）

- `start.bat`：找 Python 3.12 → 建 venv → 装依赖（失败切清华源）→ 建 `.env` → 问 Key（可跳过）→ 起服务 → 开浏览器
- `scripts/set_key.bat` / `scripts/setup_env.py`：事后换 Key，`--show` 只显示脱敏形式
- `scripts/package_release.py`：打 zip 并自检，发现 `.env` / `*Key*` / `sk-` 长串直接拒绝出包
- 全新解压副本实测：venv 重建 + 依赖安装 + `pytest 60 passed` + 服务可用
- 样例全部虚构，`samples/README.md` 写明来源与复核命令

## v0.9.0 T1 验收 10 例（自建用例 + 可复跑脚本）

官方没公布测试用例，所以按"开发期没用过的材料"自己出题：4 份新逐字稿
（周会 / 社团招新复盘 / 无待办会 / 客服复盘）拆成 10 个用例，8 项必做 + 2 项附加，
判分项提前写死在脚本里，避免"事后挑好看的结果"。

- 断言脚本 `scripts/run_t1_acceptance.py`，记分板 `evidence/t1_scoreboard.md`，说明 `docs/08_T1验收10用例.md`
- 结果 **10/10**（DeepSeek 真实模型、提示词 v3）
- 顺手修了两个真 bug：行动项日期拿"今天"当基准导致偏一年；同一件事被拆成多条（加 0.88 阈值轻量去重）

## v0.8.6 修两个点不动的按钮

- **历史记录「关闭」点不动**：弹窗的 HTML 写在 `<script>` 后面，脚本执行时按钮还不存在，
  `$("#histClose")` 拿到 null 直接抛异常，关闭逻辑根本没绑上。改成在 `document` 上做事件委托，
  顺手把"点遮罩关闭"也补上。
- **点「保存」一直显示"保存中…"**：成功路径只弹提示，忘了把按钮文字改回来。
  现在无论成功失败，`finally` 里统一恢复成「保存」。

## v0.8.5 历史记录 + 几个界面细节

- **历史记录**：手动改一条、删一条，都会先把"改前/删前"的完整内容存一份（存在 `audit_log` 表）。
  右上角「历史记录」能看到时间、动作、原内容和负责人，每条记录可以单独删掉。
- **模型标签挪到标题行**：列表页「真实模型 / 规则模式」原来挤在时间后面，现在跟在会议名称后面，
  和名称空一格。
- **「导出」→「会议导出」**：说清楚导出的是这场会议。
- **原文定位只描框**：点条目跳转时不再用琥珀色底色（会盖掉该片段原本的绿/黄/蓝），只加一圈蓝框。

## v0.8.4 原文可点着看 + 摘要写细一点

- **摘要更细**：提示词升到 v3，要求 120–260 字、按"讨论了什么 → 定了什么（带时间/数字）
  → 谁负责什么 → 还有什么没定"写成一段，不再是一句空泛的概括。
- **会议原文改成"点着看"**：右栏不再上下两块（对应原文 + 完整逐字稿），只留一块原文，
  按条目类型着色——结论绿、议题黄、行动项蓝。
  点左边任意一条，右侧自动滚到对应句子并闪一下（`v084_locate.png`）。
- **未定位的条目也能跳**：模型给的引句在原文里找不到时，`trace.best_guess()` 按字面重合度
  挑最像的一句，给出高亮区间，前端用琥珀色虚线框标"最可能的位置"，不会伪装成原文命中
  （`v084_guess.png`）。

## v0.8.3 会议原文合并成一个框 + 截止时间换算成年月日

1. **右侧「原文出处」和「完整逐字稿」合并成「会议原文」**：上半部分是选中条目的原文句子（含前后文），下半部分直接就是完整逐字稿；整个框跟左边一列同高，底边和「行动项清单」对齐，逐字稿多了就在框内滚动。
2. **行动项「截止时间」显示年月日**：不再只显示原文里的"周三晚上""12 月 5 号之前"，而是按**会议时间 + 原文说法**换算，例如「周三晚上八点前」在 12 月 1 日的会上显示 `2026-12-02 20:00`。原文说法保留在鼠标悬停提示里；算不出来的（"尽快""八点前"没有日期）仍旧显示原文，不硬编日期。

**验证**：pytest **52 passed**（新增 `tests/test_dates.py` 5 条）；`scripts/check_v083_ui.py` 断言右侧与左列同高（side/left 都是 1451.92→底部 1642.5）并截图 `evidence/v083_detail_full.png`。

## v0.8.2 会议名称自动填、全选开关、行动项带「已确定/待确认/未提及」

1. **会议名称也会自动填**：以前只填时间/参会人，名称要手打。现在按顺序兜底——第一行像标题就用第一行；`第一场会议：XXX` 这种把前缀剥掉；`主题：XXX` 取主题；都不行就用日期 + 会议（`2026-12-11 会议`）。实在猜不出才留空，仍然不编。
2. **「全选」变成开关**：已全选时再点一次 = 取消全选；半选状态点一次 = 全选。
3. **叫法统一**：详情页「会议信息」弹窗里的「参会人」改成「会议参会人」，与新建时一致。
4. **行动项不再用彩色小标签**：负责人和截止时间改成纯文本两行，放在任务标题下方、置信度上方，每个字段后面跟一个状态框：
   - **已确定**（绿）：原文说死了；
   - **待确认**（黄）：相对或模糊说法（"周四晚上""下周三之前"），模型标 `RELATIVE`/`TBD`；
   - **未提及**（灰）：原文没写，值显示 `—`。

   模型侧同步加了 `owner_status` / `due_date_status` 两个字段（`CONFIRMED|RELATIVE|TBD|null`），并把「未保存」角标去掉了——保存只靠右上角动作和导出前提醒。

**验证**：pytest **47 passed**；截图 `evidence/v082_prefill.png`、`v082_selectall.png`、`v082_info.png`、`v082_tasks.png`。

## v0.8.1 删除改彻底删 + 新建即保存 + 删除交互修整

这一版没有新接口，改的都是"用起来别扭"的地方：

1. **顶部按钮换位**：「＋ 新建会议」在左，「删除会议」在右（跟列表右边缘对齐）；
2. **新建弹窗取消后不再"接着跑"**：点「取消」就是取消；正在创建时取消按钮禁用，弹窗每次打开都会把按钮状态重置，不会出现"按钮卡在创建中"；
3. **「删除会议」改成彻底删除**：不再是"标记删除"，逐字稿、分句、分析、纪要、条目、音频文件、项目关联一起清掉，任务的来源会议置空；删之前先写一条审计（会议名 + 删了多少条），删完再查就是 404；
4. **勾选模式修整**：「全选」改成蓝色主按钮，删掉与「退出删除」重复的「取消」；点小方块现在会真的打勾（之前整行 click 里 `preventDefault` 把浏览器的默认勾选抢掉了）；
5. **新建即保存**：创建 + 整理成功后自动调用一次保存，进详情页就是已保存状态；点「保存」只弹一次「已保存」，版本号旁边不再显示"已保存 09:29 / 尚未保存"。

**验证**：pytest **44 passed**；`scripts/run_acceptance.py` **16/16**（新增 C16 彻底删除后八张子表清零）；截图 `evidence/v081_index.png`、`v081_select.png`、`v081_saved.png`。

## v0.8.0 会议管理：删除 / 自动填充 / 逐字稿分行 / 改会议信息

**新增接口**（`docs/02_PRD_T1T2.md` P10/P11）：

- `POST /api/v1/meetings/prefill`：把逐字稿丢进来，返回猜出的 `title / meeting_date / participants`，只给表单用，不建会议；
- `PATCH /api/v1/meetings/{id}`：改名称 / 时间 / 参会人（三个字段可以只传一个），留 `UPDATE_MEETING` 审计；
- `DELETE /api/v1/meetings/{id}`：软删除，列表和详情都不再出现，留 `DELETE_MEETING` 审计。

**界面**：

1. 列表页「新建会议」旁边加了红色「删除会议」（v0.8.1 起放在右侧）：点一下进入勾选模式，每行出现复选框，可用「全选」，点「删除选中」二次确认后删除；
2. 新建会议弹窗多了「会议参会人」；粘贴逐字稿后自动填名称、时间、参会人（已手填的字段不会被覆盖，猜不出就留空）；
3. 详情页「完整逐字稿」按粘贴时的换行分行显示；
4. 详情页右上角「会议信息」弹窗可改名称 / 时间 / 参会人，保存后标题和副标题立刻更新。

**验证**：pytest **43 passed**；`scripts/run_acceptance.py` **15/15**（新增 C14 改信息、C15 删除会议）；截图 `evidence/v08_index.png`、`v08_select.png`、`v08_newmodal.png`、`v08_transcript.png`、`v08_info.png`。

## v0.7.3 摘要双击编辑 + 出处状态

1. **摘要双击可改**：在摘要框上双击进入编辑（Esc 或「取消」退出，Ctrl+Enter 直接保存），标题行仍然不放按钮；
2. **原文出处右上角三种状态**：
   - `第 7 句`：定位成功，对应逐字稿第 7 句；
   - `无原文`：这条是人工添加的，没有原文分句；
   - `未定位`：模型没给这句的引用，定位不到具体分句（需自行核对逐字稿）。
   三种都有悬停说明，点不同条目时不会残留上一条的编号。

## v0.7.2 摘要只读 + 两处措辞

1. **「会议摘要」去掉「编辑」**：摘要由 AI 整理生成，改内容请点「重新整理」（会留版本）；后端 `PATCH /summary` 接口保留，脚本和测试仍可用；
2. **编辑表单类型短名**：「已确定 / 待确认 / 行动项」（分区标题仍是完整叫法）；
3. **原文出处右上角**：原来显示 `S0007` 这种内部编号，现在显示「第 7 句」，鼠标悬停能看到原始编号。

截图：`evidence/v072_summary.png`。
## v0.7.1 卡片精简（五项）

1. **编号进圆点**：原来标题前的小方块编号去掉，状态点放大成 20px 圆点，序号写在点里（绿=原文可定位、橙=部分匹配、红=需核对、灰=人工添加）；
2. **去掉卡内原文引用**：点卡片右侧「原文出处」就能看对应原句，卡里不再重复一遍；
3. **去掉类型标签**：区块标题已经说明是哪一类，卡内不再重复；
4. **「编辑」绿色外框**：绿色细边 + 绿色字，和红色「删除」区分开；
5. **编辑表单用正式叫法**：类型下拉里「结论」显示为「已确定结论」。

截图：`evidence/v071_detail.png`。
## v0.7.0 版面调整（四项）

1. **会议摘要**：标题移到文本框外（分区头左侧），文本框本身不变；
2. **改名**：「待确认问题」→「待确认议题」，「任务清单」→「行动项清单」（页面、弹窗、导出、列表计数全统一）；
3. **外框**：摘要和三类事项各自一张白卡片，边框分开，好扫读；
4. **编号**：每类事项里按 1、2、3… 编号，编辑时编号保留。

截图：`evidence/v07_detail.png`。
## v0.6.0 置信度（每条右下角）

每张结论/待确认/任务卡片右下角都有一个小标：

- `置信度 95%` 绿色：模型把握较高（仍建议点"查看原文"核对）；
- `置信度 70%` 黄色：把握一般，重点看；
- `置信度 40%` 红色：把握低，必须核对原文再采信；
- `人工添加` 灰色：你自己加的，没有模型置信度。

鼠标悬停有说明。置信度由模型返回，后端统一收口到 0–1（模型偶尔给 85、-1 这种值）。
截图：`evidence/v06_detail.png`。

## v0.5.0 条目增删（整理漏了可以补，多了可以删）

整理结果不是终稿：AI 可能漏了一条、也可能多出一条。

- **添加**：三个分区标题右侧都有 `+ 添加`。弹窗填内容，任务还能填负责人/截止；人工条目显示灰色"人工添加"，**没有原文出处**（点它不会被说成有来源）。
- **删除**：每条右侧 `删除` → 弹窗二次确认（显示要删的是哪条）→ 点"确认删除"才真删。删完标记"未保存"，记得点右上角保存。
- 所有增删都写 `audit_log`（CREATE / DELETE），答辩时可以现场查。

接口：`POST /api/v1/meetings/{id}/items`、`DELETE /api/v1/items/{item_id}`。

## D3 验收（12 条用例一键复跑）

评委最想看的是"你自己怎么验证"。本项目带了一个可复跑的验收脚本：它自己起临时服务、用独立数据库，跑完删掉，不动你的演示数据。

```bat
app\.venv\Scripts\python.exe scripts\run_acceptance.py
```

输出：控制台逐条打印"通过/不通过 + 实际数字"，报告写到 `evidence/d3_acceptance_report.md`。
2026-12-11 实测（DeepSeek 真模型）：**12/12 通过**，覆盖四类输出、负责人/截止缺失、建议≠结论、原文溯源、编辑保存、导出、空输入、无待办、Key 失效、非法 JSON 自动修复。

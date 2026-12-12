# 会议纪要助手（AI 训练营 T1 + T2）

把一段会议逐字稿或录音，整理成**可核对的纪要**：摘要、已确定结论、待确认问题、任务清单。
每条结论都能回到原文，缺失的负责人/时间标"待确认"，不编造。

- **T1（必做）**：文字逐字稿 → 四类整理结果 → 人工核对修改 → 保存/导出
- **T2（进阶）**：多材料问答 + 语音输入（录音直接转文字再整理）

> 当前版本 **v2.0.0**：T1 全流程 + T2 四块（语音、项目层、跨会议差异建议、发展过程）已完成，
> 接 **DeepSeek 真实模型**（没 Key 自动退回规则模式，照样能演示）。
> **T1 验收：10 个自建用例 10/10；T2 真实录音（4:53）全链路跑通；`pytest` 91 passed。**
> 逐条证据见 [docs/05 测试记录](docs/05_测试记录_S5.md)，版本历次改动见 [docs/CHANGELOG](docs/CHANGELOG.md)。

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
│   ├── tests\            91 条自动化测试
│   ├── data\             SQLite 临时库（测试用，不提交）
│   ├── run.py / start.bat / requirements*.txt / .env.example
├── docs\                00–12 设计、验收、演示与交付文档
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
| 项目发展过程时间线 | ✅ v1.9.0 | 会议/建议/采纳/任务变更按会议日期串成一条线，可筛选 |
| 语音逐字稿 + 发言人映射 + 音频播放 | ✅ v1.3.0 | 1/2/3 编号 → 人工映射人名；详情页可播放录音 |
| 逐字稿人工校对 | ✅ v1.2.0 | 左右对照，原 ASR 文本留底，审计可查 |
| 跨会议差异建议（建议-确认-写入） | ✅ v1.7.0 / v1.8.0 | 完成/取消/更新/新增四类建议，点「采纳」才写库，忽略不动 |
| 真实录音实测 | ✅ v1.10.x | 4 分 53 秒 → 56 秒出稿、2 人 35 行；校对 16 处后整理 6/2/6 |

### 现在就能试的三步

```bash
# 1. 造演示数据（建一个项目 + 导入三场会议 + 自动整理；首次运行前先 start.bat 建好 venv）
app\.venv\Scripts\python scripts\seed_demo.py

# 2. 启动
start.bat      # 或 app\.venv\Scripts\python app\run.py --port 8000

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
| [08 T1 验收 10 用例](docs/08_T1验收10用例.md) | 自建用例与记分板 |
| [09 T2 收口计划](docs/09_T2收口与提交计划.md) | S1–S6 的实施顺序 |
| [12 3 分钟提词卡](docs/12_提词卡_3分钟.md) | 答辩现场：点到哪、说到哪 |
| [05 测试记录](docs/05_测试记录_S5.md) | C40–C50 真实录音与回归记录 |
| [10 AI 使用说明](docs/10_AI使用说明_提交版.md) | 提交物③，一页纸 |
| [11 交付清单](docs/11_交付清单.md) | 四件套、证据索引、复现、限制、自评 |
| [CHANGELOG](docs/CHANGELOG.md) | 每个版本改了什么 |

## 六、三条红线

1. **不编造**：负责人/时间缺失一律"待确认"，每条结论可回到原文片段。
2. **不静默覆盖**：更新建议未确认前不写库，写入必留来源会议与原文。
3. **不剪辑**：演示录屏一镜到底，且必须包含一次异常处理。

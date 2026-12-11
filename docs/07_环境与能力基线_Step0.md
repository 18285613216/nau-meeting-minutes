# Step 0：环境与能力基线（工作单 + 实测记录）

> 一句话：Step 0 不写业务代码，只做一件事——**把"能不能跑"从猜测变成证据**，并锁定 3 个决定。
> 产出 4 份证据 + 1 张能力表，时间盒：半天（4 小时）。做完这一步，后面 13 天才有地基。

---

## 一、本机实测基线（2026-12-11 13:30 实测）

| 项 | 实测结果 | 判断 |
|---|---|---|
| 系统 | Windows 11 `10.0.26300` | 正常 |
| 系统 Python | **仅 3.15.2**（`pythoncore-3.15`，`py -0p` 只列这一个） | 太新，**不作为项目运行时** |
| 官方 demo venv | Python **3.12.14** + fastapi 0.165 / uvicorn 0.54 / sqlalchemy 2.1.9 / pydantic 2.14 / openai 3.60 / pytest 9.2 / python-docx 1.2 | 这是"已知可用组合"，照它配 |
| Node / npm / pnpm | 起初**全未安装**；2026-12-11 14:18 按用户要求装了 **Node v26.15.0 / npm 11.21.3** | 仅用于跑官方前端做对照（见 S0.4）；**提交物不需要 Node** |
| aiohttp | 未安装 | 语音课件 demo 要单独 venv |
| 端口 8000 / 8010 / 5173 / 8765 | 全部空闲 | 可直接用 |
| winget | `v1.30.320` 可用；D 盘剩 208G | 装 Python/Node 都走 winget |
| 官方 demo 后端 | 已在 8010 实测：`GET /api/v1/time` → `{"code":0,"data":{...},"trace_id":null}`；`/docs` → 200；openapi 3.1.0 | 骨架真实可跑，包体格式就这么定 |
| 官方参考库 | `backend/peixun.db` 有 13 张表 + 真实数据 | 已导出为 **docs/06**，表结构照它建 |

> 复现命令：`python scripts/check_env.py`（用项目 venv 跑；输出贴到本文件末尾"实测记录"）。

---

## 二、S0.1 目录归位（10 分钟）

现在资料在 `D:\DeepSeek Harness\AI训练营_T1T2`，而 `D:\DeepSeek Harness` 是 DSH 的安装目录——**代码不能长期住在程序目录里**，重装/清理会连锅端；而且 reference 和 app 混放，容易把讲师代码带进提交物。

目标结构：

```text
D:\NAU-AI-Camp\
├── app\          # 要提交的代码（只有这一层进提交物）
├── docs\         # 00–07 全部文档
├── samples\      # 会议原文样例
├── scripts\      # check_env.py / probe_llm.py / start.bat
├── reference\    # 官方 demo + voice_class（只读参考，不进提交物）
└── evidence\     # Step 0 证据、测试记录、录屏
```

PowerShell 一把梭：

```powershell
New-Item -ItemType Directory -Force D:\NAU-AI-Camp | Out-Null
Move-Item "D:\DeepSeek Harness\AI训练营_T1T2\*" D:\NAU-AI-Camp\
Copy-Item -Recurse "D:\DeepSeek Harness\nau-camp-project-demo" D:\NAU-AI-Camp\reference\
Copy-Item -Recurse "C:\Users\CJY\Downloads\417d76b0fdae4ae2fc10bea48275c38f_826523625314373\realtime_voice_class_nau" D:\NAU-AI-Camp\reference\
New-Item -ItemType Directory -Force D:\NAU-AI-Camp\evidence | Out-Null
```

搬完先在 `D:\NAU-AI-Camp` 里 `git init`，第一次提交只放 docs/samples/scripts，**不提交 reference、不提交 .env**。

---

## 三、S0.2 装 Python 3.12 + 建项目 venv（20 分钟）

为什么不直接用 3.15：3.15 太新，SQLAlchemy / pydantic 这类带 C 扩展的包轮子未必齐，装到一半报编译错误，排查半天不值。**评委机器上也按 3.12 写 README**，这是最稳的共同版本。

```powershell
winget install -e --id Python.Python.3.12
py -3.12 -V                      # 期望 Python 3.12.x

cd D:\NAU-AI-Camp\app
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -U pip
.venv\Scripts\python.exe -m pip install fastapi "uvicorn[standard]" sqlalchemy pydantic pydantic-settings python-multipart python-docx openpyxl openai httpx pytest
```

验收（三行都要出 `ok`）：

```powershell
.venv\Scripts\python.exe -c "import fastapi, sqlalchemy, openai, docx, openpyxl, pytest; print('ok')"
.venv\Scripts\python.exe -V
.venv\Scripts\python.exe scripts\check_env.py
```

---

## 四、S0.3 后端骨架跑通（20 分钟）

先用官方 demo 证明"环境没问题"，再写自己的：

```powershell
cd D:\NAU-AI-Camp\reference\nau-camp-project-demo\backend
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8010
```

浏览器开 `http://127.0.0.1:8010/docs`，点 `GET /api/v1/time` → Execute，期望：

```json
{"code":0,"message":"ok","data":{"iso":"2026-12-11T13:30:47+08:00", ...},"trace_id":null}
```

然后自己写 `app/main.py`（10 行）：一个 `/api/v1/time`，响应固定四件套 `{code,message,data,trace_id}`。
**包体格式从第一天就统一**，后面所有接口都套它——前端拆包、异常提示、录屏演示全靠它。

验收：`curl http://127.0.0.1:8000/api/v1/time` 里 `code` 为 0；`/docs` 返回 200。

---

## 五、S0.4 前端：提交物不依赖 Node（10 分钟）

事实：一开始 Node 完全没装；官方 demo 的 `frontend/node_modules` 是从讲师机器拷来的**残缺副本**（缺 `rolldown`），直接 `vite` 起不来。

**决定（不变）：走 docs/03 已选的原生 HTML + CSS + JS，由 FastAPI 直接托管静态文件。**
理由（写进 README，答辩会被问）：
1. 评分有"照 README 能否独立启动 10 分"——启动步骤只有 `uvicorn` 一条，没有 npm、没有 build，失败概率最低；
2. 评委机器上不用先装 Node；断网也能跑；
3. 我们只有 4 个页面（列表 / 详情 / 校对 / 项目台账），原生 JS 完全够；省下的时间全砸在"事实准确 + 溯源"上。

### 但 Node 还是装了（2026-12-11 14:18，用户要求）

```powershell
winget install -e --id OpenJS.NodeJS.LTS      # 实测装到 v26.15.0 / npm 11.21.3
```

> 注意：`--scope user` 对 NodeJS 包不生效，会报 `No applicable installer found`；去掉 scope 参数走管理员安装即可。

**装它的唯一用途：跑官方 demo 前端做对照**（Vue 3 + Vite 8 + Element Plus），不是提交物依赖。

实测：`cd reference\...\frontend && npm install --registry=https://registry.npmmirror.com`
（补 91 个包，6 秒）→ `node node_modules/vite/bin/vite.js --port 5173` → **HTTP 200，页面标题「AI协同开发实战训练营」**。

**结论：Node 是"看官方前端长什么样"的望远镜，不是"我们必须用 Vue"的理由。** 提交物里 `app\web\` 仍是原生页面，README 的启动步骤仍然只有 Python。

---

## 六、S0.5 语音链路探通（1–2 小时，T2 生死线）

为什么必须在 Step 0 做：T2 一半的分数（音频→转写→校对）全押在 ASR 上。这条不通，选题就得退回纯 T1——**不能拖到第 10 天才发现**。

三条路，按顺序试，通了就停：

| 方案 | 做法 | 代价 | 适用 |
|---|---|---|---|
| A. 厂商 OpenAI 兼容 | `POST {base}/audio/transcriptions`，`openai` SDK 一行 | 最少代码 | Key 支持音频时首选 |
| B. 豆包 ASR 2.0 WS | 照 `reference\realtime_voice_class_nau\voice_class\server.py`（`pack_asr`/`unpack_asr` + `wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_async`） | 要 `VOICE_API_KEY` + `ASR_RESOURCE_ID` | 有豆包语音额度时 |
| C. 本地 faster-whisper | `pip install faster-whisper`，`small` + `int8` | 首次下模型 ~500MB | 前两条都不通时的兜底，离线可演示 |

**B 的具体步骤（照 voice_class/README）：**

```powershell
cd D:\NAU-AI-Camp\reference\realtime_voice_class_nau\voice_class
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt    # 只有 aiohttp
copy .env.example .env
# 编辑 .env：TENCENT_TOKEN_HUB_API_KEY / VOICE_API_KEY / TTS_SPEAKER 必填
#   ASR_RESOURCE_ID 用默认 volc.seedasr.sauc.duration；TTS_SPEAKER 从豆包控制台音色库复制
.venv\Scripts\python.exe server.py
# 浏览器 http://127.0.0.1:8765
```

按顺序测三页：**03 文本** → **12 语音输入** → **16 级联对话**。

判定：

| 现象 | 结论 |
|---|---|
| 03 能出回复 | 文本模型 Key 可用 → **T1 解锁** |
| 12 出现中间转写 | ASR 可用 → **T2 解锁** |
| 16 能出声 | TTS 可用 → 演示加分 |
| 12 报 401/403 | Key 不对，或 `ASR_RESOURCE_ID` 没开通 |
| 页面提示"未配置此模式" | `.env` 没被读到（文件名/编码/位置） |

**素材**：手机录一段 40 秒三人对话（有"谁做什么、什么时候"），或用 Windows"录音机"。T2 验收要的就是这段真实音频。

---

## 七、S0.6 模型 Key 能力探测（30 分钟）

要确认 4 件事，直接决定 prompt 怎么写：

1. `base_url` 和 `model` 到底是哪两个值；
2. 支不支持 `response_format={"type":"json_object"}`（不支持就只能靠 prompt + 解析兜底）；
3. 单次请求耗时、限流（决定要不要分块）；
4. 上下文上限（决定 3000 字逐字稿要不要切段）。

```powershell
$env:LLM_BASE_URL="https://.../v1"
$env:LLM_API_KEY="sk-..."
$env:LLM_MODEL="..."
cd D:\NAU-AI-Camp\app
.venv\Scripts\python.exe ..\scripts\probe_llm.py
```

结论写进 `.env.example` 注释和本文件；探测脚本输出存 `evidence\probe.json`。

---

## 八、S0.7 证据落盘（20 分钟）

`evidence\` 至少这 5 个文件——它们同时是"文档与演示表达 20 分"的原始素材：

| 文件 | 怎么来 |
|---|---|
| `env.txt` | `check_env.py` 输出重定向 |
| `api_time.json` | `curl http://127.0.0.1:8000/api/v1/time` |
| `docs_200.txt` | `curl -o /dev/null -w "%{http_code}" .../docs` |
| `asr_probe.md` | 走通的是 A/B/C 哪条 + 首字延迟 + 截图文件名 |
| `probe.json` | `probe_llm.py` 输出 |

然后往 `AI协作日志.md` 写今天 2 行（格式：日期 | 让 AI 做什么 | AI 产出 | 我改了什么·怎么验证）。

---

## 九、Step 0 完成判定（DoD，六项全绿才进第 1 天）

- [ ] `app\.venv` 是 Python 3.12，`fastapi / sqlalchemy / openai / docx / openpyxl / pytest` 都能 import
- [ ] 自己的 FastAPI 起得来：`/api/v1/time` 返回 `code=0`，`/docs` 200
- [ ] 浏览器能打开自己托管的原生 HTML 页面（不是 file:// 双击）
- [ ] ASR 三选一已通；若都不通，已明确写出 C 方案并装好 faster-whisper
- [ ] 模型 Key 能稳定返回**可解析**的 JSON（3 次里 3 次）
- [ ] `docs/07` + `evidence\` 填满，`AI协作日志` ≥ 2 行，`git log` 有第一次提交

---

## 十、今天不要做的两件事

1. **不要先做 UI**：先让 `curl` 能返回正确的四类结果（摘要/结论/待确认/任务），界面最后两天再做也来得及。
2. **不要把 `.env` 提交**：只提交 `.env.example`；Key 泄露在评分里是"工程规范"扣分项，也是真实事故。

---

## 十一、执行结果（2026-12-11 14:00，S0.1–S0.7 已全部执行）

| 步 | 做了什么 | 结果 | 证据 |
|---|---|---|---|
| S0.1 | 目录归位到 `D:\NAU-AI-Camp`，两个 demo 复制进 `reference\`（711M + 120K） | 完成 | `ls` 结构 |
| S0.2 | `winget install Python.Python.3.12 --scope user` → **3.12.10**；venv 建在 `app\.venv` | 完成 | `evidence/env.txt` |
| S0.3 | 依赖安装 34 个包（清华源，约 40 秒）；`run.py` 起服务 | 完成 | — |
| S0.4 | 原生 HTML 由 FastAPI 托管；另装 Node 26.15.0 **仅用于跑官方前端对照** | 完成 | `/` 200；demo 前端 5173 → 200 |
| S0.5 | **C 方案跑通**：faster-whisper 1.2.1 + small/int8 + CPU | 完成 | `evidence/asr_probe.json` |
| S0.6 | 无 Key → 程序走 mock 模式，`/health` 显示 `llm_mode: mock` | 部分（等 Key） | `evidence/api_health.json` |
| S0.7 | 5 份证据落盘 + 本文件 + 日志 | 完成 | `evidence\` |

### 关键实测数字（写进答辩"我验证过"）

- 环境：Windows 11 26300，**24 核**，Python 3.12.10
- 语音样本：讲师 demo 里的真实会议录音 `89c39f8b…mp3`（1.68MB，**292.97 秒**）
- 模型下载：`small` 共 **464MB**，走 `HF_ENDPOINT=https://hf-mirror.com`，**24.9 秒**完成
- 转写：**165 段**，纯 CPU int8，**105 秒**（约 2.8× 实时）；走 HTTP 上传接口 **130 秒**（含上传与落盘）
- 模型预热 **1.9–2.6 秒**（启动后台线程，不阻塞首个请求）
- 冒烟测试：`pytest tests -q` → **4 passed in 0.29s**

### 踩到的 5 个坑（都已修，写进 README 的 FAQ）

1. **`av` 版本坑**：faster-whisper 1.2.1 传入 `metadata_errors=` 参数，而 **av≥17 已删除该参数** → `TypeError: open() got an unexpected keyword argument 'metadata_errors'`。
   修复：`av==15.1.0`。注意 `av==14.4.0` 在 cp312 上没有 wheel，会退化成源码编译并失败。
2. **`python-multipart` 缺失**：`File(...)` 在 import 阶段就 `RuntimeError`，装包前连测试都收集不了。
3. **循环导入**：`api/v1/asr.py` 从 `app.main` 取 `ok/fail` → `ImportError: cannot import name 'fail' from partially initialized module`。修复：信封单独放 `app/envelope.py`。
4. **模型源**：`huggingface.co` 直连不通（curl 返回 000），必须 `HF_ENDPOINT=https://hf-mirror.com`。
5. **控制台中文乱码**：cmd 默认 GBK，Python 输出 UTF-8 就花屏。修复：`start.bat` 里 `chcp 65001` + `set PYTHONUTF8=1`。

### DoD 勾选

- [x] `.venv` 是 Python 3.12，fastapi / sqlalchemy / openai / pytest 都能 import
- [x] 自己的 FastAPI 起得来：`/api/v1/time` `code=0`，`/docs` 200
- [x] 浏览器能打开自托管 HTML（`http://127.0.0.1:8000/`）
- [x] ASR 已通（C 方案，真实录音转写成功）
- [ ] 模型 Key 稳定返回可解析 JSON —— **无 Key，暂由 mock 模式顶着**；拿到 Key 后跑 `scripts/probe_llm.py` 补齐
- [x] `docs/07` + `evidence\` 填满，日志已写，第一次 `git` 提交待做（下一步）

### 实测记录（check_env.py 输出）

```text
生成时间: 2026-12-11 14:01:28
OS: Windows-11-10.0.26300-SP0    CPU: 24 核
Python: 3.12.10 (D:\NAU-AI-Camp\app\.venv\Scripts\python.exe)
fastapi 0.167.0 | uvicorn 0.56.0 | SQLAlchemy 2.1.10 | pydantic 2.14.4
openai 3.66.0 | httpx 0.29.0 | python-multipart 0.0.34
faster-whisper 1.2.1 | ctranslate2 4.9.2 | av 15.1.0 | onnxruntime 1.32.0 | pytest 9.2.0
```

## 附：推送 GitHub 失败（Recv failure / Could not connect）怎么办

本机网络对 `github.com:443` 会被重置，但 `api.github.com`、`ssh.github.com:443` 正常。
备用通道：SSH 走 443 端口。

1. 本机已生成密钥 `~/.ssh/id_ed25519`，公钥已加到 GitHub 账号（Authentication Key）；
2. 仓库里已配置 `core.sshCommand`（带 `-p 443`）和远端 `github-ssh`；
3. 推送命令：

```bash
git push github-ssh main
git push github-ssh --tags
```

换机器时重新生成密钥，把公钥加到 https://github.com/settings/ssh/new 即可。


# 会议纪要助手（AI 训练营 T1 + T2）

把一段会议逐字稿或录音，整理成**可核对的纪要**：摘要、已确定结论、待确认问题、任务清单。
每条结论都能回到原文，缺失的负责人/时间标"待确认"，不编造。

- **T1（必做）**：文字逐字稿 → 四类整理结果 → 人工核对修改 → 保存/导出
- **T2（进阶）**：多材料问答 + 语音输入（录音直接转文字再整理）

> 当前进度：**Step 0 已完成**（骨架可跑、语音链路已通），T1 业务接口正在开发。
> 完整排期与验收矩阵见 [docs/00](docs/00_作战总览与两周排期.md)、[docs/01](docs/01_需求与验收矩阵.md)。

---

## 一、快速开始（Windows，3 条命令）

前提：**Python 3.12**（命令行执行 `py -0p` 应能看到 `-V:3.12`；没有就 `winget install -e --id Python.Python.3.12`）。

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
.venv\Scripts\python.exe -m pytest tests -q
```

期望：`time` 返回 `{"code":0,...,"trace_id":"..."}`；`health` 里 `llm_mode` 为 `mock` 或 `live`；测试 **4 passed**。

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

复制 `app\.env.example` 为 `app\.env`，填三行：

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
│   ├── app\api\v1\      业务接口（当前：asr）
│   ├── app\services\    能力层（当前：asr）
│   ├── web\index.html   原生页面，无需 Node
│   ├── tests\           冒烟测试
│   ├── run.py / start.bat / requirements*.txt / .env.example
├── docs\                00–07 设计与验收文档
├── samples\             会议逐字稿样例（含一段真实录音的转写）
├── scripts\             环境体检、模型探测
├── evidence\            Step 0 证据、测试记录
└── reference\           官方 demo / 语音课件（只读参考，不提交）
```

---

## 三、已实现 / 未实现（如实标注）

| 能力 | 状态 | 说明 |
|---|---|---|
| 统一响应信封 + trace_id | ✅ | 每个响应都有 `X-Trace-Id`，异常也有中文 message |
| 异常兜底 | ✅ | 404/422/500 都返回信封，不把堆栈丢给前端 |
| 静态页面托管 | ✅ | 不依赖 Node 构建 |
| 语音转文字 | ✅ | 本地 faster-whisper，无 Key 可用 |
| 逐字稿四类结果整理 | ⬜ 开发中 | T1 核心 |
| 原文溯源定位 | ⬜ 开发中 | 每条结论带 `quote` + 段落号 + 字符区间 |
| 人工修改 / 保存 / 导出 | ⬜ 开发中 | T1 核心 |
| 多材料问答 | ⬜ 开发中 | T2 |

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

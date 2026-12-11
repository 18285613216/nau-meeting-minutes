#!/usr/bin/env python
"""一条命令接上真实大模型：读 Key 文件 → 写 app/.env → 当场探测。

用法（在 D:\\NAU-AI-Camp 目录）：
    .venv\\Scripts\\python scripts\\set_llm_key.py --preset deepseek
    # 默认从「会议纪要助手Key.txt」读，也可以 --key-file 指定别的文件

常用服务商（--preset）：
    deepseek      https://api.deepseek.com/v1            deepseek-chat
    siliconflow   https://api.siliconflow.cn/v1          Qwen/Qwen2.5-72B-Instruct
    dashscope     https://dashscope.aliyuncs.com/compatible-mode/v1  qwen-plus
    ark           https://ark.cn-beijing.volces.com/api/v3          doubao-pro-32k
    zhipu         https://open.bigmodel.cn/api/paas/v4   glm-4-flash
    custom        自己用 --base-url 和 --model 指定

只做三件事：校验 Key 非空、写入 app/.env、跑一次探测。失败会说明卡在哪一步。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / "app" / ".env"
DEFAULT_KEY_FILE = ROOT / "会议纪要助手Key.txt"

PRESETS = {
    "deepseek": ("https://api.deepseek.com/v1", "deepseek-chat"),
    "siliconflow": ("https://api.siliconflow.cn/v1", "Qwen/Qwen2.5-72B-Instruct"),
    "dashscope": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    "ark": ("https://ark.cn-beijing.volces.com/api/v3", "doubao-pro-32k"),
    "zhipu": ("https://open.bigmodel.cn/api/paas/v4", "glm-4-flash"),
}


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="把 API Key 写进 app/.env 并当场探测")
    ap.add_argument("--key-file", default=str(DEFAULT_KEY_FILE), help="存 Key 的文本文件")
    ap.add_argument("--preset", default="", help="服务商预设：" + " / ".join(PRESETS))
    ap.add_argument("--base-url", default="", help="自定义接口地址，如 https://xxx/v1")
    ap.add_argument("--model", default="", help="自定义模型名")
    ap.add_argument("--no-probe", action="store_true", help="只写配置，不探测")
    return ap.parse_args()


def read_key(path: Path) -> str:
    if not path.exists():
        raise SystemExit(f"[×] 找不到 Key 文件：{path}\n    先新建这个文件，把 Key 粘进去（只放一行 Key，不要写别的）。")
    raw = path.read_text(encoding="utf-8-sig", errors="replace").strip()
    # 允许 "sk-xxx" 带引号，或一整段说明里夹着 Key
    for token in raw.replace('"', " ").replace("'", " ").split():
        if token.startswith("sk-") or token.startswith("KEY-") or len(token) > 30:
            return token.strip()
    if not raw:
        raise SystemExit(
            f"[×] Key 文件是空的：{path}\n"
            "    这个文件现在 0 字节。请用记事本打开，粘贴你的 Key（一行，形如 sk-xxxxxxxx），保存后再运行本脚本。"
        )
    return raw.splitlines()[0].strip()


def main() -> None:
    args = parse_args()
    key = read_key(Path(args.key_file))
    if len(key) < 20:
        raise SystemExit(f"[×] 这串太短，不像完整 Key（{len(key)} 位）：{key[:6]}…\n    请检查是不是复制少了一截。")

    if args.preset:
        if args.preset not in PRESETS:
            raise SystemExit(f"[×] 不认识的预设 {args.preset}，可选：{', '.join(PRESETS)}")
        base_url, model = PRESETS[args.preset]
    else:
        base_url, model = args.base_url.strip(), args.model.strip()
        if not base_url or not model:
            raise SystemExit(
                "[×] 还需要知道两件事：接口地址和模型名。\n"
                "    方式一：--preset deepseek（或 siliconflow / dashscope / ark / zhipu）\n"
                "    方式二：--base-url https://xxx/v1 --model 模型名"
            )
    if not base_url.endswith("/v1") and "/api/v3" not in base_url and "/paas/v4" not in base_url:
        base_url = base_url.rstrip("/") + "/v1"

    ENV_FILE.write_text(
        "# 真实大模型配置（本文件不提交，.gitignore 已排除）\n"
        f"LLM_BASE_URL={base_url}\n"
        f"LLM_API_KEY={key}\n"
        f"LLM_MODEL={model}\n",
        encoding="utf-8",
    )
    print(f"[√] 已写入 {ENV_FILE}")
    print(f"    接口：{base_url}")
    print(f"    模型：{model}")
    print(f"    Key ：{key[:6]}…{key[-4:]}（{len(key)} 位）")

    if args.no_probe:
        return

    print("\n[1/2] 探测接口能不能用……")
    probe = ROOT / "scripts" / "probe_llm.py"
    r = subprocess.run(
        [sys.executable, str(probe)],
        cwd=str(ROOT / "app"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    out = (r.stdout or "") + (r.stderr or "")
    print(out.strip()[:2000])
    if r.returncode != 0 or "失败" in out or "✗" in out:
        print("\n[!] 探测没过。常见原因：Key 无效/欠费、模型名不对、接口地址少了 /v1。")
        print("    改好后重跑本脚本即可，配置不会丢。")
        raise SystemExit(1)

    print("\n[2/2] 重启服务后生效：")
    print("    start.bat        （或 .venv\\Scripts\\python -m uvicorn app.main:app --port 8000）")
    print("    打开 /api/v1/health 看 llm_mode 是否变成 live")


if __name__ == "__main__":
    main()

"""写/检查 app/.env 里的模型配置（不打印明文 Key）。

用法：
  python scripts/setup_env.py --check          # 已配置 Key 返回 0，否则返回 2
  python scripts/setup_env.py --show           # 打印脱敏后的当前配置
  python scripts/setup_env.py --key sk-xxx --base https://api.deepseek.com/v1 --model deepseek-chat
"""
from __future__ import annotations

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENV = ROOT / "app" / ".env"
EXAMPLE = ROOT / "app" / ".env.example"

DEFAULTS = {
    "LLM_BASE_URL": "https://api.deepseek.com/v1",
    "LLM_MODEL": "deepseek-chat",
}


def read_env() -> dict[str, str]:
    if not ENV.exists():
        return {}
    data: dict[str, str] = {}
    for line in ENV.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip()
    return data


def write_env(values: dict[str, str]) -> None:
    lines = []
    if EXAMPLE.exists():
        for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
            key = line.split("=", 1)[0].strip() if "=" in line and not line.strip().startswith("#") else None
            if key and key in values:
                lines.append(f"{key}={values[key]}")
            else:
                lines.append(line)
    else:
        lines = [f"{k}={v}" for k, v in values.items()]
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")


def mask(value: str) -> str:
    if not value:
        return "(空)"
    if len(value) <= 10:
        return value[:3] + "***"
    return f"{value[:7]}…{value[-4:]}（共 {len(value)} 位）"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--key", default="")
    ap.add_argument("--base", default="")
    ap.add_argument("--model", default="")
    args = ap.parse_args()

    env = read_env()

    if args.check:
        ok = bool(env.get("LLM_API_KEY"))
        print("LLM ready" if ok else "LLM_KEY_MISSING")
        return 0 if ok else 2

    if args.show:
        print(f"BASE_URL = {env.get('LLM_BASE_URL') or '(未设置，退回 mock)'}")
        print(f"MODEL    = {env.get('LLM_MODEL') or '(未设置)'}")
        print(f"API_KEY  = {mask(env.get('LLM_API_KEY', ''))}")
        return 0

    if not args.key:
        print("没有收到 --key。")
        return 1

    key = args.key.strip()
    if not key.startswith("sk-") or len(key) < 20:
        print("提示：Key 一般以 sk- 开头且较长，请确认没复制错；仍按你给的值写入。")

    values = dict(env)
    values["LLM_API_KEY"] = key
    values["LLM_BASE_URL"] = args.base.strip() or env.get("LLM_BASE_URL") or DEFAULTS["LLM_BASE_URL"]
    values["LLM_MODEL"] = args.model.strip() or env.get("LLM_MODEL") or DEFAULTS["LLM_MODEL"]
    write_env(values)
    print(f"已写入 app/.env：KEY={mask(key)}  MODEL={values['LLM_MODEL']}  BASE={values['LLM_BASE_URL']}")
    print("重启服务后生效。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python
"""探测模型接口能力：能不能返回可解析 JSON、延迟多少、token 怎么算。

用法（PowerShell）：
    $env:LLM_BASE_URL="https://xxx/v1"
    $env:LLM_API_KEY="sk-..."
    $env:LLM_MODEL="deepseek-chat"
    .venv\\Scripts\\python.exe ..\\scripts\\probe_llm.py
    .venv\\Scripts\\python.exe ..\\scripts\\probe_llm.py --json-mode   # 顺带试 response_format

只读探测，不改项目文件；结果打印到 stdout，重定向即证据：
    ... probe_llm.py > ..\\evidence\\probe.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

PROMPT = (
    "只输出一个 JSON 对象，不要 Markdown、不要解释。"
    '格式：{"ok": true, "speaker": "李航", "due": "2026-12-03"}'
)


def load_dotenv() -> None:
    """有 .env 就读一下，避免每次都 set 环境变量。"""
    for base in (Path.cwd(), Path.cwd().parent, Path(__file__).resolve().parent.parent,
                 Path(__file__).resolve().parent.parent / "app"):
        env_file = base / ".env"
        if not env_file.exists():
            continue
        for raw in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            os.environ.setdefault(key.strip(), val.strip().strip('"\''))
        return


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json-mode", action="store_true", help="额外测试 response_format=json_object")
    ap.add_argument("--runs", type=int, default=3, help="每种模式跑几次（默认 3）")
    args = ap.parse_args()

    load_dotenv()
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    report: dict = {"base_url": base_url, "model": model, "checks": []}

    if not (base_url and api_key and model):
        print("[!] 缺环境变量：LLM_BASE_URL / LLM_API_KEY / LLM_MODEL 三个都要有", file=sys.stderr)
        return 2

    try:
        from openai import OpenAI
    except ImportError:
        print("[!] 没装 openai：.venv\\Scripts\\python.exe -m pip install openai", file=sys.stderr)
        return 2

    client = OpenAI(base_url=base_url, api_key=api_key, timeout=60)

    def once(use_json_mode: bool) -> dict:
        kwargs: dict = {
            "model": model,
            "messages": [{"role": "user", "content": PROMPT}],
            "temperature": 0,
        }
        if use_json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        t0 = time.perf_counter()
        try:
            resp = client.chat.completions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:400]}
        ms = int((time.perf_counter() - t0) * 1000)
        text = (resp.choices[0].message.content or "").strip()
        try:
            parsed = json.loads(text)
            parse_ok = True
        except Exception:
            parsed, parse_ok = None, False
        usage = getattr(resp, "usage", None)
        return {
            "ok": True,
            "latency_ms": ms,
            "json_parsed": parse_ok,
            "finish_reason": resp.choices[0].finish_reason,
            "raw": text[:500],
            "usage": {
                "prompt": getattr(usage, "prompt_tokens", None),
                "completion": getattr(usage, "completion_tokens", None),
                "total": getattr(usage, "total_tokens", None),
            }
            if usage
            else None,
        }

    for label, use_json in (("plain", False), ("json_object", args.json_mode)):
        if label == "json_object" and not use_json:
            continue
        runs = [once(use_json) for _ in range(max(1, args.runs))]
        ok_runs = [r for r in runs if r.get("ok")]
        parsed_runs = [r for r in ok_runs if r.get("json_parsed")]
        entry = {
            "mode": label,
            "runs": runs,
            "success_rate": f"{len(ok_runs)}/{len(runs)}",
            "json_rate": f"{len(parsed_runs)}/{len(runs)}",
            "avg_latency_ms": (sum(r["latency_ms"] for r in ok_runs) // len(ok_runs)) if ok_runs else None,
        }
        report["checks"].append(entry)
        print(f"\n=== {label} ===")
        print(json.dumps(entry, ensure_ascii=False, indent=2))

    report["conclusion"] = {
        "llm_reachable": any(c["success_rate"] != "0/" + str(args.runs) for c in report["checks"]),
        "json_object_supported": any(
            c["mode"] == "json_object" and not c["success_rate"].startswith("0/") for c in report["checks"]
        ),
        "notes": "json_rate 低于 3/3 时，prompt 里必须写死格式，并在代码里做一次修复重试。",
    }
    print("\n=== 结论 ===")
    print(json.dumps(report["conclusion"], ensure_ascii=False, indent=2))
    print("\n--- 完整报告（可重定向保存）---")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

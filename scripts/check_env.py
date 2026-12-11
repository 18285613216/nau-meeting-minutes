#!/usr/bin/env python
"""环境体检：一条命令看清"这台机器能不能跑这个项目"。

用法（在项目根目录）：
    python scripts/check_env.py
    python scripts/check_env.py --probe http://127.0.0.1:8000/api/v1/time

只读、不改任何文件；不联网（除非传 --probe 去探本机接口）。
把输出贴进 docs/07_环境与能力基线.md，就是 Step 0 的证据。
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import platform
import shutil
import socket
import subprocess
import sys
import urllib.request

for _stream in (sys.stdout, sys.stderr):
    try:  # 让中文在 UTF-8 终端里正常显示（cmd.exe 请先 chcp 65001）
        _stream.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

WANT_PKGS = [
    "fastapi",
    "uvicorn",
    "sqlalchemy",
    "pydantic",
    "pydantic-settings",
    "openai",
    "httpx",
    "python-docx",
    "openpyxl",
    "pytest",
    "aiohttp",
]


def line(title: str) -> None:
    print(f"\n=== {title} " + "=" * max(0, 46 - len(title)))


def ver(pkg: str) -> str:
    try:
        return md.version(pkg)
    except md.PackageNotFoundError:
        return "未安装"


def port_free(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) != 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", default="", help="要探的接口地址，如 http://127.0.0.1:8000/api/v1/time")
    args = ap.parse_args()

    problems: list[str] = []

    line("系统")
    print(f"OS            : {platform.platform()}")
    print(f"Python        : {sys.version.split()[0]}  ({sys.executable})")
    if sys.version_info[:2] not in {(3, 11), (3, 12), (3, 13)}:
        problems.append(f"Python {sys.version.split()[0]} 不在推荐区间 3.11–3.13（3.14+ 部分库未适配）")

    line("Python 依赖")
    for pkg in WANT_PKGS:
        print(f"{pkg:<18}: {ver(pkg)}")
    if ver("fastapi") == "未安装":
        problems.append("fastapi 未安装：先建 venv 再 pip install -r requirements.txt")

    line("前端工具链（本项目用原生 HTML，不需要 Node；仅作记录）")
    for exe in ("node", "npm", "pnpm"):
        path = shutil.which(exe)
        print(f"{exe:<5}: {path or '未安装'}")
    print("说明: docs/03 已选原生 HTML+JS，由 FastAPI 直接托管，因此 Node 缺失不影响主线。")

    line("端口占用")
    for port in (8000, 8010, 5173, 8765):
        busy = not port_free(port)
        print(f"{port:<5}: {'占用' if busy else '空闲'}")
        if busy and port in (8000, 5173):
            problems.append(f"端口 {port} 被占用：脚本会先杀进程，确认不是别的项目")

    if args.probe:
        line("接口探针")
        try:
            with urllib.request.urlopen(args.probe, timeout=5) as r:
                body = r.read().decode("utf-8", "replace")
                print(f"HTTP {r.status}")
                print(body[:600])
                try:
                    ok = json.loads(body).get("code") == 0
                except Exception:
                    ok = False
                if not ok:
                    problems.append("接口返回了，但 code != 0，统一响应包体不对")
        except Exception as exc:  # noqa: BLE001
            print(f"请求失败: {exc}")
            problems.append("接口探针失败：后端没起来，或端口不对")

    line("结论")
    if problems:
        for p in problems:
            print(f"[!] {p}")
        return 1
    print("[OK] 没有发现阻塞项，可以进入下一步")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

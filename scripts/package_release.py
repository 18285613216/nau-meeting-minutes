"""把项目打成可提交的 zip（默认 dist/NAU-AI-Camp-v<版本>.zip）。

规则：
- 只打源码、文档、样例、截图、脚本；不打 .git / .venv / data / logs / dist；
- 自动排除 .env、*Key*.txt、*.db、*.log —— 密钥和本机数据绝不进包；
- 打完自检：zip 里若出现 `sk-` 开头的长串，直接报错退出。
"""
from __future__ import annotations

import hashlib
import os
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", ".venv", "data", "logs", "dist", "__pycache__", ".pytest_cache",
             "node_modules", "reference", ".tmp_aicamp"}
SKIP_SUFFIX = {".pyc", ".pyo", ".zip", ".db", ".db-shm", ".db-wal", ".log"}
SKIP_NAMES = {".env"}
SECRET_RE = re.compile(r"sk-[A-Za-z0-9]{16,}")


def version() -> str:
    cfg = (ROOT / "app" / "app" / "config.py").read_text(encoding="utf-8")
    m = re.search(r'version:\s*str\s*=\s*"([^"]+)"', cfg)
    return m.group(1) if m else "0.0.0"


def include(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    parts = set(rel.parts)
    if parts & SKIP_DIRS:
        return False
    if path.name in SKIP_NAMES:
        return False
    if "key" in path.name.lower() and path.suffix.lower() in {".txt", ".env", ".json"}:
        return False
    if path.suffix.lower() in SKIP_SUFFIX:
        return False
    if path.name.endswith((".db", ".db-shm", ".db-wal")):
        return False
    return True


def main() -> int:
    ver = version()
    out = ROOT / "dist" / f"NAU-AI-Camp-v{ver}.zip"
    out.parent.mkdir(exist_ok=True)
    files = [p for p in ROOT.rglob("*") if p.is_file() and include(p)]
    files.sort(key=lambda p: p.relative_to(ROOT).as_posix().lower())

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for f in files:
            zf.write(f, arcname=("NAU-AI-Camp/" + f.relative_to(ROOT).as_posix()))

    # 自检 1：包里不能有密钥
    leaks = []
    with zipfile.ZipFile(out) as zf:
        for name in zf.namelist():
            if not name.lower().endswith((".py", ".md", ".json", ".txt", ".bat", ".html", ".css", ".js", ".yml", ".yaml", ".toml")):
                continue
            text = zf.read(name).decode("utf-8", "ignore")
            if SECRET_RE.search(text):
                leaks.append(name)
    # 自检 2：包里不能有 .env / Key 文件
    bad_files = [n for n in zipfile.ZipFile(out).namelist()
                 if n.endswith("/.env") or "Key.txt" in n or n.endswith(".db")]
    if leaks or bad_files:
        out.unlink()
        print("[FAIL] 发现不该进包的内容：", leaks, bad_files)
        return 1

    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    size_mb = out.stat().st_size / 1024 / 1024
    print(f"[OK] {out}")
    print(f"     文件 {len(files)} 个，{size_mb:.2f} MB")
    print(f"     SHA256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

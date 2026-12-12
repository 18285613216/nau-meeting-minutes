"""docs/10 → 一页 A4 PDF（用 Edge 无头打印），并报告页数。"""
import pathlib
import re
import subprocess

import markdown
from pypdf import PdfReader

ROOT = pathlib.Path(r"D:\NAU-AI-Camp")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
SRC = ROOT / "docs" / "10_AI使用说明_提交版.md"
HTML = ROOT / "dist" / "_ai_note.html"
PDF = ROOT / "dist" / "AI协作说明_提交版.pdf"

CSS = """
@page { size: A4; margin: 10mm 11mm; }
* { box-sizing: border-box; }
body { margin:0; font-family: "Microsoft YaHei","PingFang SC",system-ui,sans-serif;
       color:#111; font-size:8.9pt; line-height:1.42; }
h1 { font-size:13pt; margin:0 0 3.4mm; padding-bottom:2mm; border-bottom:1.2pt solid #222; }
h2 { font-size:9.8pt; margin:2.2mm 0 0.8mm; }
p { margin:0 0 1.1mm; }
ul,ol { margin:0 0 1.1mm; padding-left:4.6mm; }
li { margin:0 0 0.35mm; }
strong { font-weight:700; }
code { background:#f2f3f5; padding:0 1mm; border-radius:2px; font-family:Consolas,monospace; font-size:8.8pt; }
hr { border:0; border-top:0.5pt solid #ddd; margin:3mm 0; }
table { border-collapse:collapse; width:100%; margin:1.5mm 0; }
th,td { border:0.5pt solid #bbb; padding:1mm 1.6mm; font-size:9pt; }
"""


def build_html():
    text = SRC.read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["tables", "sane_lists"])
    HTML.write_text(
        f"<!doctype html><meta charset='utf-8'><style>{CSS}</style><body>{body}</body>",
        encoding="utf-8",
    )


def print_pdf():
    if PDF.exists():
        PDF.unlink()
    subprocess.run(
        [EDGE, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
         f"--print-to-pdf={PDF}", HTML.as_uri()],
        check=True, capture_output=True, timeout=120,
    )


def main():
    build_html()
    print_pdf()
    pages = len(PdfReader(str(PDF)).pages)
    print("PDF", PDF, "pages", pages, "size", round(PDF.stat().st_size / 1024), "KB")
    return pages


if __name__ == "__main__":
    main()

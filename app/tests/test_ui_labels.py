# -*- coding: utf-8 -*-
"""v0.7.0 版面：分区外框、摘要标题框外、条目编号、术语统一。

这些是纯前端改动，用"检查模板里有没有关键结构"的方式守住，
避免以后改 HTML 时把外框或编号弄丢（页面样式本身靠截图人工确认）。
"""
from pathlib import Path

DETAIL = Path(__file__).resolve().parents[1] / "web" / "detail.html"


def test_sections_have_panel_frame():
    html = DETAIL.read_text(encoding="utf-8")
    assert html.count('<section class="panel">') == 4
    assert 'class="summary-box" id="summary"' in html


def test_summary_title_outside_textbox():
    html = DETAIL.read_text(encoding="utf-8")
    # 标题在 panel-head 里，文本框是单独的 summary-box
    assert "<h3>会议摘要</h3>" in html
    assert 'class="summary-box" id="summary"' in html


def test_terms_renamed():
    html = DETAIL.read_text(encoding="utf-8")
    assert "待确认议题" in html and "行动项清单" in html
    assert "待确认问题" not in html and "任务清单" not in html


def test_items_are_numbered():
    html = DETAIL.read_text(encoding="utf-8")
    assert 'class="seq"' in html
    assert "items.conclusions.map((it, i) => itemHtml(it, i + 1))" in html
    assert "items.questions.map((it, i) => itemHtml(it, i + 1))" in html
    assert "items.actions.map((it, i) => itemHtml(it, i + 1))" in html

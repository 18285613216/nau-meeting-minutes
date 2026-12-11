# -*- coding: utf-8 -*-
"""v0.7.0/0.7.1 版面：分区外框、摘要标题框外、条目编号、术语统一。

这些是纯前端改动，用"检查模板里有没有关键结构"的方式守住，
避免以后改 HTML 时把外框、编号、改名弄丢（页面样式本身靠截图人工确认）。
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
    """v0.7.1：序号在状态点里，不再单独一个 .seq 方块。"""
    html = DETAIL.read_text(encoding="utf-8")
    assert '<span class="dot ${dotCls}" title="${esc(dotTip)}">${seq || ""}</span>' in html
    assert "items.conclusions.map((it, i) => itemHtml(it, i + 1))" in html
    assert "items.questions.map((it, i) => itemHtml(it, i + 1))" in html
    assert "items.actions.map((it, i) => itemHtml(it, i + 1))" in html


def test_card_no_longer_repeats_quote_or_type():
    """v0.7.1：卡片里不再重复原文引用，也不再显示类型标签（看分区标题即可）。"""
    html = DETAIL.read_text(encoding="utf-8")
    assert 'it.quote ? `<div class="q">' not in html
    assert '<span class="chip">${TYPE_LABEL[it.item_type]' not in html


def test_edit_select_uses_short_names():
    """v0.7.2：编辑表单类型名用短叫法："已确定 / 待确认 / 行动项"。"""
    html = DETAIL.read_text(encoding="utf-8")
    assert 'const EDIT_LABEL = { CONCLUSION: "已确定", QUESTION: "待确认", ACTION: "行动项" }' in html
    assert "${EDIT_LABEL[k]}" in html


def test_summary_has_no_edit_button():
    """v0.7.2：摘要在界面上不再提供编辑入口（后端 PATCH 接口保留给接口层使用）。"""
    html = DETAIL.read_text(encoding="utf-8")
    assert "btnEditSummary" not in html
    assert "summaryInput" not in html


def test_source_key_is_humanized():
    """v0.7.2：原文出处右上角显示"第 N 句"，原始分句编号放在悬停提示里。"""
    html = DETAIL.read_text(encoding="utf-8")
    assert '`第 ${Number(segNo[1])} 句`' in html
    assert "原文分句编号：" in html

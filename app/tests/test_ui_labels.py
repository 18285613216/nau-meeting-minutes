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


def test_summary_edit_by_double_click():
    """v0.7.2/0.7.3：摘要不挂「编辑」按钮，双击摘要框进入编辑，Esc 退出。"""
    html = DETAIL.read_text(encoding="utf-8")
    assert "btnEditSummary" not in html                     # 没有常驻的编辑按钮
    assert 'id="summary" title="双击可编辑摘要"' in html
    assert '$("#summary").addEventListener("dblclick", openSummaryEdit)' in html
    assert 'if (e.key === "Escape") closeSummaryEdit();' in html
    assert 'id="summaryEdit" class="hidden"' in html


def test_source_key_is_humanized():
    """v0.7.2：原文出处右上角显示"第 N 句"，原始分句编号放在悬停提示里。"""
    html = DETAIL.read_text(encoding="utf-8")
    assert '`第 ${Number(segNo[1])} 句`' in html
    assert "原文分句编号：" in html


def test_manual_item_clears_source_key():
    """v0.7.3：点人工条目时，右上角不能再留着上一条的"第 N 句"。"""
    html = DETAIL.read_text(encoding="utf-8")
    assert '$("#srcKey").textContent = "无原文";' in html
    assert '$("#srcKey").textContent = "未定位";' in html


def test_v08_index_has_delete_and_autofill():
    """v0.8.0：列表页有删除入口、勾选条、参会人字段，且逐字稿换行保留。"""
    index = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    detail = (Path(__file__).resolve().parents[1] / "web" / "detail.html").read_text(encoding="utf-8")
    assert 'id="btnDel"' in index and "删除选中" in index and 'id="selBar"' in index
    assert 'id="fParticipants"' in index and "/api/v1/meetings/prefill" in index
    assert 'id="btnInfo"' in detail and "会议信息" in detail
    assert 'id="fullText"' in detail and "会议原文" in detail
    assert ".trans {" in (Path(__file__).parents[1] / "web/app.css").read_text(encoding="utf-8")


def test_v081_delete_ux_and_autosave():
    """v0.8.1：全选是蓝色主按钮、没有重复的取消、新建后自动保存、详情不再显示保存状态。"""
    index = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    detail = (Path(__file__).resolve().parents[1] / "web" / "detail.html").read_text(encoding="utf-8")
    assert 'class="btn primary small" id="btnSelAll"' in index
    assert 'id="btnSelCancel"' not in index
    assert "/save`" in index                            # 新建后自动保存
    assert "尚未保存" not in detail
    assert "已保存 " not in detail


def test_v082_select_all_toggle_and_task_fields():
    """v0.8.2：全选是开关；会议信息叫法统一；行动项负责人/截止时间纯文本 + 状态框。"""
    index = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    detail = (Path(__file__).resolve().parents[1] / "web" / "detail.html").read_text(encoding="utf-8")
    assert "全选是开关" in index
    assert "会议参会人<input" in detail
    assert 'fieldLine("负责人"' in detail and 'fieldLine("截止时间"' in detail
    assert "st-ok" in detail and "st-none" in detail
    assert "负责人待确认" not in detail
    assert "时间待确认" not in detail


def test_field_status_mapping():
    """模型给状态就认白名单，没给就按有值/没值推断。"""
    from app.services.provider.live import _field_status

    assert _field_status("CONFIRMED", None) == "CONFIRMED"
    assert _field_status("relative", "周四") == "RELATIVE"
    assert _field_status("TBD", None) == "TBD"
    assert _field_status(None, "李航") == "CONFIRMED"
    assert _field_status(None, None) is None
    assert _field_status("乱写", "x") == "CONFIRMED"

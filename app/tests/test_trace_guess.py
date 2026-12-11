"""v0.8.4：找不到原句的条目，也要能给出"最可能的位置"。"""

from app.services.segmenter import split_segments
from app.services.trace import best_guess, locate

TRANSCRIPT = """陈晨：人都到齐了，开始吧。
王悦：先说时间吧，我这边 12 月 11 号下午有空。
陈晨：那就定 12 月 11 号下午两点到四点，教二楼 301。
赵宁：设备得提前测一下，投影、麦克风、网络。
陈晨：谁来负责测设备，等场地定了再说。
"""


def test_locate_ok():
    segs = split_segments(TRANSCRIPT)
    loc = locate("那就定 12 月 11 号下午两点到四点", TRANSCRIPT, segs)
    assert loc["trace_status"] == "OK"
    assert TRANSCRIPT[loc["char_start"]:loc["char_end"]].startswith("那就定")


def test_best_guess_returns_real_offset():
    segs = split_segments(TRANSCRIPT)
    g = best_guess(TRANSCRIPT, segs, "设备提前测试 投影和网络")
    assert g["char_start"] >= 0
    assert g["snippet"]
    # 给出的区间必须真的落在原文上，前端才能高亮
    assert TRANSCRIPT[g["char_start"]:g["char_end"]] == g["snippet"]


def test_best_guess_without_overlap_still_returns_segment():
    segs = split_segments(TRANSCRIPT)
    g = best_guess(TRANSCRIPT, segs, "完全无关的一句话")
    assert g["char_start"] >= 0

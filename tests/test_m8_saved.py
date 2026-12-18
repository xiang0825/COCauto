from types import SimpleNamespace as NS
from unittest.mock import Mock
from pathlib import Path

import cv2
import numpy as np
import pytest


def 框(字, x, y):
    return (
        [[x - 25, y - 8], [x + 25, y - 8], [x + 25, y + 8], [x - 25, y + 8]],
        字,
        0.98,
    )


def test_真实页签():
    from 任务流程.军队配置.套用配置 import 读取文字, 找入口
    from 模块.检测.OCR识别器 import 安全OCR引擎

    样本 = list((Path(__file__).parent / "fixtures/军队编辑").glob("16本*.png"))
    assert len(样本) >= 2
    for p in 样本:
        t = NS(上下文=NS(获取OCR引擎=lambda: 安全OCR引擎()))
        x, y = 找入口(读取文字(t, cv2.imread(str(p))))
        assert 350 <= x <= 480 and 45 <= y <= 80


@pytest.mark.parametrize(
    "情况",
    ["关闭", "未校准", "低分", "同名", "价格", "宝石", "偏移", "停止", "错配", "正常"],
)
def test_套用后才验收(monkeypatch, 情况):
    from 任务流程.军队配置 import 套用配置 as m
    from 任务流程.军队配置.编辑军队 import 配置签名

    配置 = {"兵种": {"飞龙": 1}, "法术": {"闪电法术": 1}, "攻城": {"攻城气球": 1}}
    参数 = dict(
        calibrated=情况 != "未校准",
        启用=情况 != "关闭",
        映射={配置签名(配置): "飞龙一队"},
    )
    入口 = [框("我的军队", 150, 60), 框("已保存的配置", 400, 60)]
    列表 = 入口 + [框("飞龙一队", 200, 160), 框("使用", 600, 160)]
    if 情况 == "价格":
        列表.append(框("MYR 4.99", 580, 165))
    if 情况 == "同名":
        列表.append(框("飞龙一队", 200, 300))
    if 情况 == "低分":
        列表[-1] = (*列表[-1][:2], 0.2)
    二次 = 列表 if 情况 != "偏移" else 列表[:-1] + [框("使用", 600, 195)]
    monkeypatch.setattr(
        m, "读取文字", Mock(side_effect=[入口, 入口, 列表, 二次, 入口, 入口])
    )
    monkeypatch.setattr(m.日常公共, "区域含宝石图标", lambda *a: 情况 == "宝石")
    ctx = NS(点击=Mock(return_value=True), 脚本延时=Mock(), 置脚本状态=Mock())
    t = NS(
        上下文=ctx,
        _截图=lambda: np.zeros((600, 800, 3), np.uint8),
        _已请求停止=lambda: 情况 == "停止",
    )
    自身 = {
        "兵种": ({"飞龙": 10}, 200),
        "法术": ({"闪电法术": 1}, 1),
        "攻城": ({"攻城气球": 1}, 1),
    }

    def 读(区):
        单位, 数 = 自身[区]
        if 情况 == "错配":
            return None, "无"
        return {"单位": 单位, "容量": [数, 数]}, ""

    t._读取分区阵容 = 读
    结果 = m.尝试套用(t, 配置, 参数)
    if 情况 in ("同名", "低分", "偏移", "价格"):
        assert not getattr(ctx, "_保存配置待核实", False)
    if 情况 == "错配":
        assert ctx._保存配置待核实
    if 情况 == "正常":
        assert not ctx._保存配置待核实
        assert 结果["人口"] == [200, 200] and ctx.点击.call_count == 2
    else:
        assert not 结果
        assert ctx.点击.call_count <= (
            2
            if 情况 == "错配"
            else 0
            if 情况 in ("关闭", "未校准", "停止", "宝石")
            else 1
        )

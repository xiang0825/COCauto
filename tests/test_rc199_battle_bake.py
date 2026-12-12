"""进攻前自动使用战斗糕点：用真实截图走完整流程，任何对不上都不点“使用”。"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import pytest

from 任务流程.日常 import 战斗糕点 as 糕点
from 模块.检测.OCR识别器 import 安全OCR引擎
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

根 = Path(__file__).parents[1]
样本 = 根 / "tests" / "回放样本" / "16比9"


@pytest.fixture(scope="module")
def 引擎():
    return 安全OCR引擎(), 页面识别器(模板匹配引擎(图片库路径=str(根 / "img")))


def 图(名):
    return cv2.resize(cv2.imread(str(样本 / f"{名}.jpg")), (800, 600), interpolation=cv2.INTER_AREA)


主页, 盒子, 窗口, 已生效 = (
    "snack_unused_badge_20261212", "snack_box_unused_bake_20261212",
    "snack_bake_use_dialog_20261212", "snack_box_open_20261211",
)


def 假上下文(引擎, 转移, 初始=主页):
    ocr, 识别器 = 引擎
    状态 = {"页": 初始}
    点击, 日志 = [], []

    def 点(x, y, **_k):
        点击.append((x, y))
        状态["页"] = 转移(状态["页"], x, y)
        return True

    return SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 图(状态["页"])),
        获取OCR引擎=lambda: ocr, _获取点击页面识别器=lambda: 识别器,
        点击已确认安全按钮=点, 脚本延时=lambda _毫秒: None, 置脚本状态=日志.append,
    ), 点击, 日志


def 正常转移(页, x, y):
    if (x, y) == 糕点.零食盒按钮:
        return {主页: 盒子, 盒子: 主页, 已生效: 主页}[页]
    if 页 == 盒子 and 500 < x < 625 and 385 < y < 495:
        return 窗口
    if 页 == 窗口 and 462 < x < 618 and 446 < y < 528:
        return 已生效
    raise AssertionError(f"点到了不该点的地方：{页} {x},{y}")


def test_完整流程用掉糕点并收起零食盒(引擎):
    上下文, 点击, 日志 = 假上下文(引擎, 正常转移)
    assert 糕点.尝试使用战斗糕点(上下文)
    assert len(点击) == 4  # 开盒 → 点卡 → 使用 → 收起
    assert "战斗糕点已生效" in 日志


def test_没有红色数字就什么都不点(引擎):
    上下文, 点击, _ = 假上下文(引擎, 正常转移, 初始=已生效)
    assert not 糕点.尝试使用战斗糕点(上下文)
    assert 点击 == []


@pytest.mark.parametrize("改写", [
    {"2倍战斗糕点": "英雄强化点心"},           # 别的零食不替用户用
    {"使用_按钮": "使用 25"},                  # 按钮上带数字（可能要宝石）
    {"2倍资源奖励": "花费宝石购买"},           # 出现危险词
])
def test_窗口对不上时只关闭绝不点使用(引擎, monkeypatch, 改写):
    原读 = 糕点._读文字

    def 读(上下文, 图像, 区域):
        结果 = 原读(上下文, 图像, 区域)
        if 区域 != 糕点.窗口区域:
            return 结果
        return [
            (改写.get("使用_按钮" if 文 == "使用" else 文, 文), 点) for 文, 点 in 结果
        ]

    monkeypatch.setattr(糕点, "_读文字", 读)
    关闭过 = []

    def 转移(页, x, y):
        if 页 == 窗口:
            assert x > 595 and y < 95, "只能点右上角关闭"
            关闭过.append(1)
            return 盒子
        return 正常转移(页, x, y)

    上下文, _, _ = 假上下文(引擎, 转移)
    assert not 糕点.尝试使用战斗糕点(上下文)
    assert 关闭过 == [1]


def test_金币圣水都满才算满():
    满 = {"金币": 31_000_000, "圣水": 31_000_000}
    assert 糕点.资源都满了(满, 满)
    assert not 糕点.资源都满了({"金币": 20_000_000, "圣水": 31_000_000}, 满)
    涨 = {"金币": 12_345_678, "圣水": 9_876_543}
    assert not 糕点.资源都满了(涨, 涨)  # 一直在涨、没顶满

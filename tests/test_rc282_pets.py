"""rc282：没带战宠的出战英雄自动配空闲战宠（12/18 实机截图）。"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2

from 任务流程.军队配置 import 出战英雄
from 任务流程.军队配置.编辑军队 import 关闭按钮, 编辑军队任务
from 模块.检测.OCR识别器 import 安全OCR引擎

夹具 = Path(__file__).parent / "fixtures"
没带, 已带 = "rc281/军队页_亡灵王子没带战宠.png", "rc281/军队页_亡灵王子已带战宠.png"
选宠, 选后 = "rc281/军队页_选择战宠_三只空闲.png", "rc281/军队页_选择战宠_已配猫头鹰.png"
选英雄 = "rc279/军队页_英雄2of4_换上亡灵王子.png"


def _图(名):
    return cv2.resize(cv2.imread(str(夹具 / 名)), (800, 600), interpolation=cv2.INTER_AREA)


def test_空战宠格和空闲战宠():
    assert 出战英雄.空战宠格(_图(没带)) == [1]          # 灰色的升级中英雄不算
    assert 出战英雄.空战宠格(_图(已带)) == []
    assert 出战英雄.空战宠格(_图("coc_army_config_live_ui.png")) == []
    assert [x for x, _ in 出战英雄.空闲战宠(_图(选宠))] == [286, 348, 410]   # 第一只给了蛮王
    assert [x for x, _ in 出战英雄.空闲战宠(_图(选后))] == [348, 410]


def _任务(转移, 起始):
    引擎, 状态, 点击 = 安全OCR引擎(), {"页": 起始}, []

    def 点(x, y, **_k):
        点击.append((x, y))
        状态["页"] = 转移[(状态["页"], (x, y))]
        return True

    任务 = 编辑军队任务.__new__(编辑军队任务)
    任务.上下文 = NS(点击=点, 置脚本状态=Mock(), 获取OCR引擎=lambda: 引擎,
                op=NS(获取屏幕图像cv=lambda *_a, **_k: _图(状态["页"])))
    return 任务, 状态, 点击


def test_配战宠整条流程():
    任务, 状态, 点击 = _任务({
        (没带, (134, 300)): 选英雄, (选英雄, 出战英雄.战宠标签): 选宠,
        (选宠, (286, 302)): 选后, (选后, 关闭按钮): 已带,
    }, 没带)
    assert 任务._配空闲战宠() == 1 and 状态["页"] == 已带 and len(点击) == 4


def test_都带了就一下不点():
    任务, _, 点击 = _任务({}, 已带)
    assert 任务._配空闲战宠() == 0 and 点击 == []

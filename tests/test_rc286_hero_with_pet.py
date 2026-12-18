"""rc286：英雄带战宠后兵栏卡片左上角多了战宠小图标，仍要认成英雄（12/18 实机兵栏，其余画面已涂黑）。"""
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import pytest

from 任务流程.主世界打鱼.进攻 import 进攻任务
from 模块.检测.OCR识别器 import 安全OCR引擎
from 模块.检测.模板匹配器 import 模板匹配引擎

夹具 = Path(__file__).parent / "fixtures" / "rc286"
夹具288 = Path(__file__).parent / "fixtures" / "rc288"


def _清单(名):
    图, 引擎 = cv2.imread(str((夹具 if (夹具 / f"{名}.png").exists() else 夹具288) / f"{名}.png")), 安全OCR引擎()
    任务 = 进攻任务.__new__(进攻任务)
    任务.模板识别, 任务.ocr引擎 = 模板匹配引擎(), 引擎
    上下文 = NS(
        op=NS(获取屏幕图像cv=lambda *a, **_k: 图.copy() if a[2] - a[0] > 700 else 图[a[1]:a[3], a[0]:a[2]].copy()),
        设置=NS(是否自动配兵=False, 自动配兵玩法="资源优先"), 置脚本状态=lambda *_a, **_k: None,
        获取OCR引擎=lambda: 引擎,
    )
    return {项["槽位"]: (项["类别"], 项["名称"], 项["数量"]) for 项 in 任务.检查当前配兵(上下文)}


@pytest.mark.parametrize("名", ["兵栏_亡灵王子带战宠", "兵栏_亡灵王子没战宠"])
def test_两个英雄都认得出_别的格子不受影响(名):
    格 = _清单(名)
    assert 格[4] == ("英雄", "英雄_野蛮人之王", 1)
    assert 格[5] == ("英雄", "英雄_亡灵王子", 1)
    # 存档图是 JPEG，气球兵模板分数略低，只核对类别和数量（实机日志里名字一直认得出）
    assert (格[1][0], 格[1][2]) == (格[2][0], 格[2][2]) == ("兵种", 12)
    assert 格[3][0] == "攻城器械"
    assert 格[6][0] == 格[7][0] == "药水"


def test_后面的空格子不能认成第二个蛮王():
    """12/18 18:01 实机：第 9 格是虚线空框，背景暗，遮掉左上角后和蛮王模板刚好过线。

    结果反复在地上点了 27 秒「下蛮王」，真正的部队晚了半分钟才下。
    """
    格 = _清单("兵栏_后面是空格子")
    assert [名 for 类, 名, _ in 格.values() if 类 == "英雄"] == ["英雄_野蛮人之王", "英雄_亡灵王子"]
    assert set(格) <= set(range(1, 8))

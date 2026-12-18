from types import SimpleNamespace as NS
from unittest.mock import Mock
import numpy as np
from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务 as 任务


def 样例():
    t = 任务.__new__(任务)
    t.上下文 = NS(置脚本状态=Mock())
    t._最近建造菜单帧ROI = np.random.default_rng(5).integers(
        0, 255, (540, 215, 3), dtype=np.uint8
    )
    t.ocr引擎 = Mock(return_value=([([], "隐形法术", 0.99)], None))
    t._公共_点击建造菜单安全点 = Mock()
    t._收尾关闭残留面板 = Mock()
    return t


def test_低分重读且原结果不变():
    t = 样例()
    rows = [([650, 120], "隐形法木", 0.65)]
    hit = t._在当前菜单标签查找目标(
        ["隐形法术"],
        初始ocr=rows,
        排除集合=set(),
        允许兜底=False,
        跳过城墙=True,
        最大滑动次数=0,
    )
    assert hit == ("隐形法术", (650, 120))
    assert t.ocr引擎.call_count == 1 and rows[0][1] == "隐形法木"


def test_低分错误或宝石不授权():
    for 文 in ("隐形法术", "购买宝石"):
        t = 样例()
        t.ocr引擎.return_value = ([([], "狂暴法术", 0.99)], None)
        assert (
            t._在当前菜单标签查找目标(
                ["隐形法术"],
                初始ocr=[([650, 120], 文, 0.2)],
                排除集合=set(),
                允许兜底=False,
                跳过城墙=True,
                最大滑动次数=0,
            )
            is None
        )
        if 文 == "购买宝石":
            t.ocr引擎.assert_not_called()


def test_已知名称不重复识别():
    t = 样例()
    assert t._在当前菜单标签查找目标(
        ["飞龙"],
        初始ocr=[([650, 120], "飞龙", 0.98)],
        排除集合=set(),
        允许兜底=False,
        跳过城墙=True,
        最大滑动次数=0,
    )
    t.ocr引擎.assert_not_called()


def test_已学习图标仍须精确文字():
    from 模块.外观记忆 import 外观库, 图标
    import time

    t = 样例()
    t._外观库 = 外观库()
    now = time.time()
    for 秒 in [3, 1]:
        t._外观库.学习("隐形法术", 图标(t._最近建造菜单帧ROI, 120), now - 秒)

    def 找():
        return t._在当前菜单标签查找目标(
            ["隐形法术"],
            初始ocr=[([650, 120], "误读", 0.63)],
            排除集合=set(),
            允许兜底=False,
            跳过城墙=True,
            最大滑动次数=0,
        )

    assert 找() == ("隐形法术", (650, 120))
    t.ocr引擎.return_value = ([([], "狂暴法术", 0.99)], None)
    assert 找() is None
    t._公共_点击建造菜单安全点.assert_not_called()


def test_真实菜单像素复读不靠模拟引擎():
    import cv2
    from pathlib import Path
    from 模块.检测.OCR识别器 import 安全OCR引擎
    from 模块.菜单重读 import 局部重读

    t = 样例()
    t.ocr引擎 = 安全OCR引擎()
    图 = cv2.imread(
        str(Path(__file__).parent / "fixtures/rc241/军队升级页_实验室空闲.png")
    )
    t._最近建造菜单帧ROI = 图[:540, 585:]
    for y, 名 in [(431, "隐形法术"), (383, "瓦基丽武神"), (125, "弓箭手")]:
        行 = 局部重读(t, [([650, y], 名[:-1] + "木", 0.5)], [名])
        if 名 in ("隐形法术", "瓦基丽武神"):
            assert 行[0][1] == 名
        assert 行[0][1] in ("", 名)
    t._公共_点击建造菜单安全点.assert_not_called()

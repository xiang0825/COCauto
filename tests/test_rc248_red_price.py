"""rc248：买不起时别点确认（会弹宝石补足，宝石保护锁住整个托管）。

12/18 00:13 研究飞龙要 5,250,000 圣水、只有 498,939，确认钮上的红字价格
没被认出来，点了以后弹出宝石补足窗，托管停在待命 10 分钟。
"""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np

from 任务流程.建筑升级.升级安全识别 import 费用数字发红
from 任务流程.建筑升级.升级英雄 import 升级英雄任务
from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务
from tests.test_rc247_hero_new_confirm import 确认窗OCR, _任务 as _英雄任务

夹具 = os.path.join(
    os.path.dirname(__file__), "fixtures", "rc246", "大守护者升级确认窗.png"
)
现价框 = (514, 515, 584, 531)   # 「2 550 000」，800×600
原价框 = (515, 534, 585, 550)   # 划了红线的「5 100 000」


def _项列表(ocr):
    项们 = []
    for 框, 文, _ in ocr:
        xs = [p[0] for p in 框]
        ys = [p[1] for p in 框]
        项们.append((min(xs), min(ys), max(xs), max(ys),
                   sum(xs) / 4, sum(ys) / 4, 文.replace(" ", "")))
    return 项们


def _现价染红(图):
    """把现价数字（按钮里浅色笔画）染成实机红字价格的颜色。"""
    图 = 图.copy()
    x1, y1, x2, y2 = 现价框
    块 = 图[y1:y2, x1:x2]
    hsv = cv2.cvtColor(块, cv2.COLOR_BGR2HSV)
    笔画 = hsv[:, :, 2] >= 200
    块[笔画] = (40, 40, 235)
    return 图


class 现价红字测试(unittest.TestCase):
    def test_白字现价不算红_划线原价不看(self):
        图 = cv2.imread(夹具)
        hsv = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
        self.assertFalse(费用数字发红(hsv, _项列表(确认窗OCR), 497, 486, 625, 562))

    def test_红字现价算红(self):
        图 = _现价染红(cv2.imread(夹具))
        hsv = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
        self.assertTrue(费用数字发红(hsv, _项列表(确认窗OCR), 497, 486, 625, 562))

    def test_按钮里没有价格不拦(self):
        hsv = np.zeros((600, 800, 3), dtype=np.uint8)
        self.assertFalse(费用数字发红(hsv, [], 497, 486, 625, 562))

    def test_英雄确认窗红字价格不点(self):
        任务 = _英雄任务(允许升王=True)
        任务.上下文.op.获取屏幕图像cv = Mock(return_value=_现价染红(cv2.imread(夹具)))
        self.assertFalse(任务.执行())
        任务.上下文.点击已确认安全按钮.assert_not_called()
        任务.上下文.点击.assert_not_called()


def _框(cx, cy, 宽=40, 高=16):
    return [[cx - 宽 / 2, cy - 高 / 2], [cx + 宽 / 2, cy - 高 / 2],
            [cx + 宽 / 2, cy + 高 / 2], [cx - 宽 / 2, cy + 高 / 2]]


# 12/18 00:13 「军队升级」页（800×600）：飞龙价格红字 5 250 000，亡灵 23 750 黑油。
菜单OCR = [
    (_框(690, 14, 60), "军队升级", 0.99),
    (_框(640, 76, 30), "亡灵", 0.99),
    (_框(760, 92, 50), "23750", 0.99),
    (_框(640, 127, 30), "天使", 0.99),
    (_框(760, 140, 50), "450000", 0.99),
    (_框(640, 430, 30), "飞龙", 0.99),
    (_框(760, 443, 60), "5250000", 0.99),
]


def _研究任务(圣水, 黑油=260000):
    任务 = 主世界建造菜单研究任务.__new__(主世界建造菜单研究任务)
    数据库 = SimpleNamespace(获取最新完整状态=Mock(return_value=SimpleNamespace(
        状态数据={"家乡资源": {"金币": 2722265, "圣水": 圣水, "黑油": 黑油}}
    )))
    任务.上下文 = SimpleNamespace(数据库=数据库, 置脚本状态=Mock(), _最近存在合法消耗=False)
    任务._研究页 = 菜单OCR
    任务._公共_识别建造菜单 = Mock(return_value=菜单OCR)
    return 任务


class 研究先比价测试(unittest.TestCase):
    def test_圣水不够飞龙(self):
        说明 = _研究任务(圣水=498939)._余额不够("飞龙")
        self.assertIn("5,250,000", 说明)
        self.assertIn("498,939", 说明)

    def test_够就不拦(self):
        self.assertEqual(_研究任务(圣水=6000000)._余额不够("飞龙"), "")

    def test_黑油研究看黑油(self):
        self.assertEqual(_研究任务(圣水=0)._余额不够("亡灵"), "")
        self.assertIn("黑油", _研究任务(圣水=0, 黑油=1000)._余额不够("亡灵"))

    def test_读不到价格不拦(self):
        任务 = _研究任务(圣水=0)
        任务._研究页 = []
        任务._公共_识别建造菜单 = Mock(return_value=[])
        self.assertEqual(任务._余额不够("飞龙"), "")

    def test_计划第一项买不起就换下一项_不点买不起的(self):
        任务 = _研究任务(圣水=498939)
        任务._公共_打开建造菜单并切换标签 = Mock(return_value=(True, 菜单OCR))
        任务._查询实验室状态 = Mock(return_value=(1, 1))
        任务._收尾关闭残留面板 = Mock()
        任务._公共_点击建造菜单安全点 = Mock()
        任务._尝试提交目标升级 = Mock(return_value=(True, "费用=23750"))
        找 = []

        def 查找(队列, *, 初始ocr, 排除集合, **_):
            找.append(set(排除集合))
            for 名 in ("飞龙", "亡灵"):
                if 名 not in 排除集合:
                    return 名, (640, 76 if 名 == "亡灵" else 430)
            return None

        任务._在当前菜单标签查找目标 = 查找
        状态, 目标, _ = 任务.研究(["飞龙", "冰冻法术"])
        self.assertEqual((状态, 目标), ("已提交", "亡灵"))
        self.assertEqual(找, [set(), {"飞龙"}])
        任务._公共_点击建造菜单安全点.assert_called_once_with(任务.上下文, 640, 76, 延时=900)

    def test_全都买不起就关菜单返回资源不足(self):
        任务 = _研究任务(圣水=0, 黑油=0)
        任务._公共_打开建造菜单并切换标签 = Mock(return_value=(True, 菜单OCR))
        任务._查询实验室状态 = Mock(return_value=(1, 1))
        任务._收尾关闭残留面板 = Mock()
        任务._公共_点击建造菜单安全点 = Mock()

        def 查找(队列, *, 初始ocr, 排除集合, **_):
            for 名 in ("飞龙", "亡灵", "天使"):
                if 名 not in 排除集合:
                    return 名, (640, 100)
            return None

        任务._在当前菜单标签查找目标 = 查找
        状态, 目标, _ = 任务.研究(["飞龙"])
        self.assertEqual((状态, 目标), ("资源不足", "飞龙"))
        任务._公共_点击建造菜单安全点.assert_not_called()
        任务._收尾关闭残留面板.assert_called()


if __name__ == "__main__":
    unittest.main()

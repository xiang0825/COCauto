"""rc251：兵种卡片比对遮掉左下角等级角标；没有角标（没解锁）的卡不算。

模板是高等级号截的（法师 12 级、弓箭手 14 级），这台 16 本号法师 6 级、弓箭手
11 级，角标数字不一样，分数只有 0.81~0.82，过不了 0.85，配不出「巨人法师地面」
（12/18 01:19 实机）。夹具是 01:19 的实机帧（缩到 800×600）。
"""

import os
import unittest

import cv2
import numpy as np

from 任务流程.军队配置 import 编辑军队 as 编

目录 = os.path.join(os.path.dirname(__file__), "fixtures", "军队编辑")


def 读图(名):
    return cv2.imdecode(np.fromfile(os.path.join(目录, f"{名}.png"), np.uint8), cv2.IMREAD_COLOR)


def 认出(图):
    return {名 for 名 in 编.兵种人口 if 编.查找兵种卡片(图, 名)}


class 等级角标测试(unittest.TestCase):
    def test_低等级的法师弓箭手也认得出(self):
        self.assertEqual(
            认出(读图("16本_低级卡_灰")),
            {"野蛮人", "巨人", "炸弹人", "法师", "弓箭手", "哥布林", "气球兵"},
        )

    def test_没解锁的卡不算(self):
        找到 = 认出(读图("16本_含未解锁卡_灰"))
        self.assertTrue({"法师", "飞龙", "雷龙", "飞龙宝宝", "皮卡超人", "矿工"} <= 找到)
        self.assertFalse({"根蔓骑士", "雷霆泰坦", "龙骑士", "巨矛投手", "大雪怪"} & 找到)

    def test_满级金色角标不算没解锁(self):
        self.assertIn("戈仑冰人", 认出(读图("s2")))

    def test_平的灰块判成没角标(self):
        self.assertFalse(编._有等级角标(np.full((46, 52), 120, np.uint8)))
        卡 = np.full((46, 52), 120, np.uint8)
        卡[30:44, 2:20] = 30
        卡[33:41, 6:16] = 230
        self.assertTrue(编._有等级角标(卡))


if __name__ == "__main__":
    unittest.main()

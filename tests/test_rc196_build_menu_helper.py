"""2026-12-11 第 5 项实测发现的两个建造菜单问题。

1. 研究/战宠用裸的 ``建造菜单公共Mixin()`` 当菜单助手：没有 ``_提取建造菜单ROI``
   和 ``ocr引擎``，关闭菜单时抛异常被吞掉，菜单一直开着，下一个任务找不到主页。
2. 低清 OCR 把标题「建筑和英雄」读成「建明和英择」，全文兜底又在列表里的
   「战宠小屋」命中「战宠」，误认已在「英雄战宠」标签，跳过了切换。
"""
import unittest

import numpy as np

from 任务流程.建造菜单公共 import 建造菜单公共Mixin, 建造菜单助手


def _框(文本, x, y):
    return [[[x - 10, y - 5], [x + 10, y - 5], [x + 10, y + 5], [x - 10, y + 5]], 文本, 0.9]


class _假OCR:
    def __init__(self, 结果):
        self.结果 = 结果
        self.调用 = 0

    def __call__(self, 图像):
        self.调用 += 1
        return self.结果, None


class _宿主:
    def __init__(self, 引擎):
        self.ocr引擎 = 引擎


class _上下文:
    def __init__(self):
        self.消息 = []
        self.点击记录 = []
        self.op = self

    def 获取屏幕图像cv(self, *参数, **关键字):
        return np.zeros((600, 800, 3), dtype=np.uint8)

    def 置脚本状态(self, 消息):
        self.消息.append(消息)

    def 点击(self, x, y, **关键字):
        self.点击记录.append((x, y))
        return True

    def 识别点击画面(self, 强制=False):
        class 页面:
            页面 = "建造菜单展开"
        return 页面()


class 建造菜单助手测试(unittest.TestCase):
    def test_助手借用宿主OCR识别菜单(self):
        引擎 = _假OCR([_框("英雄战宠", 100, 20)])
        助手 = 建造菜单助手(_宿主(引擎))
        结果 = 助手._公共_识别建造菜单(_上下文())
        self.assertEqual(引擎.调用, 1)
        self.assertEqual(助手._识别建造菜单当前标签(结果), "英雄战宠")

    def test_助手能点关闭X关菜单(self):
        引擎 = _假OCR([_框("英雄战宠", 100, 20), _框("X", 202, 18)])
        助手 = 建造菜单助手(_宿主(引擎))
        上下文 = _上下文()
        助手._公共_关闭建造菜单(上下文, ESC说明="测试关闭")
        self.assertEqual(len(上下文.点击记录), 1)
        x, y = 上下文.点击记录[0]
        self.assertGreaterEqual(x, 740)
        self.assertLessEqual(y, 60)

    def test_裸Mixin关闭失败时写日志而不是静默(self):
        上下文 = _上下文()
        建造菜单公共Mixin()._公共_关闭建造菜单(上下文, ESC说明="测试关闭")
        self.assertEqual(上下文.点击记录, [])
        self.assertTrue(any(("识别建造菜单异常" in 消息 or "建造菜单OCR失败" in 消息) for 消息 in 上下文.消息))


class 标签识别测试(unittest.TestCase):
    识别 = staticmethod(建造菜单公共Mixin._识别建造菜单当前标签)

    def test_列表里的战宠小屋不算战宠标签(self):
        self.assertIsNone(self.识别([_框("战宠小屋", 650, 380)]))
        self.assertFalse(
            建造菜单公共Mixin._确认建造菜单目标标签([_框("战宠小屋", 650, 380)], "英雄战宠")
        )

    def test_读花的顶部标题按字重合容错(self):
        结果 = [_框("建明和英择", 690, 21), _框("战宠小屋", 650, 380)]
        self.assertEqual(self.识别(结果), "建筑和英雄")
        self.assertFalse(建造菜单公共Mixin._确认建造菜单目标标签(结果, "英雄战宠"))

    def test_顶部标题正常识别(self):
        for 标题 in ("建筑和英雄", "军队升级", "英雄装备", "英雄战宠"):
            self.assertEqual(self.识别([_框(标题, 690, 21)]), 标题)

    def test_全文兜底仍认完整标题(self):
        self.assertEqual(self.识别([_框("军队升级", 690, 200)]), "军队升级")


if __name__ == "__main__":
    unittest.main()

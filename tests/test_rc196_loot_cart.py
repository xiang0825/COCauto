"""主世界资源车收取（路线图第 7 项，2026-12-11 实机样本）。"""
import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from 任务流程.收集矿车 import 收集矿车任务
from 模块.画面几何 import 清除设备尺寸, 记录设备尺寸

样本目录 = Path(__file__).parent / "回放样本" / "16比9"


def _读(名称):
    图 = cv2.imdecode(np.fromfile(str(样本目录 / 名称), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert 图 is not None, 名称
    return 图


def _框(文本, x, y):
    return [[[x - 10, y - 5], [x + 10, y - 5], [x + 10, y + 5], [x - 10, y + 5]], 文本, 0.99]


class _假上下文:
    def __init__(self, 帧序列, 操作栏OCR序列):
        self.数据库 = None
        self.机器人标志 = "t"
        self.消息 = []
        self.点击记录 = []
        self.安全按钮记录 = []
        self.页面恢复失败 = False
        self._帧 = list(帧序列)
        self._OCR = list(操作栏OCR序列)
        self._当前 = None
        self.op = SimpleNamespace(获取屏幕图像cv=self._截图, _原始截图缓存=None)

    def _截图(self, *参数, **关键字):
        if self._帧:
            self._当前 = self._帧.pop(0)
        self.op._原始截图缓存 = self._当前
        return cv2.resize(self._当前, (800, 600))

    def 获取OCR引擎(self):
        def 引擎(图像):
            return (self._OCR.pop(0) if self._OCR else []), None
        return 引擎

    def 置脚本状态(self, 消息, *参数, **关键字):
        self.消息.append(消息)

    def 点击(self, x, y, **关键字):
        self.点击记录.append((x, y))
        return True

    def 点击已确认安全按钮(self, x, y, **关键字):
        self.安全按钮记录.append((x, y))
        return True


class 资源车测试(unittest.TestCase):
    def setUp(self):
        记录设备尺寸(1280, 720)
        收集矿车任务._标签模板缓存 = None

    def tearDown(self):
        清除设备尺寸()

    def test_主页样本找到收集标签且车体点不在HUD(self):
        任务 = 收集矿车任务(SimpleNamespace(数据库=None, 机器人标志="t", 置脚本状态=print))
        标签 = 任务.查找收集标签(_读("loot_cart_home_20261211.jpg"))
        self.assertEqual(len(标签), 1)
        x, y = 标签[0]
        self.assertTrue(abs(x - 122) <= 3 and abs(y - 177) <= 3, 标签)
        self.assertEqual(任务.车体点击点(x, y), (x, y + 28))

    def test_选中样本底部收集按钮不算地图标签(self):
        任务 = 收集矿车任务(SimpleNamespace(数据库=None, 机器人标志="t", 置脚本状态=print))
        self.assertEqual(任务.查找收集标签(_读("loot_cart_selected_20261211.jpg")), [])

    def test_其它页面无误报(self):
        任务 = 收集矿车任务(SimpleNamespace(数据库=None, 机器人标志="t", 置脚本状态=print))
        for 名称 in (
            "battle_mode_menu_grey_ranked_20261211.jpg",
            "snack_box_open_20261211.jpg",
            "battle_reward_choice_20261210_183504.jpg",
        ):
            图 = _读(名称)
            if 图.shape[:2] != (720, 1280):
                图 = cv2.resize(图, (1280, 720))
            self.assertEqual(任务.查找收集标签(图), [], 名称)

    def _流程(self, 收集后OCR):
        主页 = _读("loot_cart_home_20261211.jpg")
        选中 = _读("loot_cart_selected_20261211.jpg")
        # 操作栏 OCR 坐标是裁剪区域内的像素坐标：标题在上、按钮在下。
        操作栏 = [_框("资源车", 240, 60), _框("收集", 240, 180)]
        上下文 = _假上下文([主页, 选中, 主页], [操作栏, 收集后OCR])
        任务 = 收集矿车任务(上下文)
        return 任务, 上下文, 任务.执行()

    def test_确认标题后才点收集并复核消失(self):
        任务, 上下文, 结果 = self._流程([])
        self.assertTrue(结果)
        self.assertEqual(任务.结果, "已收取")
        self.assertEqual(len(上下文.点击记录), 1)
        self.assertEqual(len(上下文.安全按钮记录), 1)
        bx, by = 上下文.安全按钮记录[0]
        self.assertTrue(350 <= bx <= 450 and by > 440, (bx, by))

    def test_未读到资源车标题不点按钮并冷却(self):
        主页 = _读("loot_cart_home_20261211.jpg")
        上下文 = _假上下文([主页, 主页, 主页], [[_框("信息", 240, 180)]])
        上下文.识别点击画面 = None
        任务 = 收集矿车任务(上下文)
        任务._取消选中 = lambda: True
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "未确认")
        self.assertEqual(上下文.安全按钮记录, [])
        self.assertGreater(getattr(上下文, "_资源车冷却截止", 0.0), 0.0)
        self.assertEqual(收集矿车任务(上下文).执行(), True)  # 冷却中不再点

    def test_收集后仍是资源车则冷却(self):
        主页 = _读("loot_cart_home_20261211.jpg")
        选中 = _读("loot_cart_selected_20261211.jpg")
        操作栏 = [_框("资源车", 240, 60), _框("收集", 240, 180)]
        上下文 = _假上下文([主页, 选中, 选中], [操作栏, 操作栏])
        任务 = 收集矿车任务(上下文)
        任务._取消选中 = lambda: True
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "未收完")
        self.assertGreater(getattr(上下文, "_资源车冷却截止", 0.0), 0.0)


if __name__ == "__main__":
    unittest.main()

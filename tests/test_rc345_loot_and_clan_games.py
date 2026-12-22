"""rc345：敌方资源换截法重读；部落竞赛从高分点起、「共获取」也认得。"""
import unittest
from types import SimpleNamespace

import cv2
import numpy as np

from tests.test_clan_games import 构造任务, 模拟游戏, 配置
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 任务流程.活动.部落竞赛 import 任务候选, 文字项, 识别任务类型, 识别卡片和积分, 识别卡片位置


class 假引擎:
    """整栏给一种读数，放大后的单行按「检测／不检测」各给一种。"""

    def __init__(self, 整栏, 放大, 裁高):
        self.整栏, self.放大, self.裁高, self.次数 = 整栏, 放大, 裁高, 0

    def __call__(self, 图, use_det=True, use_cls=True):
        self.次数 += 1
        if use_cls:
            框 = [[[30, y], [100, y], [100, y + 16], [30, y + 16]] for y in (10, 45, 85)]
            return [[框[i], 文, 0.9] for i, 文 in enumerate(self.整栏)], 0
        if not use_det:
            return [[self.裁高, 0.9]], 0
        return [[[[0, 0], [9, 0], [9, 9], [0, 9]], self.放大, 0.9]], 0


def 画资源(行们):
    """黑底白块代替数字：每位一块，每三位空一格。"""
    图 = np.zeros((123, 137, 3), np.uint8)
    for (文, 顶) in zip(行们, (10, 45, 85)):
        x = 30
        for 组 in 文.split():
            for _ in 组:
                cv2.rectangle(图, (x, 顶), (x + 3, 顶 + 12), (255, 255, 255), -1)
                x += 6
            x += 4
    return 图


class 换截法重读测试(unittest.TestCase):
    def 读(self, 画, 整栏, 放大, 裁高):
        任务 = object.__new__(搜索目标敌人任务)
        任务.ocr引擎 = 假引擎(整栏, 放大, 裁高)
        self.日志 = []
        self.引擎 = 任务.ocr引擎
        上下文 = SimpleNamespace(置脚本状态=lambda 文, **_: self.日志.append(文))
        return 任务._读取单帧资源与位数校验(上下文, 画资源(画))

    def test_吞掉开头的1能补回来(self):
        值, 校验 = self.读(("594 304", "1 377 616", "6 418"), ("594304", "377616", "6418"), "1 377 616", "1377616")
        self.assertEqual(值, (594304, 1377616, 6418))
        self.assertNotIn(False, 校验)
        self.assertTrue(any("377,616 → 1,377,616" in 条 for 条 in self.日志), self.日志)

    def test_是核对数错位数时照原读数用(self):
        # 画面上粘成 4 块，读数其实是对的
        值, 校验 = self.读(("594 304", "1 218", "6 418"), ("594304", "324218", "6418"), "324 218", "324218")
        self.assertEqual(值[1], 324218)
        self.assertIs(校验[1], True)
        self.assertFalse(self.日志)

    def test_两种截法不一样就还是不信(self):
        值, 校验 = self.读(("594 304", "1 377 616", "6 418"), ("594304", "377616", "6418"), "1 377 616", "137616")
        self.assertEqual(值[1], 377616)
        self.assertIs(校验[1], False)

    def test_位数都对时不多读(self):
        self.读(("594 304", "377 616", "6 418"), ("594304", "377616", "6418"), "1", "1")
        self.assertEqual(self.引擎.次数, 1)


class 竞赛扫描测试(unittest.TestCase):
    def test_共获取也算掠夺(self):
        for 物, 类 in (("圣水", "掠夺圣水"), ("金币", "掠夺金币"), ("暗黑重油", "掠夺黑油")):
            self.assertEqual(识别任务类型(f"斩获{物}在联机模式中共获取800000{物}。", 配置), 类)
        # 夜世界、不是打仗拿到的都不算
        self.assertIsNone(识别任务类型("在建筑大师基地战斗中共获取800000圣水。", 配置))
        self.assertIsNone(识别任务类型("从商店获取800000圣水。", 配置))

    def test_卡面积分和位置一起给(self):
        项 = [文字项("300", (336, 215, 376, 245)), 文字项("600", (433, 215, 473, 245))]
        self.assertEqual([分 for _, 分 in 识别卡片和积分(项, 配置)], [300, 600])
        self.assertEqual(识别卡片位置(项, 配置), [位 for 位, _ in 识别卡片和积分(项, 配置)])

    def 扫(self, 卡们, 读):
        """卡们：[[(x, 分), ...], ...] 每页一行；读(位置, 分) 返回候选字段。"""
        任务, _, 日志, _, _ = 构造任务(模拟游戏())
        任务._截止 = 9999.0
        任务._配置 = dict(任务.配置)
        任务._配置["面板"] = dict(任务.配置["面板"], 页=[{"卡片": []} for _ in 卡们])
        任务._切换到页 = lambda 前, 后: setattr(任务, "_当前页", 后) or 后
        任务._截图 = lambda: np.full((600, 800, 3), (30, 170, 60 + 90 * getattr(任务, "_当前页", 0)), np.uint8)
        任务._OCR = lambda _图, _区=None: [
            文字项(str(分), (x - 5, 215, x + 35, 245)) for x, 分 in 卡们[getattr(任务, "_当前页", 0)]]
        任务._关闭详情 = lambda: None
        点开 = []

        def 读详情(页, 位置):
            分 = dict(卡们[页])[位置[0]]
            点开.append((页, 分))
            return 任务候选(页=页, 位置=位置, 文本=f"{页}{位置}", **读(页, 分))

        任务._读取详情 = 读详情
        return 点开, 任务._扫描任务卡(), 日志

    def test_做完一单先等卡片挪好再看(self):
        任务, _, 日志, _, 时间 = 构造任务(模拟游戏())
        任务._截止 = 9999.0
        扫描时 = []
        任务._扫描任务卡 = lambda: 扫描时.append(时间["t"]) or []
        面板 = {"图像": np.zeros((600, 800, 3), np.uint8), "文字": [文字项("300/300", (320, 223, 362, 241))]}
        起 = 时间["t"]
        任务._处理面板(面板)
        self.assertTrue(any("300/300 已完成" in 条 for 条 in 日志), 日志)
        self.assertGreaterEqual(扫描时[0] - 起, 2.0)

    def test_从高分点起找到能接的就不点更低的(self):
        能接 = dict(类型="掠夺金币", 积分=600, 开始点=(1, 1))
        点开, 候选, 日志 = self.扫(
            [[(341, 150), (438, 600), (535, 800), (632, 300)], [(341, 300), (438, 800), (535, 600)]],
            lambda 页, 分: 能接 if 分 == 600 else dict(类型=None, 积分=分))
        self.assertEqual(点开, [(0, 800), (0, 600), (1, 800), (1, 600)])
        self.assertEqual(len(候选), 4)
        self.assertTrue(any("另外 3 张分数更低" in 条 for 条 in 日志), 日志)

    def test_翻回中间那页先滑到最顶(self):
        任务, *_ = 构造任务(模拟游戏())
        任务._截止 = 9999.0
        # 真面板：内容只比一屏多 400，往下两次就到底；往回滑也只走一屏
        顶 = [400]
        任务._滑动 = lambda 滑: 顶.__setitem__(0, max(0, min(400, 顶[0] + 滑[1] - 滑[3])))
        任务._切换到页(2, 1)
        self.assertEqual(顶[0], 290)

    def test_点之前按分数重新对准那张卡(self):
        任务, *_ = 构造任务(模拟游戏())
        任务._OCR = lambda _图, _区=None: [
            文字项("600", (433, 300, 473, 330)), 文字项("300", (433, 215, 473, 245)),
            文字项("600", (530, 215, 570, 245)), 文字项("600", (433, 440, 473, 465))]
        目标 = 任务候选(页=1, 位置=(438, 177), 类型="拆毁建筑", 积分=600, 卡面分=600)
        self.assertEqual(任务._对准卡(目标), (438, 250))
        目标.卡面分 = 800      # 画面里没有就用原来的位置
        self.assertEqual(任务._对准卡(目标), (438, 177))
        目标.卡面分 = None
        self.assertEqual(任务._对准卡(目标), (438, 177))

    def test_高分的不能接就继续往下点(self):
        点开, _, _ = self.扫(
            [[(341, 150), (438, 600), (535, 800)]],
            lambda 页, 分: dict(类型="掠夺金币", 积分=分, 开始点=(1, 1), 禁点原因="宝石" if 分 > 200 else None))
        self.assertEqual([分 for _, 分 in 点开], [800, 600, 150])

    def test_详情没读到积分就用卡面的(self):
        _, 候选, _ = self.扫([[(341, 600), (438, 300)]], lambda 页, 分: dict(类型="掠夺金币", 积分=None, 开始点=(1, 1)))
        self.assertEqual([项.积分 for 项 in 候选], [600])


if __name__ == "__main__":
    unittest.main()

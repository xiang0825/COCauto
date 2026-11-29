"""rc171：主世界下兵——反馈误判、外扩落点与主力集中。

rc170 实机（7 场 1 次 1 星、其余 0 星）：
- 第4场日志记录英雄/攻城/雷龙“确认下兵”，结算页却只损耗了闪电法术：
  兵栏槽位按 64px 固定格裁剪，BlueStacks 卡距约 60px，卡缝与卡牌下沿露出
  战场，闪电爆炸/烟雾让像素变化被当成“兵栏变化”。
- 第2场“复用已确认落点连点10次……实测消耗1/11个，兵栏仍剩11个”：首个
  单位其实没有落地，但旧逻辑仍按消耗1个计算并把该点缓存为已验证落点。
- 边界外 18px 的候选点全部在红区被拒；只有离边界 30px 以上的屏幕边缘点
  （777,318 / 773,320）被接受。
- 第4场资源模式“分散探索”覆盖 4 个方向，主力被摊薄。
"""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np

from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标, 取进攻方向

样本 = Path(__file__).resolve().parent / "fixtures" / "enemy_loot_search_rc170.png"


def _边界上下文(**额外):
    上下文 = SimpleNamespace(
        _部署区域已初始化=True,
        _部署红色掩码=None,
        本场可下兵区域={
            "边界顶点": [(394, 20), (745, 293), (405, 549), (68, 278)],
            "边界带宽": 58.0,
        },
    )
    for 键, 值 in 额外.items():
        setattr(上下文, 键, 值)
    return 上下文


class 下兵反馈测试(unittest.TestCase):
    def setUp(self):
        画面 = cv2.imread(str(样本))
        self.assertIsNotNone(画面)
        # 第3格固定格 (184,493)-(240,594)：实机弓箭手卡右侧露出约 6px 战场。
        self.槽位 = 画面[493:594, 184:240].copy()
        self.任务 = 进攻任务.__new__(进攻任务)

    def _战场变化(self, 图像):
        结果 = 图像.copy()
        结果[:, 50:] = 255 - 结果[:, 50:]      # 卡缝里的战场闪烁
        结果[-6:, :] = 255 - 结果[-6:, :]      # 卡牌下沿露出的战场
        return 结果

    def test_卡缝和下沿的战场变化不算下兵成功(self):
        后图 = self._战场变化(self.槽位)
        for 类别 in ("兵种", "英雄", "攻城器械"):
            with self.subTest(类别=类别):
                self.任务._识别槽位文本 = Mock(return_value="")
                self.assertFalse(
                    self.任务.判断下兵反馈(self.槽位, 后图, {"类别": 类别})
                )

    def test_卡牌数量标签变化仍判定成功(self):
        后图 = self.槽位.copy()
        后图[4:20, 26:46] = 255 - 后图[4:20, 26:46]   # x2 → x1 的数字区域
        self.assertTrue(self.任务.判断下兵反馈(self.槽位, 后图, {"类别": "兵种"}))
        self.assertTrue(self.任务.判断下兵反馈(self.槽位, 后图, {"类别": "英雄"}))


class 误确认撤销测试(unittest.TestCase):
    def _执行(self, 批次后数量):
        任务 = 进攻任务.__new__(进攻任务)
        日志 = []
        上下文 = SimpleNamespace(
            设置=SimpleNamespace(是否启用高速下兵=True, 下兵间隔毫秒=25),
            当前兵栏清单=[
                {"槽位": 1, "类别": "兵种", "数量": 11,
                 "区域": (56, 493, 112, 594), "名称": "兵种_雷龙"}
            ],
            点击=lambda *_参数, **_关键字: True,
            置脚本状态=日志.append,
            脚本延时=lambda _毫秒: None,
            鼠标=SimpleNamespace(),
            op=SimpleNamespace(
                获取屏幕图像cv=lambda *_区域: np.full((30, 30, 3), (0, 80, 200), np.uint8)
            ),
            _本场已确认下兵点={},
            _本场全局已确认下兵点={},
        )
        任务.准备可下兵区域 = lambda *_参数, **_关键字: None
        任务.生成可下兵候选点 = lambda *_参数: [(22, 248), (40, 250)]
        任务.生成外扩下兵候选点 = lambda *_参数: []
        任务.记录可下兵点标记 = lambda *_参数: None
        任务.刷新选中兵种后的下兵边界 = lambda *_参数: setattr(
            上下文, "_部署边界已刷新", True
        )
        任务.复核兵栏槽位选择 = lambda *_参数: True
        任务.战斗是否仍在进行 = lambda *_参数: True
        任务.是否为灰色图片 = lambda *_参数: False

        尝试 = []

        def 尝试下兵(上下文_, 项, 目标, 候选, *_参数, **_关键字):
            # 模拟旧反馈：首个点被“确认”，并像真实实现一样写入缓存。
            点 = (22, 248)
            if (1, 22, 248) in getattr(上下文_, "_本场被拒绝下兵点", set()):
                尝试.append(None)
                return False, None
            尝试.append(点)
            上下文_._本场全局已确认下兵点[任务._兵栏缓存键(项)] = 点
            return True, 点

        任务.尝试下兵至可用位置 = 尝试下兵
        任务.执行高速下兵批次 = lambda *_参数, **_关键字: 10
        if isinstance(批次后数量, list):
            读数 = list(批次后数量)
            任务.读取槽位显示兵量 = Mock(side_effect=lambda *_a, **_k: 读数.pop(0) if 读数 else 0)
        else:
            任务.读取槽位显示兵量 = Mock(return_value=批次后数量)
        self.任务 = 任务
        任务.执行下兵流程(上下文, [{"中心坐标": 坐标(14, 257)}])
        return 上下文, 日志, 尝试

    def test_批次后兵栏数量不变时撤销误确认落点(self):
        上下文, 日志, 尝试 = self._执行(11)
        self.assertEqual(上下文._本场已确认投放数量, 0)
        self.assertEqual(上下文._本场已确认投放方向集合, set())
        self.assertNotIn("1:兵种", 上下文._本场全局已确认下兵点)
        self.assertIn((22, 248), 上下文._本场全局被拒绝下兵点)
        self.assertTrue(any("首次反馈为误判" in 项 for 项 in 日志))
        # 撤销后不再复用该点；目标无其他可用点时停止，不死循环。
        self.assertEqual(尝试[0], (22, 248))
        self.assertIn(None, 尝试)

    def test_兵栏数字刷新延迟时复读一次不误撤销(self):
        # 120ms 首读仍是 11（动画未刷新），复读得到 1：照常累计，不撤销。
        上下文, 日志, 尝试 = self._执行([11, 1, 0])
        self.assertFalse(any("首次反馈为误判" in 项 for 项 in 日志))
        self.assertGreaterEqual(上下文._本场已确认投放数量, 10)
        self.assertNotIn((22, 248), getattr(上下文, "_本场全局被拒绝下兵点", set()))

    def test_数量不变时先复读再撤销(self):
        上下文, 日志, _ = self._执行(11)
        # 每次撤销前都复读过一次（首读 + 复读）。
        self.assertGreaterEqual(self.任务.读取槽位显示兵量.call_count, 2)
        self.assertTrue(any("首次反馈为误判" in 项 for 项 in 日志))

    def test_批次确有消耗时照常累计(self):
        上下文, 日志, _ = self._执行(0)
        self.assertEqual(上下文._本场已确认投放数量, 11)
        self.assertFalse(any("首次反馈为误判" in 项 for 项 in 日志))


class 外扩落点测试(unittest.TestCase):
    def test_外扩候选在原候选外侧且避开按钮禁区(self):
        任务 = 进攻任务.__new__(进攻任务)
        上下文 = _边界上下文()
        for 目标 in (坐标(675, 220), 坐标(14, 257), 坐标(586, 435), 坐标(445, 40)):
            with self.subTest(目标=目标):
                外扩 = 任务.生成外扩下兵候选点(上下文, 目标)
                self.assertTrue(外扩)
                for x, y in 外扩:
                    self.assertTrue(20 <= x <= 780 and 20 <= y <= 490)
                    self.assertFalse(0 <= x <= 125 and 410 <= y <= 480)
                    self.assertFalse(650 <= x <= 800 and 380 <= y <= 480)
                    多边形 = np.array([(394, 20), (745, 293), (405, 549), (68, 278)], np.int32)
                    self.assertLess(cv2.pointPolygonTest(多边形, (x, y), True), -30)

    def test_右上目标外扩点靠近实机被接受的边缘落点(self):
        任务 = 进攻任务.__new__(进攻任务)
        外扩 = 任务.生成外扩下兵候选点(_边界上下文(), 坐标(675, 220))
        # rc170 第1、3场被接受：777,318 / 773,320（右顶点外侧屏幕边缘）。
        self.assertTrue(any(x >= 700 for x, _ in 外扩))
        self.assertTrue(any(np.hypot(x - 777, y - 318) <= 30 for x, y in 外扩))

    def test_下一个按钮区域永不作为下兵点(self):
        任务 = 进攻任务.__new__(进攻任务)
        上下文 = _边界上下文()
        for 点 in ((700, 420), (760, 400), (660, 470)):
            self.assertFalse(任务.下兵点是否位于可下兵区域(上下文, 点))
            self.assertFalse(任务.下兵点是否位于可下兵区域(上下文, 点, 允许外扩=True))

    def test_局部候选全被拒后尝试外扩并在本场优先外扩(self):
        任务 = 进攻任务.__new__(进攻任务)
        点击记录 = []
        日志 = []
        接受点 = (770, 300)
        上下文 = _边界上下文(
            点击=lambda x, y, **_参数: 点击记录.append((x, y)),
            脚本延时=lambda _毫秒: None,
            置脚本状态=日志.append,
        )
        任务.战斗是否仍在进行 = Mock(return_value=True)
        任务.下兵点是否位于可下兵区域 = Mock(return_value=True)
        任务.读取兵栏槽位图像 = lambda *_参数: object()
        任务.判断下兵反馈 = Mock(
            side_effect=lambda *_参数: bool(点击记录) and 点击记录[-1] == 接受点
        )
        兵栏项 = {"槽位": 1, "名称": "兵种_雷龙", "类别": "法术", "区域": (0, 0, 1, 1)}
        局部 = [(675, 220), (655, 204)]
        结果 = 任务.尝试下兵至可用位置(
            上下文, 兵栏项, 坐标(640, 230), 局部, 5,
            外扩候选点列表=[(720, 260), 接受点],
        )
        self.assertEqual(结果, (True, 接受点))
        self.assertEqual(点击记录, [*局部, (720, 260), 接受点])
        self.assertTrue(上下文._本场外扩落点有效)

        # 下一个目标：外扩点前置，不再先打一遍红区局部点。
        点击记录.clear()
        任务.尝试下兵至可用位置(
            上下文, {**兵栏项, "槽位": 2}, 坐标(600, 160), [(560, 140)], 5,
            外扩候选点列表=[接受点],
        )
        self.assertEqual(点击记录[0], 接受点)


    def test_八个局部候选时外扩点不被常规尝试上限截掉(self):
        任务 = 进攻任务.__new__(进攻任务)
        点击记录 = []
        上下文 = _边界上下文(
            点击=lambda x, y, **_参数: 点击记录.append((x, y)),
            脚本延时=lambda _毫秒: None,
            置脚本状态=lambda *_参数: None,
        )
        任务.战斗是否仍在进行 = Mock(return_value=True)
        任务.下兵点是否位于可下兵区域 = Mock(return_value=True)
        任务.读取兵栏槽位图像 = lambda *_参数: object()
        任务.判断下兵反馈 = Mock(return_value=False)
        局部 = [(100 + 60 * 序号, 100) for 序号 in range(8)]
        外扩 = [(700, 150), (720, 140)]
        任务.尝试下兵至可用位置(
            上下文, {"槽位": 1, "类别": "法术", "区域": (0, 0, 1, 1)},
            坐标(300, 200), 局部, 5, 外扩候选点列表=外扩,
        )
        self.assertEqual(点击记录[-2:], 外扩)
        self.assertEqual(len(点击记录), 任务.实际下兵位置尝试上限 + len(外扩))


class 主力集中测试(unittest.TestCase):
    def test_高速批次只铺在已验证落点同方向附近(self):
        任务 = 进攻任务.__new__(进攻任务)
        上下文 = SimpleNamespace(本场可下兵区域={"颜色边界可见": True})
        当前点 = (773, 320)
        候选缓存 = [
            [(773, 320), (760, 305)],        # 同方向、近
            [(130, 346), (149, 362)],        # 另一侧：不得混入主力批次
            [(745, 330)],                    # 同方向、近
        ]
        点位 = 任务.生成高速分散下兵点(上下文, {"槽位": 1}, 0, 10, 3, 候选缓存, 当前点)
        self.assertTrue(点位)
        主力方向 = 取进攻方向(坐标(*当前点))
        for x, y in 点位:
            self.assertEqual(取进攻方向(坐标(x, y)), 主力方向)
            self.assertLessEqual(np.hypot(x - 当前点[0], y - 当前点[1]), 90)

    def test_附近没有其他落点时集中在已验证落点(self):
        任务 = 进攻任务.__new__(进攻任务)
        上下文 = SimpleNamespace(本场可下兵区域={"颜色边界可见": True})
        点位 = 任务.生成高速分散下兵点(
            上下文, {"槽位": 1}, 0, 5, 2, [[(773, 320)], [(130, 346)]], (773, 320)
        )
        self.assertEqual(点位, [(773, 320)] * 5)

    def test_资源模式分散探索最多两个方向(self):
        class 数据库:
            def 获取最新完整状态(self, _标志):
                return SimpleNamespace(状态数据={"战斗学习": {
                    "近期": [], "下一场建议": "分散探索"}})

        上下文 = SimpleNamespace(
            数据库=数据库(),
            机器人标志="测试",
            设置=SimpleNamespace(是否自动配兵=False, 自动配兵玩法="资源优先", 战利品优先级="均衡"),
            当前兵栏清单=[],
            置脚本状态=Mock(),
        )
        任务 = 进攻任务.__new__(进攻任务)
        # rc170 第4场：四个方向各有边缘资源。
        目标列表 = [
            {"类别名称": "圣水瓶", "中心坐标": 坐标(569, 419), "靠近边缘": True, "置信度": 0.9},
            {"类别名称": "金库", "中心坐标": 坐标(647, 227), "靠近边缘": True, "置信度": 0.9},
            {"类别名称": "圣水瓶", "中心坐标": 坐标(122, 297), "靠近边缘": True, "置信度": 0.9},
            {"类别名称": "金库", "中心坐标": 坐标(124, 223), "靠近边缘": True, "置信度": 0.9},
        ]
        结果 = 任务.选择集中进攻目标(上下文, 目标列表)
        方向 = {取进攻方向(目标["中心坐标"]) for 目标 in 结果}
        self.assertLessEqual(len(方向), 2)
        self.assertLessEqual(len(上下文.本场进攻方向), 2)


if __name__ == "__main__":
    unittest.main()

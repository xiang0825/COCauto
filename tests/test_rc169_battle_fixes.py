"""rc169 现场回归：结算后强战斗帧复核、战斗模式主页识别、夜世界批量下兵与学习。"""
import pathlib
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.夜世界打鱼.下兵 import 下兵
from 任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗 import 等待回营或第二次战斗
from 任务流程.主世界打鱼.战斗学习规则 import 战斗记录可用于策略学习
from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器, 页面识别结果


def _页面(名称, 世界=None, 可信度=0.0, 依据=()):
    return 页面识别结果(页面=名称, 世界=世界, 可信度=可信度, 依据=tuple(依据))


def _倒计时帧(文字: str):
    图像 = np.zeros((600, 800, 3), dtype=np.uint8)
    cv2.putText(
        图像, 文字, (340, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (255, 255, 255), 4
    )
    return 图像


def _弱战斗帧():
    return _页面("战斗中", 可信度=0.96, 依据=("放弃按钮0.51", "战斗倒计时0.96"))


def _强战斗帧():
    return _页面("战斗中", 可信度=0.96, 依据=("红色放弃按钮0.93", "战斗倒计时0.96"))


def _结算后上下文():
    上下文 = 任务上下文.__new__(任务上下文)
    上下文.置脚本状态 = Mock()
    上下文._重置结算后战斗复核状态()
    上下文._本场结算视觉时间 = time.monotonic()
    上下文._战斗结束已确认 = True
    return 上下文


class 结算后强战斗帧复核测试(unittest.TestCase):
    def test_未见结算页时单帧战斗即可放行(self):
        上下文 = 任务上下文.__new__(任务上下文)
        上下文.置脚本状态 = Mock()
        上下文._重置结算后战斗复核状态()
        self.assertTrue(上下文._结算后战斗输入可放行(_弱战斗帧()))

    def test_结算后放弃按钮不足即使倒计时误报也阻止输入(self):
        """rc169 02:13：结算页上倒计时误报 0.96、放弃按钮 0.51。"""
        上下文 = _结算后上下文()
        for 文字 in ("0:35", "0:34", "0:33"):
            上下文._点击识别截图 = _倒计时帧(文字)
            self.assertFalse(上下文._结算后战斗输入可放行(_弱战斗帧()))
        self.assertTrue(上下文._战斗结束已确认)

    def test_结算后需要连续两帧强战斗且倒计时变化(self):
        上下文 = _结算后上下文()
        上下文._点击识别截图 = _倒计时帧("0:35")
        self.assertFalse(上下文._结算后战斗输入可放行(_强战斗帧()))
        # 同一秒内的第二帧：倒计时未变化，继续等待。
        self.assertFalse(上下文._结算后战斗输入可放行(_强战斗帧()))
        上下文._点击识别截图 = _倒计时帧("0:34")
        self.assertTrue(上下文._结算后战斗输入可放行(_强战斗帧()))
        self.assertFalse(上下文._战斗结束已确认)
        self.assertEqual(上下文._本场结算视觉时间, 0.0)

    def test_强帧之间夹一帧非战斗则重新计数(self):
        上下文 = _结算后上下文()
        上下文._点击识别截图 = _倒计时帧("0:35")
        self.assertFalse(上下文._结算后战斗输入可放行(_强战斗帧()))
        self.assertFalse(上下文._结算后战斗输入可放行(_页面("战斗过渡")))
        上下文._点击识别截图 = _倒计时帧("0:34")
        self.assertFalse(上下文._结算后战斗输入可放行(_强战斗帧()))
        上下文._点击识别截图 = _倒计时帧("0:33")
        self.assertTrue(上下文._结算后战斗输入可放行(_强战斗帧()))

    def _护栏上下文(self, 页面序列):
        上下文 = _结算后上下文()
        上下文._战斗中 = True
        上下文._最近结算视觉时间 = 0.0
        上下文._点击识别截图 = _倒计时帧("0:35")
        上下文.识别点击画面 = Mock(side_effect=页面序列)
        上下文.脚本延时 = Mock()
        上下文.停止事件 = threading.Event()
        return 上下文

    def test_战斗护栏结算后弱战斗帧阻止下兵(self):
        上下文 = self._护栏上下文([_弱战斗帧()])
        self.assertTrue(上下文.检查宝石商店危险页面())

    def test_战斗护栏结算候选复核为弱战斗帧仍阻止(self):
        上下文 = self._护栏上下文([
            _页面("战斗结算", 可信度=0.94), _弱战斗帧(),
        ])
        self.assertTrue(上下文.检查宝石商店危险页面())
        self.assertTrue(上下文._战斗结束已确认)

    def test_战斗护栏识别到主页阻断输入但不置粘性结算锁(self):
        上下文 = self._护栏上下文([_页面("夜世界主页", "夜世界", 0.74)])
        上下文._本场结算视觉时间 = 0.0
        上下文._战斗结束已确认 = False
        self.assertTrue(上下文.检查宝石商店危险页面())
        self.assertFalse(上下文._战斗结束已确认)


class 结算后回营区禁点测试(unittest.TestCase):
    def _上下文(self):
        上下文 = 任务上下文.__new__(任务上下文)
        上下文.停止事件 = threading.Event()
        上下文.置脚本状态 = Mock()
        上下文.脚本延时 = Mock()
        上下文.检查宝石商店危险页面 = Mock(return_value=False)
        上下文._最近点击页面结果 = _页面("战斗中", 可信度=0.96)
        上下文._战斗中 = True
        上下文._战斗点击后检查时间 = time.monotonic()
        上下文.鼠标 = Mock()
        上下文.鼠标.左键点击.return_value = True
        return 上下文

    def test_结算页出现3秒内禁止点回营按钮区域(self):
        上下文 = self._上下文()
        上下文._最近结算页时间 = time.monotonic()
        self.assertFalse(上下文.点击(402, 520, 是否精确点击=True))
        上下文.鼠标.左键点击.assert_not_called()
        # 回营区域外的边缘下兵点不受影响。
        self.assertTrue(上下文.点击(45, 250, 是否精确点击=True))

    def test_超过3秒或非战斗时不禁点(self):
        上下文 = self._上下文()
        上下文._最近结算页时间 = time.monotonic() - 3.5
        self.assertTrue(上下文.点击(402, 520, 是否精确点击=True))
        上下文._最近结算页时间 = time.monotonic()
        上下文._战斗中 = False
        self.assertTrue(上下文.点击(400, 508, 是否精确点击=True))


class 战斗模式主页识别测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        根目录 = pathlib.Path(__file__).resolve().parents[1]
        cls.识别器 = 页面识别器(模板匹配引擎(图片库路径=根目录 / "img"))

    def _识别(self, 世界结果):
        with patch.object(self.识别器.世界识别, "识别", return_value=世界结果):
            return self.识别器.识别(np.zeros((600, 800, 3), dtype=np.uint8), 战斗中=True)

    def test_战斗模式无HUD时识别回到夜世界主页(self):
        结果 = self._识别(SimpleNamespace(
            当前世界="夜世界", 夜世界分数=0.74, 主世界分数=0.0,
            依据=("夜世界资源栏0.98", "新版战斗入口0.98"),
        ))
        self.assertEqual((结果.页面, 结果.世界), ("夜世界主页", "夜世界"))

    def test_低置信或结算兜底世界仍为战斗过渡(self):
        for 世界结果 in (
            SimpleNamespace(当前世界="夜世界", 夜世界分数=0.60, 主世界分数=0.0, 依据=()),
            SimpleNamespace(当前世界="主世界", 夜世界分数=0.0, 主世界分数=0.9, 依据=("结算页兜底",)),
            SimpleNamespace(当前世界=None, 夜世界分数=0.0, 主世界分数=0.0, 依据=()),
        ):
            with self.subTest(世界结果=世界结果):
                self.assertEqual(self._识别(世界结果).页面, "战斗过渡")


def _下兵任务(上下文, 第二场=False):
    任务 = 下兵.__new__(下兵)
    任务.上下文 = 上下文
    任务.第二场 = 第二场
    任务._战斗结算已确认 = False
    任务._英雄已随首槽下场 = False
    return 任务


class 夜世界下兵主页即结束测试(unittest.TestCase):
    def test_等待战斗画面看到主页时交回营流程(self):
        上下文 = SimpleNamespace(
            停止事件=threading.Event(), 页面恢复失败=False,
            识别点击画面=Mock(return_value=_页面("夜世界主页", "夜世界", 0.74)),
            置脚本状态=Mock(), 脚本延时=Mock(), 点击=Mock(),
        )
        任务 = _下兵任务(上下文)
        任务.异常处理 = Mock()
        self.assertTrue(任务.执行())
        self.assertTrue(任务._战斗结算已确认)
        self.assertFalse(上下文.页面恢复失败)
        上下文.点击.assert_not_called()

    def test_回营等待连续两帧主页即结束本场(self):
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        任务.只等待回营 = False
        任务.上下文 = SimpleNamespace(
            识别点击画面=Mock(return_value=_页面("夜世界主页", "夜世界", 0.74)),
            置脚本状态=Mock(), 脚本延时=Mock(), 清除战斗结算保护状态=Mock(),
            _战斗中=True,
        )
        任务.尝试点击回营按钮 = Mock(return_value=False)
        self.assertTrue(任务.执行())
        self.assertFalse(任务.上下文._战斗中)
        任务.上下文.清除战斗结算保护状态.assert_called_once_with()
        任务.尝试点击回营按钮.assert_not_called()


class 夜世界批量下兵测试(unittest.TestCase):
    def _上下文(self, 鼠标结果=True, 页面=None):
        上下文 = SimpleNamespace(
            停止事件=threading.Event(), 页面恢复失败=False,
            置脚本状态=Mock(), 脚本延时=Mock(), 保活心跳=Mock(),
            点击=Mock(return_value=True),
            识别点击画面=Mock(return_value=页面 or _页面("战斗中", 可信度=0.96)),
            _点击识别截图=np.zeros((600, 800, 3), dtype=np.uint8),
            设置=SimpleNamespace(是否启用高速下兵=True, 下兵间隔毫秒=25),
        )
        上下文.鼠标 = Mock()
        if callable(鼠标结果):
            上下文.鼠标.连续点击多点.side_effect = 鼠标结果
        else:
            上下文.鼠标.连续点击多点.return_value = 鼠标结果
        return 上下文

    def test_批量下兵_变灰跳格_同方向集中_英雄随首槽(self):
        上下文 = self._上下文()
        任务 = _下兵任务(上下文)
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520), (214, 520)])
        # 第一格两批后用完；第二格一批后用完。
        任务._兵卡仍可用 = Mock(side_effect=[True, False, False])
        with patch("任务流程.夜世界.夜世界打鱼.下兵.random.randrange", return_value=0):
            self.assertTrue(任务.执行下兵操作())

        批次 = [调用.args[0] for 调用 in 上下文.鼠标.连续点击多点.call_args_list]
        self.assertEqual(len(批次), 3)
        self.assertTrue(all(len(点组) == 6 for 点组 in 批次))
        # rc188：第一格第 0 批未变灰立即换向（左侧 x=45 → 上方 y=80），
        # 已确认的方向由英雄与第二格沿用。
        self.assertTrue(all(x == 45 for x, _ in 批次[0]))
        self.assertTrue(all(y == 80 for _, y in 批次[1] + 批次[2]))
        self.assertTrue(all(
            调用.kwargs["间隔毫秒"] == 40
            for 调用 in 上下文.鼠标.连续点击多点.call_args_list
        ))
        点击序列 = [调用.args[:2] for 调用 in 上下文.点击.call_args_list]
        # 选第一格 → 英雄 → 英雄落点（同方向）→ 选第二格
        self.assertEqual(点击序列[0], (152, 520))
        self.assertEqual(点击序列[1], (80, 520))
        self.assertEqual(点击序列[2][1], 80)
        self.assertEqual(点击序列[3], (214, 520))
        self.assertTrue(任务._英雄已随首槽下场)
        记录 = 上下文._夜世界本场兵栏 if hasattr(上下文, "_夜世界本场兵栏") else None
        self.assertIsNotNone(记录)
        self.assertEqual(记录["兵卡数"], 2)
        self.assertEqual(记录["已用完兵卡数"], 2)
        self.assertTrue(记录["英雄已下场"])
        self.assertEqual(上下文._本场已确认投放数量, 3)
        self.assertEqual(len(上下文.当前兵栏清单), 3)

    def test_批次被护栏拒绝且已结算时停止并交回营(self):
        上下文 = self._上下文(鼠标结果=False)
        任务 = _下兵任务(上下文)
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520)])
        上下文.识别点击画面.return_value = _页面("战斗结算", 可信度=0.94)
        self.assertFalse(任务.执行下兵操作())
        self.assertTrue(任务._战斗结算已确认)
        self.assertEqual(上下文.鼠标.连续点击多点.call_count, 1)

    def test_批后复核战斗已结束不再继续点击(self):
        上下文 = self._上下文()
        任务 = _下兵任务(上下文)
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520), (214, 520)])
        上下文.识别点击画面.side_effect = [_页面("夜世界主页", "夜世界", 0.74)]
        self.assertFalse(任务.执行下兵操作())
        self.assertTrue(任务._战斗结算已确认)
        self.assertEqual(上下文.鼠标.连续点击多点.call_count, 1)
        self.assertEqual(上下文.点击.call_count, 1)

    def test_兵卡不变灰时每批后立即换向且每格有上限(self):
        上下文 = self._上下文()
        任务 = _下兵任务(上下文)
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520)])
        任务._兵卡仍可用 = Mock(return_value=True)
        with patch("任务流程.夜世界.夜世界打鱼.下兵.random.randrange", return_value=0):
            self.assertTrue(任务.执行下兵操作())
        批次 = [调用.args[0] for 调用 in 上下文.鼠标.连续点击多点.call_args_list]
        self.assertEqual(len(批次), 任务.批量下兵每槽最多批次)
        self.assertEqual({x for x, _ in 批次[0]}, {45})
        # rc188：第 0 批未变灰即换向（旧版第 1 批仍往同一无效方向白点 6 次）。
        self.assertNotEqual(批次[1], 批次[0])
        self.assertEqual({y for _, y in 批次[1]}, {80})
        self.assertEqual(len({tuple(批) for 批 in 批次}), 任务.批量下兵每槽最多批次)

    def test_执行时批量路径已下英雄则不再重复下英雄(self):
        上下文 = self._上下文()
        任务 = _下兵任务(上下文)
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520)])
        任务._兵卡仍可用 = Mock(return_value=False)
        任务._等待真实战斗画面 = Mock(return_value=True)
        任务.启动后台放英雄技能 = Mock()
        任务.尝试点击放兵种技能 = Mock(return_value=False)
        任务.异常处理 = Mock()
        self.assertTrue(任务.执行())
        英雄点击 = [调用 for 调用 in 上下文.点击.call_args_list if 调用.args[:2] == (80, 520)]
        self.assertEqual(len(英雄点击), 1)
        任务.启动后台放英雄技能.assert_called_once_with()

    def test_批后用强制刷新的新帧判断兵卡变灰(self):
        """rc170 实机：战斗中护栏截图节流，批后拿到旧帧导致兵卡永不变灰。"""
        上下文 = self._上下文()
        旧帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        新帧 = np.ones((600, 800, 3), dtype=np.uint8)
        上下文._点击识别截图 = 旧帧
        取图调用 = []

        def 获取图像(*_a, **k):
            取图调用.append(k.get("强制刷新"))
            return 新帧

        上下文.op = SimpleNamespace(获取屏幕图像cv=获取图像)
        任务 = _下兵任务(上下文)
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520)])
        看到的帧 = []

        def 兵卡仍可用(图像, _x):
            看到的帧.append(图像)
            return False

        任务._兵卡仍可用 = 兵卡仍可用
        self.assertTrue(任务.执行下兵操作())
        self.assertTrue(取图调用 and all(取图调用))
        self.assertTrue(看到的帧 and all(帧 is 新帧 for 帧 in 看到的帧))
        self.assertEqual(上下文.鼠标.连续点击多点.call_count, 1)
        self.assertEqual(上下文._夜世界本场兵栏["已用完兵卡数"], 1)

        self.assertIn("首个用完兵卡方向", 上下文._夜世界本场兵栏)

    def test_第二场同位置剩余兵卡不重复计投放(self):
        上下文 = SimpleNamespace(当前兵栏清单=[], _本场已确认投放数量=0)
        任务 = _下兵任务(上下文)
        任务._重置夜世界本场投放记录()
        任务._记录夜世界兵栏([(152, 520), (404, 520)])
        任务._累计夜世界投放(12, 已用完=True, 槽位x=152)
        任务._累计夜世界投放(24, 已用完=False, 槽位x=404)
        任务.第二场 = True
        任务._记录夜世界兵栏([(404, 520), (531, 520)])
        任务._累计夜世界投放(6, 已用完=True, 槽位x=404)
        任务._累计夜世界投放(6, 已用完=True, 槽位x=531)
        记录 = 上下文._夜世界本场兵栏
        self.assertEqual(记录["兵卡数"], 3)
        self.assertEqual(记录["已投放兵卡数"], 3)
        self.assertEqual(记录["已用完兵卡数"], 3)
        self.assertEqual(上下文._本场已确认投放数量, 3)

    def test_未启用高速下兵时保留逐点路径(self):
        上下文 = self._上下文()
        上下文.设置.是否启用高速下兵 = False
        任务 = _下兵任务(上下文)
        self.assertTrue(任务.执行下兵操作())
        上下文.鼠标.连续点击多点.assert_not_called()

    def test_空槽虚线框不算彩色兵卡(self):
        图像 = np.zeros((600, 800, 3), dtype=np.uint8)
        图像[:, :] = (60, 120, 60)  # 绿色背景，饱和度高但平坦
        纹理 = np.random.default_rng(1).integers(0, 255, (40, 30, 3), dtype=np.uint8)
        纹理[:, :, 0] = 200
        纹理[:, :, 2] = 30
        图像[505:545, 137:167] = 纹理
        # 可用兵卡顶部是紫色标签。
        图像[499:511, 140:180] = (200, 40, 160)
        self.assertEqual(下兵.识别彩色兵卡(图像), [(152, 520)])

    def test_兵卡顶部紫色可用_绿色血条或灰色为已用(self):
        """rc170 实机：已下场存活的兵卡卡面仍彩色，只是顶部标签变绿色血条。"""
        任务 = _下兵任务(SimpleNamespace())
        图像 = np.zeros((600, 800, 3), dtype=np.uint8)
        图像[499:511, 146:174] = (200, 40, 160)  # 紫色标签：可用
        图像[499:511, 208:236] = (40, 200, 60)   # 绿色血条：已下场
        图像[499:511, 272:300] = (120, 120, 120)  # 灰色：阵亡
        self.assertTrue(任务._兵卡仍可用(图像, 152))
        self.assertTrue(任务._兵卡仍可用(图像, 150))
        self.assertFalse(任务._兵卡仍可用(图像, 214))
        self.assertFalse(任务._兵卡仍可用(图像, 278))

    def test_实机下兵帧兵卡头部判定(self):
        路径 = pathlib.Path(__file__).resolve().parent / "fixtures" / "night_deploy_hp_bar_rc170.png"
        图像 = cv2.imread(str(路径))
        任务 = _下兵任务(SimpleNamespace())
        self.assertEqual(
            [任务._兵卡仍可用(图像, x) for x in (152, 214, 278, 341, 404, 468)],
            [False, False, True, True, True, True],
        )


class 夜世界学习规则测试(unittest.TestCase):
    def _任务与上下文(self, 本场):
        状态 = SimpleNamespace(状态数据={})
        数据库 = Mock()
        数据库.获取最新完整状态.return_value = 状态
        上下文 = SimpleNamespace(
            数据库=数据库, 置脚本状态=Mock(), _夜世界本场兵栏=本场,
            # 主世界残留：夜世界学习不得使用。
            当前兵栏清单=[{"类别": "兵种", "数量": 40}], _本场已确认投放数量=40,
        )
        return 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务), 上下文

    def test_夜世界学习使用兵卡与英雄计数且样本有效(self):
        任务, 上下文 = self._任务与上下文({
            "兵卡数": 6, "已用完兵卡数": 6, "已投放兵卡数": 6,
            "英雄已下场": True, "投放点击数": 60,
        })
        学习 = 任务.更新战斗学习(上下文, "胜利", 3, 100, {}, 状态键="夜世界战斗学习")
        记录 = 学习["近期"][-1]
        self.assertEqual(记录["可部署单位数量"], 7)
        self.assertEqual(记录["实际投放数量"], 7)
        self.assertEqual(记录["兵卡用完率"], 100.0)
        self.assertIn("用完兵卡6/6，英雄1，首卡方向未知", 学习["本场部署摘要"])
        self.assertTrue(记录["策略样本有效"])
        self.assertTrue(战斗记录可用于策略学习(记录))
        self.assertEqual(学习["下一场建议"], "保持当前下兵")
        上下文.数据库.更新状态.assert_called_once()
        self.assertEqual(上下文.数据库.更新状态.call_args.args[0], "夜世界战斗学习")

    def test_英雄未下场或兵卡未用完给出夜世界专属建议(self):
        任务, 上下文 = self._任务与上下文({
            "兵卡数": 6, "已用完兵卡数": 2, "已投放兵卡数": 2,
            "英雄已下场": False,
        })
        学习 = 任务.更新战斗学习(上下文, "失败", 0, 42, {}, 状态键="夜世界战斗学习")
        self.assertEqual(学习["下一场建议"], "英雄随首槽下场")
        self.assertFalse(学习["近期"][-1]["策略样本有效"])

        任务, 上下文 = self._任务与上下文({
            "兵卡数": 6, "已用完兵卡数": 3, "已投放兵卡数": 6, "英雄已下场": True,
        })
        学习 = 任务.更新战斗学习(上下文, "失败", 1, 60, {}, 状态键="夜世界战斗学习")
        self.assertEqual(学习["下一场建议"], "确保兵卡用完")

    def test_重置夜世界投放记录清掉主世界残留(self):
        上下文 = SimpleNamespace(
            当前兵栏清单=[{"类别": "兵种", "数量": 40}], _本场已确认投放数量=40,
        )
        任务 = _下兵任务(上下文)
        任务._重置夜世界本场投放记录()
        self.assertEqual(上下文.当前兵栏清单, [])
        self.assertEqual(上下文._本场已确认投放数量, 0)
        self.assertIsNone(上下文._夜世界本场兵栏["兵卡数"])


if __name__ == "__main__":
    unittest.main()

"""rc188：双线程重入、夜世界漏兵（首槽方向/英雄未下场判定/过渡帧/二阶段切战）。"""
import pathlib
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from 任务流程.夜世界.夜世界打鱼.下兵 import 下兵
from 任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗 import 等待回营或第二次战斗
from 线程.自动化机器人 import 自动化机器人

夹具 = pathlib.Path(__file__).resolve().parent / "fixtures"


def _页面(页面, 世界="夜世界", 可信度=0.95):
    return SimpleNamespace(页面=页面, 世界=世界, 可信度=可信度, 依据="")


def _机器人():
    机器人 = 自动化机器人.__new__(自动化机器人)
    机器人.机器人标志 = "robot_test"
    机器人.数据库 = Mock()
    机器人.继续事件 = threading.Event()
    机器人.停止事件 = threading.Event()
    机器人.停止原因 = ""
    机器人._启停锁 = threading.RLock()
    机器人.记录日志 = Mock()
    return 机器人


class 双线程重入测试(unittest.TestCase):
    def _卡住的旧线程(self):
        放行 = threading.Event()
        线程 = threading.Thread(target=放行.wait, args=(5,), daemon=True)
        线程.start()
        return 线程, 放行

    def test_旧线程停止中时启动被拒且不清除停止事件(self):
        机器人 = _机器人()
        旧线程, 放行 = self._卡住的旧线程()
        try:
            机器人.主线程 = 旧线程
            机器人.停止事件.set()
            机器人.停止原因 = "界面停止按钮"
            with self.assertRaises(RuntimeError):
                机器人.启动()
            # 旧代码会 clear 共享停止事件并清空停止原因，把旧线程“复活”。
            self.assertTrue(机器人.停止事件.is_set())
            self.assertEqual(机器人.停止原因, "界面停止按钮")
            self.assertIs(机器人.主线程, 旧线程)
        finally:
            放行.set()

    def test_当前状态在旧线程未退出时为停止中(self):
        机器人 = _机器人()
        旧线程, 放行 = self._卡住的旧线程()
        try:
            机器人.主线程 = 旧线程
            机器人.停止事件.set()
            self.assertEqual(机器人.当前状态, "停止中")
        finally:
            放行.set()
        旧线程.join(2)
        self.assertEqual(机器人.当前状态, "已停止")

    def test_停止等待旧线程期间持锁_并发启动被拒(self):
        机器人 = _机器人()
        机器人.继续事件.set()
        旧线程, 放行 = self._卡住的旧线程()
        机器人.主线程 = 旧线程
        停止线程 = threading.Thread(
            target=机器人.停止, args=("界面停止按钮",), kwargs={"超时": 3.0}, daemon=True
        )
        停止线程.start()
        time.sleep(0.2)
        try:
            # 停止原因在 join 窗口内被清空正是 rc186 双线程日志铁证。
            with self.assertRaises(RuntimeError):
                机器人.启动()
            self.assertTrue(机器人.停止事件.is_set())
            self.assertEqual(机器人.停止原因, "界面停止按钮")
        finally:
            放行.set()
            停止线程.join(5)

    def test_控制器从停止中转为已停止时触发停止后清理(self):
        from 应用.控制器 import 应用控制器, 状态停止中, 状态运行中

        控制器 = 应用控制器.__new__(应用控制器)
        实例 = SimpleNamespace(当前状态=状态运行中, 主线程=None)
        控制器.监控中心 = SimpleNamespace(机器人池={"r": 实例})
        控制器.实例ID = "r"
        控制器._上次状态 = 状态运行中
        控制器._日志清理中 = False
        控制器._待清理 = False
        控制器._启动代数 = 1
        实例.当前状态 = 状态停止中
        self.assertFalse(控制器.检测到停止())
        实例.当前状态 = "已停止"
        self.assertTrue(控制器.检测到停止())

    def test_控制器停止中时拒绝启动(self):
        from 应用.控制器 import 应用控制器, 状态停止中

        控制器 = 应用控制器.__new__(应用控制器)
        实例 = SimpleNamespace(当前状态=状态停止中, 主线程=None)
        控制器.监控中心 = SimpleNamespace(机器人池={"r": 实例}, 启动机器人=Mock())
        控制器.实例ID = "r"
        控制器._清理锁 = threading.Lock()
        with self.assertRaises(RuntimeError):
            控制器.启动()
        控制器.监控中心.启动机器人.assert_not_called()


class 英雄未下场判定测试(unittest.TestCase):
    def test_夜世界2点0第一场无紫色顶条的未下场英雄判为未下场(self):
        图 = cv2.imread(str(夹具 / "night_hero_undeployed_rc188.jpg"))
        self.assertIsNotNone(图)
        self.assertTrue(下兵._英雄仍未下场(图))

    def test_已下场英雄卡上抬判为已下场(self):
        图 = cv2.imread(str(夹具 / "night_deploy_hp_bar_rc170.png"))
        self.assertFalse(下兵._英雄仍未下场(图))

    def test_开战倒计时帧英雄未下场(self):
        图 = cv2.imread(str(夹具 / "night_battle_prep_countdown_rc182.jpg"))
        self.assertTrue(下兵._英雄仍未下场(图))


def _下兵任务(上下文, 第二场=False):
    任务 = 下兵.__new__(下兵)
    任务.上下文 = 上下文
    任务.第二场 = 第二场
    任务._战斗结算已确认 = False
    任务._英雄已随首槽下场 = False
    return 任务


def _下兵上下文():
    上下文 = SimpleNamespace(
        停止事件=threading.Event(), 页面恢复失败=False,
        置脚本状态=Mock(), 脚本延时=Mock(), 保活心跳=Mock(),
        点击=Mock(return_value=True),
        识别点击画面=Mock(return_value=_页面("战斗中", 可信度=0.96)),
        _点击识别截图=np.zeros((600, 800, 3), dtype=np.uint8),
        设置=SimpleNamespace(是否启用高速下兵=True, 下兵间隔毫秒=25),
    )
    上下文.鼠标 = Mock()
    上下文.鼠标.连续点击多点.return_value = True
    return 上下文


class 首槽方向与换向测试(unittest.TestCase):
    def test_有方向统计时首槽从成功率最高方向起步而非随机(self):
        上下文 = _下兵上下文()
        上下文._夜世界下兵方向统计 = {
            1: {"尝试": 6, "成功": 0},
            3: {"尝试": 8, "成功": 8},
        }
        任务 = _下兵任务(上下文)
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520)])
        任务._兵卡仍可用 = Mock(return_value=False)
        任务._英雄随首槽下场 = Mock(return_value=True)
        任务._新帧全兵栏清仓复核 = Mock(return_value=(True, 0))
        with patch("任务流程.夜世界.夜世界打鱼.下兵.random.randrange", return_value=1):
            self.assertTrue(任务.执行下兵操作())
        首批 = 上下文.鼠标.连续点击多点.call_args_list[0].args[0]
        self.assertEqual(set(首批), set(任务._方向落点(3)))

    def test_第0批未变灰立即换向(self):
        上下文 = _下兵上下文()
        任务 = _下兵任务(上下文)
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520)])
        任务._兵卡仍可用 = Mock(side_effect=[True, False])
        任务._英雄随首槽下场 = Mock(return_value=True)
        任务._新帧全兵栏清仓复核 = Mock(return_value=(True, 0))
        with patch("任务流程.夜世界.夜世界打鱼.下兵.random.randrange", return_value=1):
            self.assertTrue(任务.执行下兵操作())
        批次 = [c.args[0] for c in 上下文.鼠标.连续点击多点.call_args_list]
        self.assertEqual(len(批次), 2)
        self.assertNotEqual(set(批次[0]), set(批次[1]))

    def test_英雄随首槽被过渡帧拒绝时继续投放后续兵卡(self):
        上下文 = _下兵上下文()
        任务 = _下兵任务(上下文)
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520), (214, 520), (278, 520)])
        任务._兵卡仍可用 = Mock(return_value=False)
        任务._英雄随首槽下场 = Mock(return_value=False)
        任务._当前已是结算页 = Mock(return_value=False)
        任务._新帧全兵栏清仓复核 = Mock(return_value=(True, 0))
        self.assertTrue(任务.执行下兵操作())
        self.assertEqual(上下文.鼠标.连续点击多点.call_count, 3)
        任务._新帧全兵栏清仓复核.assert_called_once()


class 清仓过渡帧重试测试(unittest.TestCase):
    def test_清仓遇单帧过渡不直接放弃而是重抓新帧补下(self):
        上下文 = _下兵上下文()
        上下文.op = SimpleNamespace(获取屏幕图像cv=Mock())
        任务 = _下兵任务(上下文)
        帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        任务._批后复核 = Mock(side_effect=[(True, None), (True, 帧), (True, 帧), (True, 帧)])
        任务.识别彩色兵卡 = Mock(side_effect=[[(214, 520)], []])
        任务._英雄仍未下场 = Mock(return_value=False)
        任务._兵卡仍可用 = Mock(return_value=False)
        正常, 点击 = 任务._新帧全兵栏清仓复核(0, 0, [6])
        self.assertTrue(正常)
        self.assertGreater(点击, 0)


class 二阶段切战测试(unittest.TestCase):
    def _任务(self):
        上下文 = SimpleNamespace(置脚本状态=Mock(), _点击识别截图=None)
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        任务.上下文 = 上下文
        return 任务, 上下文

    def test_箭头与倒计时漏检时兵栏连续两帧就绪判定第二场(self):
        任务, 上下文 = self._任务()
        上下文._点击识别截图 = np.zeros((600, 800, 3), dtype=np.uint8)
        with patch.object(下兵, "_英雄仍未下场", return_value=True), \
                patch.object(下兵, "识别彩色兵卡", return_value=[(531, 520)]):
            self.assertFalse(任务._第二场兵栏已就绪())
            self.assertTrue(任务._第二场兵栏已就绪())

    def test_单帧就绪不触发且英雄已下场不触发(self):
        任务, 上下文 = self._任务()
        上下文._点击识别截图 = np.zeros((600, 800, 3), dtype=np.uint8)
        with patch.object(下兵, "_英雄仍未下场", side_effect=[True, False, True]), \
                patch.object(下兵, "识别彩色兵卡", return_value=[(531, 520)]):
            self.assertFalse(任务._第二场兵栏已就绪())
            self.assertFalse(任务._第二场兵栏已就绪())
            self.assertFalse(任务._第二场兵栏已就绪())

    def test_第二场下兵完成后箭头残留不重复进入(self):
        import 任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗 as 模块

        识别序列 = [_页面("战斗中")] * 3 + [_页面("战斗结算")]
        上下文 = SimpleNamespace(
            置脚本状态=Mock(), 脚本延时=Mock(), 保活心跳=Mock(),
            识别点击画面=Mock(side_effect=识别序列 + [_页面("战斗结算")] * 50),
            _点击识别截图=None, 页面恢复失败=False,
        )
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        任务.上下文 = 上下文
        任务.只等待回营 = False
        任务.允许单帧战斗信号 = False
        任务.是否出现换兵种箭头 = Mock(return_value=True)
        任务._第二场开始倒计时已出现 = Mock(return_value=False)
        回营 = iter([False, False, False, True])
        任务.尝试点击回营按钮 = Mock(side_effect=lambda: next(回营, True))
        下兵类 = Mock()
        下兵类.return_value.执行.return_value = True
        with patch.object(模块, "下兵", 下兵类), \
                patch.object(模块, "停止并等待英雄技能线程", return_value=True):
            self.assertTrue(任务.执行())
        self.assertEqual(下兵类.call_count, 1)

    def test_进入第二场时倍速状态复位(self):
        import 任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗 as 模块

        上下文 = SimpleNamespace(
            置脚本状态=Mock(), 脚本延时=Mock(), 保活心跳=Mock(),
            识别点击画面=Mock(side_effect=[_页面("战斗中")] + [_页面("战斗结算")] * 50),
            _点击识别截图=None, 页面恢复失败=False,
        )
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        任务.上下文 = 上下文
        任务.只等待回营 = False
        任务.允许单帧战斗信号 = False
        任务._已切到四倍速 = True
        任务._倍速点击次数 = 3
        任务.是否出现换兵种箭头 = Mock(return_value=True)
        任务._第二场开始倒计时已出现 = Mock(return_value=False)
        任务._尝试切换四倍速 = Mock(return_value=False)
        任务.尝试点击回营按钮 = Mock(return_value=True)
        下兵类 = Mock()
        下兵类.return_value.执行.return_value = True
        with patch.object(模块, "下兵", 下兵类), \
                patch.object(模块, "停止并等待英雄技能线程", return_value=True):
            self.assertTrue(任务.执行())
        self.assertFalse(任务._已切到四倍速)
        self.assertEqual(任务._倍速点击次数, 0)


if __name__ == "__main__":
    unittest.main()


def _图(名):
    return cv2.imread(str(夹具 / 名))


class 英雄技能满格释放测试(unittest.TestCase):
    def test_实机充能序列只在3级满格判满(self):
        self.assertEqual(下兵.英雄技能充能等级(_图("night_hero_charge_early_rc188.jpg")), 1)
        self.assertEqual(下兵.英雄技能充能等级(_图("night_hero_charge_charging_rc188.jpg")), 2)
        # 第 3 段青色几乎充满（未满）仍不算满格。
        self.assertEqual(下兵.英雄技能充能等级(_图("night_hero_charge_almost_rc188.jpg")), 2)
        self.assertTrue(下兵.英雄技能已满格(_图("night_hero_charge_full_rc188.jpg")))
        self.assertTrue(下兵.英雄技能已满格(_图("night_hero_charge_full_pulse_rc188.jpg")))
        for 名 in ("night_hero_charge_dead_rc188.jpg", "night_hero_undeployed_rc188.jpg",
                   "night_deploy_hp_bar_rc170.png", "night_battle_prep_countdown_rc182.jpg"):
            self.assertFalse(下兵.英雄技能已满格(_图(名)), 名)

    def _跑技能线程(self, 帧序列, 轮次):
        class 假事件:
            def __init__(self):
                self.次数 = 0
                self.已停止 = False

            def wait(self, _):
                self.次数 += 1
                return self.已停止 or self.次数 > 轮次

            def set(self):
                self.已停止 = True

        帧 = list(帧序列)
        上下文 = SimpleNamespace(
            点击=Mock(return_value=True), 置脚本状态=Mock(),
            _最近点击页面结果=_页面("战斗中", 可信度=0.96),
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=lambda *a, **k: 帧.pop(0).copy() if 帧 else None)),
        )
        任务 = 下兵.__new__(下兵)
        任务.上下文 = 上下文
        线程 = Mock()
        with patch("任务流程.夜世界.夜世界打鱼.下兵.threading.Event", return_value=假事件()), \
                patch("任务流程.夜世界.夜世界打鱼.下兵.threading.Thread", return_value=线程) as 创建:
            任务.启动后台放英雄技能()
            创建.call_args.kwargs["target"]()
        return 上下文

    def test_未满格绝不点击(self):
        帧 = [_图("night_hero_charge_early_rc188.jpg"), _图("night_hero_charge_charging_rc188.jpg"),
              _图("night_hero_charge_almost_rc188.jpg"), _图("night_hero_charge_almost_rc188.jpg")]
        上下文 = self._跑技能线程(帧, 4)
        上下文.点击.assert_not_called()

    def test_连续两帧满格点击英雄卡中心且单帧不点(self):
        满 = _图("night_hero_charge_full_rc188.jpg")
        未满 = _图("night_hero_charge_charging_rc188.jpg")
        上下文 = self._跑技能线程([满, 未满, 满, 满], 4)
        上下文.点击.assert_called_once_with(80, 540)
        self.assertNotIn((42, 554), [c.args[:2] for c in 上下文.点击.call_args_list])


class 四倍速切换测试(unittest.TestCase):
    def _任务(self, 帧, OCR序列):
        上下文 = SimpleNamespace(
            置脚本状态=Mock(), 点击=Mock(return_value=True),
            _最近点击页面结果=_页面("战斗中", 可信度=0.96), _点击识别截图=帧,
        )
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        任务.上下文 = 上下文
        任务.执行OCR识别 = Mock(side_effect=[[[None, 文]] for 文 in OCR序列])
        任务.倍速点击最小间隔秒 = 0.0
        return 任务, 上下文

    def test_实机1x按钮可见_无按钮帧不可见(self):
        self.assertTrue(等待回营或第二次战斗.倍速按钮可见(_图("night_hero_charge_speed1x_rc188.jpg")))
        self.assertFalse(等待回营或第二次战斗.倍速按钮可见(_图("night_hero_charge_nospeed_rc188.jpg")))
        self.assertEqual(等待回营或第二次战斗.解析倍速文字("1x"), 1)
        self.assertEqual(等待回营或第二次战斗.解析倍速文字("4X"), 4)
        self.assertIsNone(等待回营或第二次战斗.解析倍速文字("购买"))

    def test_1x到2x到4x后保持不再点击(self):
        任务, 上下文 = self._任务(_图("night_hero_charge_speed1x_rc188.jpg"), ["1x", "2x", "4x"])
        self.assertTrue(任务._尝试切换四倍速())
        self.assertTrue(任务._尝试切换四倍速())
        self.assertFalse(任务._尝试切换四倍速())
        self.assertFalse(任务._尝试切换四倍速())
        self.assertEqual(上下文.点击.call_count, 2)
        上下文.点击.assert_called_with(767, 340, 是否精确点击=True)
        self.assertTrue(任务._已切到四倍速)

    def test_无按钮或OCR非倍速文字或非战斗页不点击(self):
        任务, 上下文 = self._任务(_图("night_hero_charge_nospeed_rc188.jpg"), ["1x"])
        self.assertFalse(任务._尝试切换四倍速())
        任务, 上下文 = self._任务(_图("night_hero_charge_speed1x_rc188.jpg"), ["宝石"])
        self.assertFalse(任务._尝试切换四倍速())
        任务, 上下文 = self._任务(_图("night_hero_charge_speed1x_rc188.jpg"), ["1x"])
        上下文._最近点击页面结果 = _页面("战斗结算", 可信度=0.96)
        self.assertFalse(任务._尝试切换四倍速())
        上下文.点击.assert_not_called()

    def test_每场点击次数有上限(self):
        任务, 上下文 = self._任务(_图("night_hero_charge_speed1x_rc188.jpg"), ["1x"] * 10)
        for _ in range(10):
            任务._尝试切换四倍速()
        self.assertEqual(上下文.点击.call_count, 任务.倍速每场最多点击)


class 部落竞赛慢OCR截止属性测试(unittest.TestCase):
    def test_绕过init构造时OCR耗时日志不因缺少截止属性崩溃(self):
        from 任务流程.活动 import 部落竞赛 as 模块
        from 任务流程.活动.部落竞赛 import 部落竞赛任务, 加载配置

        任务 = 部落竞赛任务.__new__(部落竞赛任务)
        任务._配置 = 加载配置()
        任务._模板缓存 = {}
        日志 = []
        任务.上下文 = SimpleNamespace(
            获取OCR引擎=lambda: (lambda 图: []),
            置脚本状态=lambda *a: 日志.append(a[0]),
        )
        时刻 = iter([0.0, 0.0, 6.0, 6.0, 6.0, 6.0, 6.0])
        with patch.object(模块.time, "monotonic", side_effect=lambda: next(时刻, 6.0)):
            结果 = 任务._OCR(np.zeros((20, 20, 3), dtype=np.uint8))
        self.assertEqual(结果, [])
        self.assertTrue(any("OCR 耗时" in 项 for 项 in 日志))


class ADB多命令脚本引号测试(unittest.TestCase):
    def test_sh_c脚本作为单个引号参数传给设备_首条命令不丢参数(self):
        import shlex
        from 模块.ADB设备操作类 import ADB设备操作类

        参数 = ADB设备操作类._设备shell脚本参数("input tap 12 34; sleep 0.040; input tap 56 78")
        self.assertEqual(参数[0], "shell")
        self.assertEqual(len(参数), 2)
        # adb shell 会把参数用空格拼接交给设备 sh：整体解析后 sh -c 必须拿到完整脚本。
        设备端 = shlex.split(" ".join(参数[1:]))
        self.assertEqual(设备端[:2], ["sh", "-c"])
        self.assertEqual(设备端[2], "input tap 12 34; sleep 0.040; input tap 56 78")
        self.assertEqual(len(设备端), 3)

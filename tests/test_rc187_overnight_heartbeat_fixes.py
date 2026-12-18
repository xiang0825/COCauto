"""rc187：过夜心跳超时与停止后断连误判回归测试。

留证：
- 20261209_235911 / 20261210_000515 心跳超时：采集点击后 60+ 秒无日志；
  第二个采集器坐标落在建筑操作栏上，误开金矿“升级至17级”确认页。
- 20261210_001401 异常退出：用户先按停止，再在 BlueStacks 顶栏关闭模拟器。
- robot-error.log 23:51：YOLO 单例会话被并发释放后检测抛异常。
"""
import queue
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from 任务流程.收集资源 import 收集资源任务, 点在建筑操作栏内


def _候选(类别, 框, 置信度=0.95):
    return {"类别名称": 类别, "置信度": 置信度, "裁剪坐标": 框}


class 资源收集有界循环测试(unittest.TestCase):
    def _任务(self, 检测结果, 点击=None):
        保活调用 = []
        上下文 = SimpleNamespace(
            游戏内拉远视距=Mock(),
            脚本延时=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
            置脚本状态=Mock(),
            页面恢复失败=False,
            停止事件=threading.Event(),
            保活心跳=Mock(side_effect=lambda 说明, 超时秒=60.0: 保活调用.append((说明, 超时秒))),
            点击=点击 or Mock(return_value=True),
        )
        任务 = 收集资源任务.__new__(收集资源任务)
        任务.上下文 = 上下文
        任务.检测器 = SimpleNamespace(检测=Mock(return_value=检测结果))
        return 任务, 保活调用

    def test_每次迭代由任务线程续期心跳并在结束时写真实日志(self):
        任务, 保活调用 = self._任务([
            _候选("金矿", (380, 280, 420, 320)),
            _候选("圣水采集器", (300, 200, 340, 240)),
        ])
        self.assertTrue(任务.执行())
        说明列表 = [说明 for 说明, _ in 保活调用]
        self.assertIn("资源收集：截图检测采集器", 说明列表)
        for 类别 in 收集资源任务.采集器类别列表:
            self.assertIn(f"资源收集：检查{类别}", 说明列表)
        self.assertTrue(all(秒 == 60.0 for _, 秒 in 保活调用))
        最后日志 = 任务.上下文.置脚本状态.call_args_list[-1].args[0]
        self.assertIn("资源收集完成：本轮点击2处采集器", 最后日志)

    def test_首次点击后跳过落在建筑操作栏上的候选(self):
        # rc186 实机：第二个采集器中心落在底部“升级”按钮附近。
        任务, _ = self._任务([
            _候选("金矿", (380, 280, 420, 320)),
            _候选("圣水采集器", (470, 440, 510, 480)),
        ])
        self.assertTrue(任务.执行())
        任务.上下文.点击.assert_called_once()
        self.assertEqual(任务.上下文.点击.call_args.args[:2], (400, 300))
        日志 = " ".join(c.args[0] for c in 任务.上下文.置脚本状态.call_args_list)
        self.assertIn("建筑操作栏", 日志)

    def test_首次点击前操作栏区域仍可点击(self):
        任务, _ = self._任务([_候选("圣水采集器", (470, 440, 510, 480))])
        self.assertTrue(任务.执行())
        self.assertEqual(任务.上下文.点击.call_args.args[:2], (490, 460))

    def test_操作栏区域几何(self):
        self.assertTrue(点在建筑操作栏内(490, 460))  # 升级按钮
        self.assertTrue(点在建筑操作栏内(250, 470))  # 信息按钮
        self.assertFalse(点在建筑操作栏内(400, 300))  # 地图中央
        self.assertFalse(点在建筑操作栏内(100, 560))  # 左下战斗按钮（HUD 另行处理）

    def _时钟任务(self, 检测结果, 拉远耗时=0.0, 点击耗时=0.0):
        时钟 = {"t": 0.0}
        任务, _ = self._任务(检测结果)

        def 拉远(*_a, **_k):
            时钟["t"] += 拉远耗时

        def 点击(*_a, **_k):
            时钟["t"] += 点击耗时
            return True

        任务.上下文.游戏内拉远视距 = Mock(side_effect=拉远)
        任务.上下文.点击 = Mock(side_effect=点击)
        return 任务, 时钟

    def test_拉远与首次检测耗时不计入点击预算(self):
        # 高负载：拉远+检测耗时 60 秒（超过 45 秒点击预算），仍应正常点击
        任务, 时钟 = self._时钟任务([
            _候选("金矿", (380, 280, 420, 320)),
            _候选("圣水采集器", (300, 200, 340, 240)),
        ], 拉远耗时=60.0, 点击耗时=10.0)
        with patch("任务流程.收集资源.time.monotonic", side_effect=lambda: 时钟["t"]):
            self.assertTrue(任务.执行())
        self.assertEqual(任务.上下文.点击.call_count, 2)

    def test_首次点击后超过点击阶段预算停止后续点击(self):
        任务, 时钟 = self._时钟任务([
            _候选("金矿", (380, 280, 420, 320)),
            _候选("圣水采集器", (300, 200, 340, 240)),
        ], 点击耗时=50.0)
        with patch("任务流程.收集资源.time.monotonic", side_effect=lambda: 时钟["t"]):
            self.assertTrue(任务.执行())
        # 首次点击计时从点击完成后开始；第二次点击前若点击阶段未超 45 秒仍允许
        self.assertEqual(任务.上下文.点击.call_count, 2)

        任务2, 时钟2 = self._时钟任务([
            _候选("金矿", (380, 280, 420, 320)),
            _候选("圣水采集器", (300, 200, 340, 240)),
            _候选("暗黑重油钻井", (500, 200, 540, 240)),
        ], 点击耗时=50.0)
        with patch("任务流程.收集资源.time.monotonic", side_effect=lambda: 时钟2["t"]):
            self.assertTrue(任务2.执行())
        # 第二次点击用掉 50 秒 > 45 秒预算，第三类留到下一轮
        self.assertEqual(任务2.上下文.点击.call_count, 2)
        日志 = " ".join(c.args[0] for c in 任务2.上下文.置脚本状态.call_args_list)
        self.assertIn("超过预算", 日志)

    def test_整轮安全上限仍然有界(self):
        任务, 时钟 = self._时钟任务([
            _候选("金矿", (380, 280, 420, 320)),
        ], 拉远耗时=500.0)
        with patch("任务流程.收集资源.time.monotonic", side_effect=lambda: 时钟["t"]):
            self.assertTrue(任务.执行())
        任务.上下文.点击.assert_not_called()

    def test_每类每轮最多点击一处且总点击数不超过类别数(self):
        任务, _ = self._任务([
            _候选("金矿", (380, 280, 420, 320)),
            _候选("金矿", (300, 300, 340, 340)),
            _候选("圣水采集器", (300, 200, 340, 240)),
            _候选("暗黑重油钻井", (500, 200, 540, 240)),
        ])
        self.assertTrue(任务.执行())
        self.assertEqual(任务.上下文.点击.call_count, 3)

    def test_类别顺序逐轮轮换使操作栏内类别也能轮到第一(self):
        # 圣水采集器全部位于操作栏区域：固定顺序下永远在金矿之后被跳过
        检测 = [
            _候选("金矿", (380, 280, 420, 320)),
            _候选("圣水采集器", (470, 440, 510, 480)),
        ]
        上下文 = None
        首点列表 = []
        for _ in range(3):
            任务, _保活 = self._任务(检测)
            if 上下文 is not None:
                任务.上下文._资源收集轮次 = 上下文._资源收集轮次
            self.assertTrue(任务.执行())
            首点列表.append(任务.上下文.点击.call_args_list[0].args[:2])
            上下文 = 任务.上下文
        self.assertEqual(首点列表[0], (400, 300))  # 第1轮：金矿起点
        self.assertEqual(首点列表[1], (490, 460))  # 第2轮：圣水采集器起点，在操作栏出现前点击
        self.assertEqual(上下文._资源收集轮次, 3)

    def test_停止后不再点击也不标记页面恢复失败(self):
        任务, _ = self._任务([_候选("金矿", (380, 280, 420, 320))])
        任务.上下文.停止事件.set()
        self.assertTrue(任务.执行())
        任务.上下文.点击.assert_not_called()
        self.assertFalse(任务.上下文.页面恢复失败)

    def test_点击被拒绝时仍停止并标记页面失败(self):
        任务, _ = self._任务(
            [_候选("金矿", (380, 280, 420, 320))], 点击=Mock(return_value=False)
        )
        self.assertFalse(任务.执行())
        self.assertTrue(任务.上下文.页面恢复失败)


class 资源循环步骤保活测试(unittest.TestCase):
    def test_任务步骤保活调用上下文保活心跳(self):
        from 线程.自动化机器人 import 自动化机器人

        上下文 = SimpleNamespace(保活心跳=Mock())
        自动化机器人._任务步骤保活(上下文, "主世界资源循环：资源识别")
        上下文.保活心跳.assert_called_once_with("主世界资源循环：资源识别", 超时秒=60.0)
        # 旧替身没有保活接口时安静跳过
        自动化机器人._任务步骤保活(SimpleNamespace(), "x")

    def _机器人(self, 最后日志时间差: float):
        from 线程.自动化机器人 import 自动化机器人

        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.继续事件 = threading.Event()
        机器人.继续事件.set()
        机器人._最近心跳续期 = None
        机器人.心跳超时宽限秒数 = 5
        现在 = time.time()
        机器人.数据库 = SimpleNamespace(
            读取最后日志=Mock(
                return_value=SimpleNamespace(
                    日志内容="资源收集：检测到 圣水采集器, 开始收集！",
                    记录时间=现在 - 最后日志时间差,
                    下次超时=现在 - 最后日志时间差 + 60.0,
                )
            )
        )
        return 机器人

    def test_步骤间续期后不误判无心跳(self):
        机器人 = self._机器人(66.0)
        机器人.续期心跳(60.0, "主世界资源循环：资源识别")
        超时, _ = 机器人.检查超时()
        self.assertFalse(超时)

    def test_真卡死不续期仍触发心跳超时(self):
        机器人 = self._机器人(66.0)
        超时, 说明 = 机器人.检查超时()
        self.assertTrue(超时)
        self.assertIn("超过阈值", 说明)

    def test_续期本身过期后仍触发超时(self):
        机器人 = self._机器人(200.0)
        续期时间 = time.time() - 70.0
        机器人._最近心跳续期 = (续期时间, 续期时间 + 60.0, "资源识别")
        超时, 说明 = 机器人.检查超时()
        self.assertTrue(超时)
        self.assertIn("最近保活：资源识别", 说明)


class 停止后模拟器关闭不误判异常退出测试(unittest.TestCase):
    def _运行(self, 预先停止原因: str | None):
        from 核心.核心异常们 import 图像获取失败
        from 数据库.任务数据库 import 玩家设置
        from 任务流程.基础任务框架 import 任务上下文
        from 线程.自动化机器人 import 自动化机器人

        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.继续事件 = threading.Event()
        机器人.继续事件.set()
        机器人.停止原因 = ""
        机器人.记录日志 = Mock()
        机器人.保存异常现场 = Mock(return_value=True)
        设置 = 玩家设置(任务计划顺序=["night_resource"], 是否刷夜世界=True)
        机器人.数据库 = SimpleNamespace(获取设置=Mock(return_value=设置))

        上下文 = 任务上下文.__new__(任务上下文)
        上下文.数据库 = 机器人.数据库
        上下文.消息队列 = queue.Queue()
        上下文.停止事件 = 机器人.停止事件
        上下文.继续事件 = 机器人.继续事件
        上下文.内存保护标志 = threading.Event()
        上下文.置脚本状态 = Mock()
        上下文.释放识别模型 = Mock()
        上下文.页面恢复失败 = False
        上下文.发送死亡通知 = Mock()
        上下文.op = SimpleNamespace(
            检查主机内存预算=Mock(return_value=(True, "")),
            安全清理=Mock(),
        )

        机器人._初始化任务上下文 = Mock(return_value=(设置, 上下文))
        机器人._任务计划顺序 = Mock(return_value=["night_resource"])
        机器人._同步官方账号数据 = Mock()
        机器人._接管启动时战斗 = Mock(return_value=True)

        def 截图失败(*_参数):
            if 预先停止原因:
                # 用户先按停止，再关闭 BlueStacks；收尾中的截图随即失败。
                机器人.停止原因 = 预先停止原因
                机器人.停止事件.set()
            raise 图像获取失败(
                "ADB 截图失败：所选设备 emulator-5554 未出现在当前 ADB 设备列表中；当前可用设备：无。"
            )

        机器人._执行任务计划项 = Mock(side_effect=截图失败)
        with patch("线程.自动化机器人.检测游戏登录状态任务") as 检测登录, \
                patch("线程.自动化机器人.启动模拟器任务") as 启动模拟器, \
                patch("线程.自动化机器人.检查图像任务") as 检查图像:
            检测登录.return_value.执行.return_value = True
            启动模拟器.return_value.执行.return_value = True
            检查图像.return_value.执行.return_value = True
            机器人._任务流程()
        return 机器人, 上下文

    def test_人工停止后设备消失保留人工原因且不发死亡通知不留证(self):
        机器人, 上下文 = self._运行("界面停止按钮")
        self.assertEqual(机器人.停止原因, "界面停止按钮")
        上下文.发送死亡通知.assert_not_called()
        机器人.保存异常现场.assert_not_called()
        日志 = " ".join(str(c.args[0]) for c in 机器人.记录日志.call_args_list)
        self.assertIn("停止收尾期间模拟器已断开", 日志)

    def test_未停止时设备消失仍按异常退出处理(self):
        机器人, 上下文 = self._运行(None)
        self.assertTrue(机器人.停止原因.startswith("图像获取失败"))
        上下文.发送死亡通知.assert_called_once()
        机器人.保存异常现场.assert_called_once()
        self.assertEqual(机器人.保存异常现场.call_args.args[0], "异常退出")


class YOLO会话并发释放后自愈测试(unittest.TestCase):
    def test_会话被释放后检测自动重建CPU会话(self):
        from 模块.检测.YOLO检测器 import 线程安全YOLO检测器

        检测器 = 线程安全YOLO检测器()
        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        检测器.检测(图)
        # 模拟旧线程收尾时释放单例（与 释放模型 对 native 会话的处理一致）
        with 检测器._实例锁:
            检测器.推理会话 = None
            检测器.输入名称 = []
            检测器.输出名称 = []
        结果 = 检测器.检测(图)
        self.assertIsInstance(结果, list)
        self.assertIsNotNone(检测器.推理会话)
        self.assertTrue(检测器.输入名称)


def _CoreML可测() -> bool:
    import platform
    import sys

    if sys.platform != "darwin" or platform.machine() != "arm64":
        return False
    try:
        import onnxruntime

        return "CoreMLExecutionProvider" in onnxruntime.get_available_providers()
    except Exception:
        return False


@unittest.skipUnless(_CoreML可测(), "CoreML 仅 macOS arm64 且 onnxruntime 提供 CoreML EP")
class CoreML自检不被会话释放竞态污染测试(unittest.TestCase):
    """rc186 实机日志：“CoreML 自检未通过：CoreML 推理异常：'NoneType' object has no attribute 'run'”。"""

    def setUp(self):
        import os

        from 模块.检测.YOLO检测器.yolo import 线程安全YOLO检测器

        self.类 = 线程安全YOLO检测器
        self.类._CoreML自检缓存.clear()
        for 实例 in list(self.类._实例字典.values()):
            实例.释放模型()
        self.环境 = patch.dict(os.environ, {"COCAUTO_YOLO_EP": ""})
        self.环境.start()

    def tearDown(self):
        self.环境.stop()
        for 实例 in list(self.类._实例字典.values()):
            实例.释放模型()
        self.类._CoreML自检缓存.clear()

    def _图(self):
        import cv2

        路径 = self.类.自检帧路径列表()[0]
        return cv2.imdecode(np.fromfile(str(路径), dtype=np.uint8), cv2.IMREAD_COLOR)

    def test_一致性自检通过并启用CoreML(self):
        检测器 = self.类()
        self.assertEqual(检测器.执行后端, "CoreML", self.类.最近后端说明)
        self.assertIn("自检", self.类.最近后端说明)
        self.assertNotIn("未通过", self.类.最近后端说明)

    def test_旧线程释放单例后新线程检测恢复CoreML且不写失败缓存(self):
        检测器 = self.类()
        self.assertEqual(检测器.执行后端, "CoreML")
        图 = self._图()
        期望 = 检测器.检测(图)
        # 旧任务线程收尾：上下文.释放识别模型() -> 单例 释放模型()
        检测器.释放模型()
        self.assertIsNone(检测器.推理会话)
        结果 = 检测器.检测(图)
        self.assertTrue(self.类.比较检测结果(期望, 结果)[0])
        self.assertEqual(检测器.执行后端, "CoreML")
        self.assertTrue(all(通过 for 通过, _ in self.类._CoreML自检缓存.values()))
        # 之后新构造仍走 CoreML，不再出现 NoneType 自检失败说明
        self.类()
        self.assertEqual(检测器.执行后端, "CoreML")
        self.assertNotIn("NoneType", self.类.最近后端说明)

    def test_真实CoreML运行异常仍回退CPU并记入缓存(self):
        from unittest.mock import Mock as _Mock

        检测器 = self.类()
        self.assertEqual(检测器.执行后端, "CoreML")
        图 = self._图()
        期望 = 检测器.检测(图)
        坏会话 = _Mock()
        坏会话.run.side_effect = RuntimeError("模拟 CoreML 失败")
        检测器.推理会话 = 坏会话
        结果 = 检测器.检测(图)
        self.assertEqual(检测器.执行后端, "CPU")
        self.assertTrue(self.类.比较检测结果(期望, 结果)[0])
        self.assertTrue(any(not 通过 for 通过, _ in self.类._CoreML自检缓存.values()))


class 回退CPU缓存开关测试(unittest.TestCase):
    def test_会话已释放的回退不写自检失败缓存(self):
        from 模块.检测.YOLO检测器 import 线程安全YOLO检测器

        检测器 = 线程安全YOLO检测器()
        备份 = dict(type(检测器)._CoreML自检缓存)
        try:
            type(检测器)._CoreML自检缓存.clear()
            with 检测器._实例锁:
                检测器._回退CPU("CoreML 推理异常：'NoneType' object has no attribute 'run'", 记入自检缓存=False)
            self.assertEqual(type(检测器)._CoreML自检缓存, {})
            self.assertEqual(检测器.执行后端, "CPU")
            self.assertTrue(检测器.输入名称)
        finally:
            type(检测器)._CoreML自检缓存.clear()
            type(检测器)._CoreML自检缓存.update(备份)
            检测器.释放模型()


class YOLO模型加载保活测试(unittest.TestCase):
    def tearDown(self):
        from 模块.检测.YOLO检测器 import yolo

        yolo.设置线程保活回调(None)

    def test_会话重建各步骤续期当前线程心跳(self):
        from 模块.检测.YOLO检测器 import yolo

        调用 = []
        yolo.设置线程保活回调(lambda 说明, 超时秒: 调用.append((说明, 超时秒)))
        检测器 = yolo.线程安全YOLO检测器()
        with 检测器._实例锁:
            检测器.推理会话 = None
            检测器.输入名称 = []
            检测器.输出名称 = []
        检测器.检测(np.zeros((600, 800, 3), dtype=np.uint8))
        说明 = [项[0] for 项 in 调用]
        self.assertIn("YOLO 模型加载：重建 CPU 会话", 说明)
        self.assertIn("YOLO 模型加载：会话重建完成", 说明)
        self.assertTrue(all(秒 == yolo.模型加载保活秒 for _, 秒 in 调用))

    def test_回调只对登记线程生效(self):
        from 模块.检测.YOLO检测器 import yolo

        调用 = []
        yolo.设置线程保活回调(lambda 说明, 超时秒: 调用.append(说明))
        其它线程 = threading.Thread(target=lambda: yolo._模型加载保活("x"))
        其它线程.start(); 其它线程.join()
        self.assertEqual(调用, [])
        yolo._模型加载保活("y")
        self.assertEqual(调用, ["YOLO 模型加载：y"])

    def test_回调异常不影响加载(self):
        from 模块.检测.YOLO检测器 import yolo

        yolo.设置线程保活回调(Mock(side_effect=RuntimeError("坏回调")))
        yolo._模型加载保活("z")  # 不抛出

    def test_任务上下文获取检测器时登记保活回调(self):
        from 模块.检测.YOLO检测器 import yolo
        from 任务流程.基础任务框架 import 任务上下文

        上下文 = 任务上下文.__new__(任务上下文)
        上下文.保活心跳 = Mock()
        上下文._共享YOLO检测器 = object()
        上下文.标记模型使用 = Mock()
        上下文.获取YOLO检测器()
        yolo._模型加载保活("CoreML 一致性自检")
        上下文.保活心跳.assert_called_once_with(
            "YOLO 模型加载：CoreML 一致性自检", 超时秒=yolo.模型加载保活秒
        )


@unittest.skipUnless(_CoreML可测(), "CoreML 仅 macOS arm64")
class CoreML自检续期心跳测试(unittest.TestCase):
    def test_首次构造的CoreML编译与自检续期心跳(self):
        import os

        from 模块.检测.YOLO检测器 import yolo

        类 = yolo.线程安全YOLO检测器
        类._CoreML自检缓存.clear()
        for 实例 in list(类._实例字典.values()):
            实例.释放模型()
        调用 = []
        yolo.设置线程保活回调(lambda 说明, 超时秒: 调用.append(说明))
        try:
            with patch.dict(os.environ, {"COCAUTO_YOLO_EP": ""}):
                检测器 = 类()
            self.assertEqual(检测器.执行后端, "CoreML")
            self.assertIn("YOLO 模型加载：CoreML 一致性自检", 调用)
            self.assertIn("YOLO 模型加载：CoreML 一致性自检完成", 调用)
        finally:
            yolo.设置线程保活回调(None)
            for 实例 in list(类._实例字典.values()):
                实例.释放模型()
            类._CoreML自检缓存.clear()


if __name__ == "__main__":
    unittest.main()


class 资源收集先收起操作栏测试(unittest.TestCase):
    """rc275：候选压在操作栏位置时，能找到外围空地就先收起操作栏再点，不再整类跳过。"""

    def _任务(self, 检测结果, 空白点):
        顺序 = []
        上下文 = SimpleNamespace(
            游戏内拉远视距=Mock(),
            脚本延时=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
            置脚本状态=Mock(),
            页面恢复失败=False,
            停止事件=threading.Event(),
            点击=Mock(side_effect=lambda x, y, *_a, **_k: 顺序.append(("采集器", x, y)) or True),
            查找外围地形空白点=Mock(return_value=空白点),
            点击已确认安全按钮=Mock(side_effect=lambda x, y, *_a, **_k: 顺序.append(("空地", x, y)) or True),
        )
        任务 = 收集资源任务.__new__(收集资源任务)
        任务.上下文 = 上下文
        任务.检测器 = SimpleNamespace(检测=Mock(return_value=检测结果))
        return 任务, 顺序

    def test_压在操作栏上的金矿先收起再点(self):
        任务, 顺序 = self._任务([
            _候选("金矿", (380, 280, 420, 320)),
            _候选("圣水采集器", (470, 440, 510, 480)),
        ], (300, 40))
        任务.上下文._资源收集轮次 = 0
        self.assertTrue(任务.执行())
        self.assertEqual(顺序[:3], [("采集器", 400, 300), ("空地", 300, 40), ("采集器", 490, 460)])

    def test_找不到空地照旧跳过(self):
        任务, 顺序 = self._任务([
            _候选("金矿", (380, 280, 420, 320)),
            _候选("圣水采集器", (470, 440, 510, 480)),
        ], None)
        任务.上下文._资源收集轮次 = 0
        self.assertTrue(任务.执行())
        self.assertEqual([项 for 项 in 顺序 if 项[0] == "采集器"], [("采集器", 400, 300)])

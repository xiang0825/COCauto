import unittest
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 模块.ADB设备操作类 import ADB设备操作类, ADB错误


def _造纹理测试图(宽: int = 800, 高: int = 600, 缩放比: float = 1.0) -> np.ndarray:
    """生成带丰富角点纹理的合成地图图，用于验证 ORB 仿射缩放检测。"""
    rng = np.random.default_rng(42)
    底图 = np.full((1200, 1600, 3), (60, 120, 60), dtype=np.uint8)
    for _ in range(180):
        x = int(rng.integers(100, 1500))
        y = int(rng.integers(100, 1100))
        w = int(rng.integers(18, 55))
        h = int(rng.integers(18, 55))
        色 = tuple(int(c) for c in rng.integers(30, 240, size=3))
        cv2.rectangle(底图, (x, y), (x + w, y + h), 色, -1)
        cv2.rectangle(底图, (x, y), (x + w, y + h), (20, 20, 20), 2)
    # 中心裁剪并按缩放比缩放模拟镜头拉远（缩放比 < 1 表示视野变大、建筑变小）
    半宽 = int((宽 / 2) / 缩放比)
    半高 = int((高 / 2) / 缩放比)
    cx, cy = 800, 600
    裁剪 = 底图[cy - 半高:cy + 半高, cx - 半宽:cx + 半宽]
    return cv2.resize(裁剪, (宽, 高), interpolation=cv2.INTER_AREA)


class MuMu缩放手势测试(unittest.TestCase):
    def test_按display映射找到对应触摸event(self):
        输入状态 = """
Event Hub State:
    27: Xiaomi Touchscreen
      Path: /dev/input/event16
Input Reader State:
  Device 28: Xiaomi Touchscreen
    EventHub Devices: [ 27 ]
      Viewport INTERNAL: displayId=7, uniqueId=local:test
  Device 3: Xiaomi Touchscreen
    EventHub Devices: [ 4 ]
      Viewport INTERNAL: displayId=0, uniqueId=local:test2
"""
        self.assertEqual(
            ADB设备操作类._解析MuMu触摸事件设备(输入状态, "7"),
            "/dev/input/event16",
        )

    def test_生成的是双指向内捏合而不是单指滑动(self):
        脚本 = ADB设备操作类._生成MuMu缩放脚本(
            "/dev/input/event16", 720, 1280, 1280, 720, 1
        )
        self.assertIn("sendevent /dev/input/event16 3 47 0", 脚本)
        self.assertIn("sendevent /dev/input/event16 3 47 1", 脚本)
        self.assertIn("sendevent /dev/input/event16 3 57 100", 脚本)
        self.assertIn("sendevent /dev/input/event16 3 57 101", 脚本)
        self.assertNotIn("input keyevent 135", 脚本)

    def test_解析BlueStacks多点触控事件设备(self):
        输出 = """
add device 1: /dev/input/event2
  name:     "BlueStacks Virtual Touch"
  events:
    KEY (0001): BTN_MOUSE BTN_TOUCH
    ABS (0003): ABS_MT_SLOT        : value 0, min 0, max 15
                ABS_MT_POSITION_X  : value 0, min 0, max 32767
                ABS_MT_POSITION_Y  : value 0, min 0, max 32767
                ABS_MT_TRACKING_ID : value 0, min 0, max 65535
add device 2: /dev/input/event1
  name:     "AT Translated Set 2 keyboard"
"""
        self.assertEqual(
            ADB设备操作类._解析多点触控事件设备(输出),
            ("/dev/input/event2", 32767, 32767),
        )

    def test_通用双指缩放脚本使用4294967295抬手且只落中心安全区(self):
        脚本 = ADB设备操作类._生成通用双指缩放脚本("/dev/input/event2", 32767, 32767)
        self.assertIn("sendevent /dev/input/event2 3 47 0", 脚本)
        self.assertIn("sendevent /dev/input/event2 3 47 1", 脚本)
        self.assertIn("sendevent /dev/input/event2 3 57 4294967295", 脚本)
        self.assertNotIn(" 3 57 -1", 脚本)
        self.assertNotIn("input keyevent 135", 脚本)

    def test_BlueStacks连接走真实双指缩放不发F5(self):
        设备 = ADB设备操作类.__new__(ADB设备操作类)
        设备.adb路径 = "/Applications/BlueStacks.app/Contents/MacOS/hd-adb"
        设备.设备序列号 = "emulator-5554"
        设备._验证目标 = mock.Mock()
        设备._验证输入前台 = mock.Mock()
        设备._是MuMu连接 = mock.Mock(return_value=False)
        设备._获取BlueStacks触摸事件设备 = mock.Mock(return_value=("/dev/input/event2", 32767, 32767))
        设备.执行 = mock.Mock(return_value=b"")

        def 发了什么(次数):
            设备.执行.reset_mock()
            with mock.patch("模块.ADB设备操作类.sys.platform", "darwin"):
                self.assertTrue(设备.游戏内拉远视距(次数=次数))
            for 调用 in 设备.执行.call_args_list:
                参数 = 调用.args[0]
                self.assertEqual(参数[0], "shell")
                self.assertTrue(参数[1].startswith("sh -c '"))
                self.assertNotIn("keyevent", " ".join(参数))
            return ["快" if "of=/dev/input/event2" in 调用.args[0][-1] else
                    "慢" if "sendevent /dev/input/event2" in 调用.args[0][-1] else "?" for 调用 in 设备.执行.call_args_list]

        # rc337：快手势捏两次就到最远，不用捏第三次。
        self.assertEqual(发了什么(3), ["快", "快"])
        # 上次没拉到底的重试改用原来的慢手势。
        设备._重试用旧捏合 = True
        self.assertEqual(发了什么(3), ["慢"] * 3)
        # 快手势写不进去：当场补抬指、换慢手势，以后也不再试快的。
        设备._重试用旧捏合 = False
        设备.执行.side_effect = lambda 参数, **_: (_ for _ in ()).throw(
            ADB错误("Invalid argument")) if "of=/dev/input/event2" in 参数[-1] else b""
        self.assertEqual(发了什么(2), ["快", "快", "慢", "慢"])      # 第 2 个「快」是补抬指
        self.assertEqual(发了什么(2), ["慢", "慢"])

    def test_Windows版BlueStacks保持旧缩放路径不发sendevent(self):
        for 平台, 路径 in (
            ("win32", r"C:\Program Files\BlueStacks_nxt\HD-Adb.exe"),
            ("darwin", "C:/BlueStacks/hd-adb.exe"),
        ):
            with self.subTest(平台=平台, 路径=路径):
                设备 = ADB设备操作类.__new__(ADB设备操作类)
                设备.adb路径 = 路径
                设备.设备序列号 = "emulator-5554"
                设备._验证目标 = mock.Mock()
                设备._验证输入前台 = mock.Mock()
                设备._是MuMu连接 = mock.Mock(return_value=False)
                设备._获取BlueStacks触摸事件设备 = mock.Mock(return_value=("/dev/input/event2", 32767, 32767))
                设备.执行 = mock.Mock(return_value=b"")
                with mock.patch("模块.ADB设备操作类.sys.platform", 平台), mock.patch("time.sleep"):
                    self.assertTrue(设备.游戏内拉远视距(次数=2))
                设备._获取BlueStacks触摸事件设备.assert_not_called()
                for 调用 in 设备.执行.call_args_list:
                    self.assertEqual(调用.args[0], ["shell", "input", "keyevent", "135"])

    def test_视觉验证识别缩小生效与未生效重试上限(self):
        图原 = _造纹理测试图(缩放比=1.0)
        图缩小 = _造纹理测试图(缩放比=0.68)

        ok, 详情 = 任务上下文.评估拉远视距视觉效果(图原, 图缩小)
        self.assertTrue(ok, 详情)
        self.assertIn("视觉缩放比=", 详情)

        ok_same, 详情_same = 任务上下文.评估拉远视距视觉效果(图原, 图原.copy())
        self.assertFalse(ok_same, 详情_same)

        # 1) 首轮未缩小、第二轮缩小 -> 重试后返回 True 且日志写“已确认生效”
        日志1 = []
        ctx1 = 任务上下文.__new__(任务上下文)
        ctx1.设备 = SimpleNamespace(游戏内拉远视距=mock.Mock(return_value=True))
        ctx1.op = SimpleNamespace(
            设备=ctx1.设备,
            获取屏幕图像cv=mock.Mock(side_effect=[图原, 图原.copy(), 图原, 图缩小]),
        )
        ctx1.置脚本状态 = lambda s, *a, **k: 日志1.append(str(s))
        ctx1.脚本延时 = mock.Mock()
        ctx1.识图引擎 = None
        self.assertTrue(ctx1.游戏内拉远视距(次数=2, 最大重试次数=2))
        self.assertEqual(ctx1.设备.游戏内拉远视距.call_count, 2)
        self.assertTrue(any("已确认生效" in m for m in 日志1), 日志1)

        # 2) 持续未缩小达到重试上限 -> 返回 False 且日志如实写“未生效”
        日志2 = []
        ctx2 = 任务上下文.__new__(任务上下文)
        ctx2.设备 = SimpleNamespace(游戏内拉远视距=mock.Mock(return_value=True))
        ctx2.op = SimpleNamespace(
            设备=ctx2.设备,
            获取屏幕图像cv=mock.Mock(return_value=图原.copy()),
        )
        ctx2.置脚本状态 = lambda s, *a, **k: 日志2.append(str(s))
        ctx2.脚本延时 = mock.Mock()
        ctx2.识图引擎 = None
        self.assertFalse(ctx2.游戏内拉远视距(次数=2, 最大重试次数=2))
        self.assertEqual(ctx2.设备.游戏内拉远视距.call_count, 3)
        self.assertTrue(any("未生效" in m for m in 日志2), 日志2)
        self.assertFalse(any("已确认生效" in m for m in 日志2), 日志2)


if __name__ == "__main__":
    unittest.main()

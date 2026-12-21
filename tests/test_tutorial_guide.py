"""rc171：大本营升级后的剧情引导识别与安全推进。

rc170 11:25–11:33 实机现场（样本均为 800×600 参考画布）：
- tutorial_arrow_hud_hidden_rc170：镜头拉近、HUD 全部隐藏、橙色箭头指向建筑工人小屋；
- tutorial_dialog_builder_rc170 / tutorial_dialog_sound_rc170：两段人物对话；
- tutorial_cutscene_rc170：宽银幕过场动画（不点击、不跳过）；
- th_upgraded_panel_rc170：“大本营已升级！”面板，只允许点右上角红色 X；
- tutorial_arrow_hud_visible_rc170：面板关闭后 HUD 已恢复的主页，不属于引导。
"""
from __future__ import annotations

import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

import cv2

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.剧情引导识别 import 主界面HUD可见, 识别剧情引导

样本目录 = Path(__file__).resolve().parent / "fixtures"


def 读样本(名称: str):
    图像 = cv2.imread(str(样本目录 / f"{名称}.png"))
    assert 图像 is not None, 名称
    return 图像


class 剧情引导识别测试(unittest.TestCase):
    def test_引导箭头点击箭头指向的建筑(self):
        结果 = 识别剧情引导(读样本("tutorial_arrow_hud_hidden_rc170"))
        self.assertEqual(结果["类型"], "引导箭头")
        x, y = 结果["点击点"]
        # 箭头尖端约在 (400,271)，建筑工人小屋在其正下方 (400,~330)。
        self.assertLessEqual(abs(x - 400), 6)
        self.assertTrue(290 <= y <= 345, y)

    def test_两段剧情对话点击气泡本身(self):
        for 名称 in ("tutorial_dialog_builder_rc170", "tutorial_dialog_sound_rc170"):
            with self.subTest(名称=名称):
                结果 = 识别剧情引导(读样本(名称))
                self.assertEqual(结果["类型"], "剧情对话")
                x, y = 结果["点击点"]
                左, 上, 宽, 高 = 结果["区域"]
                self.assertTrue(左 < x < 左 + 宽 and 上 < y < 上 + 高)
                self.assertTrue(160 <= x <= 410 and 285 <= y <= 400)

    def test_过场动画不给点击点(self):
        结果 = 识别剧情引导(读样本("tutorial_cutscene_rc170"))
        self.assertEqual(结果["类型"], "过场动画")
        self.assertIsNone(结果["点击点"])

    def test_大本营升级完成面板只点红色X(self):
        结果 = 识别剧情引导(读样本("th_upgraded_panel_rc170"))
        self.assertEqual(结果["类型"], "大本营升级完成")
        x, y = 结果["点击点"]
        # 1920×1080 原图 X 中心约 (1456,456) → 800×600 (607,253)。
        self.assertLessEqual(abs(x - 607), 6)
        self.assertLessEqual(abs(y - 253), 6)

    def test_原始分辨率截图也能识别(self):
        原图 = cv2.resize(读样本("tutorial_dialog_sound_rc170"), (1920, 1080))
        结果 = 识别剧情引导(原图)
        self.assertEqual(结果["类型"], "剧情对话")

    def test_箭头指向底部信息条或角落时不点击(self):
        import numpy as np

        原图 = 读样本("tutorial_arrow_hud_hidden_rc170")
        # 原箭头尖端约 (400,271)。整体下移 180px：尖端约 y=451，落到
        # HUD 隐藏时建筑信息条（升级/加速/宝石按钮）所在行。
        for 名称, dx, dy in (("信息条行", 0, 180), ("左下角", -290, 120), ("右侧角落", 300, 0)):
            with self.subTest(位置=名称):
                矩阵 = np.float32([[1, 0, dx], [0, 1, dy]])
                平移 = cv2.warpAffine(原图, 矩阵, (800, 600), borderMode=cv2.BORDER_REPLICATE)
                self.assertIsNone(识别剧情引导(平移))
        # 仍在战场中部的轻微平移照常识别，且点击点受限。
        平移 = cv2.warpAffine(原图, np.float32([[1, 0, 0], [0, 1, 60]]), (800, 600),
                            borderMode=cv2.BORDER_REPLICATE)
        结果 = 识别剧情引导(平移)
        self.assertEqual(结果["类型"], "引导箭头")
        self.assertLessEqual(结果["点击点"][1], 440)

    def test_对话气泡点击点落到信息条或角落时不点击(self):
        import numpy as np

        原图 = 读样本("tutorial_dialog_builder_rc170")
        # 实机气泡点击点 (283,341)；平移后中心落到 y>440 / x<130 / x>670。
        for 名称, dx, dy in (("信息条行", 0, 110), ("左侧角落", -160, 0), ("右侧角落", 400, 0)):
            with self.subTest(位置=名称):
                平移 = cv2.warpAffine(
                    原图, np.float32([[1, 0, dx], [0, 1, dy]]), (800, 600),
                    borderMode=cv2.BORDER_REPLICATE,
                )
                self.assertIsNone(识别剧情引导(平移))
        平移 = cv2.warpAffine(原图, np.float32([[1, 0, 40], [0, 1, 40]]), (800, 600),
                            borderMode=cv2.BORDER_REPLICATE)
        结果 = 识别剧情引导(平移)
        self.assertEqual(结果["类型"], "剧情对话")
        self.assertEqual(结果["点击点"], (323, 381))

    def test_HUD可见的主页箭头不属于引导(self):
        图像 = 读样本("tutorial_arrow_hud_visible_rc170")
        self.assertTrue(主界面HUD可见(图像))
        self.assertIsNone(识别剧情引导(图像))
        # 显式开启 允许HUD可见=True 时可识别新功能/新建筑解锁教学箭头（2026-12-21 夜世界6本奥仔哨站同类）
        解锁结果 = 识别剧情引导(图像, 允许HUD可见=True)
        self.assertIsNotNone(解锁结果)
        self.assertEqual(解锁结果["类型"], "解锁引导箭头")
        self.assertFalse(主界面HUD可见(读样本("tutorial_arrow_hud_hidden_rc170")))

    def test_深色背景极短对白气泡也能识别(self):
        """2026-12-21 夜世界6本奥仔教学实机：深色夜世界背景 + 奥仔仅说「......」的白色气泡。"""
        import numpy as np

        画面 = np.full((600, 800, 3), (45, 35, 25), dtype=np.uint8)
        # 绘制带左侧尖尾、外框填充率约 0.71 的白色对话气泡（类似奥仔/建筑大师气泡）
        cv2.rectangle(画面, (190, 290), (400, 392), (252, 252, 252), -1)
        尖尾 = np.array([[166, 330], [190, 315], [190, 355]], dtype=np.int32)
        cv2.fillPoly(画面, [尖尾], (252, 252, 252))
        # 写入极短省略号（像素极少）
        for i in range(6):
            cv2.circle(画面, (275 + i * 7, 342), 2, (40, 40, 40), -1)
        结果 = 识别剧情引导(画面, 允许HUD可见=True)
        self.assertIsNotNone(结果)
        self.assertEqual(结果["类型"], "剧情对话")
        x, y = 结果["点击点"]
        self.assertTrue(200 <= x <= 380 and 300 <= y <= 385)

    def test_其他实机样本不误报(self):
        剧情样本 = {
            "tutorial_arrow_hud_hidden_rc170",
            "tutorial_arrow_hud_visible_rc170",
            "tutorial_dialog_builder_rc170",
            "tutorial_dialog_sound_rc170",
            "tutorial_cutscene_rc170",
            "th_upgraded_panel_rc170",
        }
        已检查 = 0
        for 路径 in sorted(样本目录.rglob("*.png")):
            if 路径.stem in 剧情样本:
                continue
            图像 = cv2.imread(str(路径))
            if 图像 is None or min(图像.shape[:2]) < 300:
                continue
            已检查 += 1
            with self.subTest(样本=路径.name):
                self.assertIsNone(识别剧情引导(图像))
                self.assertIsNone(识别剧情引导(图像, 允许HUD可见=True))
        self.assertGreaterEqual(已检查, 15)


class 推进剧情引导测试(unittest.TestCase):
    def _上下文(self, 帧序列, OCR文本="大本营已升级！"):
        上下文 = 任务上下文.__new__(任务上下文)
        帧 = list(帧序列)

        def 截图(*_参数, **_关键字):
            return 帧.pop(0) if len(帧) > 1 else 帧[0]

        上下文.op = Mock()
        上下文.op.获取屏幕图像cv = Mock(side_effect=截图)
        上下文.日志 = []
        上下文.置脚本状态 = lambda 文本, *_a, **_k: 上下文.日志.append(文本)
        上下文.脚本延时 = Mock()
        上下文.点击已确认安全按钮 = Mock(return_value=True)
        上下文.点击 = Mock(return_value=True)
        上下文.停止事件 = threading.Event()
        上下文._战斗中 = False
        if isinstance(OCR文本, Exception):
            上下文.获取OCR引擎 = Mock(return_value=Mock(side_effect=OCR文本))
        else:
            上下文.获取OCR引擎 = Mock(
                return_value=Mock(return_value=([[[[0, 0]], OCR文本, 0.99]], None))
            )
        上下文.是否内存异常 = lambda _异常: False
        上下文.触发内存保护 = Mock()
        return 上下文

    def test_箭头两帧一致才点击(self):
        箭头 = 读样本("tutorial_arrow_hud_hidden_rc170")
        上下文 = self._上下文([箭头, 箭头])
        self.assertIs(上下文.推进剧情引导(), True)
        # 箭头走带宝石保护的普通点击，不绕过鼠标层安全回调。
        上下文.点击已确认安全按钮.assert_not_called()
        上下文.点击.assert_called_once()
        self.assertTrue(上下文.点击.call_args.kwargs.get("是否精确点击"))
        x, y = 上下文.点击.call_args.args[:2]
        self.assertLessEqual(abs(x - 400), 6)
        self.assertTrue(any("引导箭头" in 项 for 项 in 上下文.日志))

    def test_解锁引导箭头连续推进与同位防死循环(self):
        """箭头 -> 对白 -> 结束能一口气走完；同一位置箭头不动时最多点 2 次自动冷却。"""
        箭头 = 读样本("tutorial_arrow_hud_visible_rc170")
        对白 = 读样本("tutorial_dialog_builder_rc170")
        普通主页 = 读样本("coc_army_config_live_ui")

        # 1) 连续走完：箭头(2帧确认) -> 对白(2帧确认) -> 结束(1帧)
        ctx = self._上下文([箭头, 箭头, 对白, 对白, 普通主页])
        步数 = ctx.推进连续剧情引导(最多步数=8, 允许HUD可见=True)
        self.assertEqual(步数, 2)
        self.assertEqual(ctx.点击.call_count, 2)

        # 2) 同位箭头原地不动：最多点 2 次，第 3 次自动跳过防死循环
        ctx2 = self._上下文([箭头] * 10)
        步数2 = ctx2.推进连续剧情引导(最多步数=8, 允许HUD可见=True)
        self.assertEqual(步数2, 2)
        self.assertEqual(ctx2.点击.call_count, 2)

    def test_第二帧已变化时不点击(self):
        上下文 = self._上下文([
            读样本("tutorial_arrow_hud_hidden_rc170"),
            读样本("tutorial_arrow_hud_visible_rc170"),
        ])
        self.assertFalse(上下文.推进剧情引导())
        上下文.点击已确认安全按钮.assert_not_called()
        上下文.点击.assert_not_called()

    def test_对话框点击气泡(self):
        对话 = 读样本("tutorial_dialog_builder_rc170")
        上下文 = self._上下文([对话, 对话])
        self.assertIs(上下文.推进剧情引导(), True)
        上下文.点击已确认安全按钮.assert_not_called()
        self.assertEqual(上下文.点击.call_args.args[:2], (283, 341))

    def test_过场动画只等待不点击(self):
        过场 = 读样本("tutorial_cutscene_rc170")
        上下文 = self._上下文([过场, 过场])
        self.assertFalse(上下文.推进剧情引导())
        上下文.点击已确认安全按钮.assert_not_called()
        上下文.点击.assert_not_called()
        self.assertTrue(any("不点击跳过" in 项 for 项 in 上下文.日志))

    def test_升级完成面板需标题文字确认后只点X(self):
        面板 = 读样本("th_upgraded_panel_rc170")
        上下文 = self._上下文([面板, 面板])
        self.assertIs(上下文.推进剧情引导(), True)
        上下文.点击.assert_not_called()
        x, y = 上下文.点击已确认安全按钮.call_args.args[:2]
        self.assertLessEqual(abs(x - 607), 6)
        self.assertLessEqual(abs(y - 253), 6)

        for 文本 in ("限时优惠", RuntimeError("OCR不可用")):
            with self.subTest(OCR=文本):
                上下文 = self._上下文([面板, 面板], OCR文本=文本)
                self.assertFalse(上下文.推进剧情引导())
                上下文.点击已确认安全按钮.assert_not_called()
                上下文.点击.assert_not_called()

    def test_普通主页与战斗中都不点击(self):
        主页 = 读样本("tutorial_arrow_hud_visible_rc170")
        上下文 = self._上下文([主页, 主页])
        self.assertFalse(上下文.推进剧情引导())
        箭头 = 读样本("tutorial_arrow_hud_hidden_rc170")
        上下文 = self._上下文([箭头, 箭头])
        上下文._战斗中 = True
        self.assertFalse(上下文.推进剧情引导())
        上下文.停止事件.set()
        上下文._战斗中 = False
        self.assertFalse(上下文.推进剧情引导())
        上下文.点击已确认安全按钮.assert_not_called()
        上下文.点击.assert_not_called()

    def test_点击被宝石保护层拒绝时不计为推进(self):
        对话 = 读样本("tutorial_dialog_builder_rc170")
        上下文 = self._上下文([对话, 对话])
        上下文.点击 = Mock(return_value=False)
        self.assertFalse(上下文.推进剧情引导())
        上下文.点击.assert_called_once()
        上下文.点击已确认安全按钮.assert_not_called()
        self.assertTrue(any("未被执行" in 项 for 项 in 上下文.日志))
        self.assertEqual(getattr(上下文, "_剧情引导点击记录", []), [])

    def test_点击次数受时间窗口限流(self):
        对话 = 读样本("tutorial_dialog_sound_rc170")
        上下文 = self._上下文([对话])
        次数 = 0
        for _ in range(12):
            if 上下文.推进剧情引导() is True:
                次数 += 1
        self.assertEqual(次数, 任务上下文.剧情引导窗口最多点击)
        self.assertTrue(any("停止自动推进" in 项 for 项 in 上下文.日志))


class 回营等待接入剧情引导测试(unittest.TestCase):
    def test_回营点击后画面未知时交给剧情引导推进(self):
        import numpy as np

        from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务

        停止 = threading.Event()
        推进次数 = {"n": 0}

        def 推进剧情引导():
            推进次数["n"] += 1
            if 推进次数["n"] >= 2:
                停止.set()
                return False
            return True

        匹配次数 = {"n": 0}

        class 匹配器:
            def 执行匹配(self, _图像, _模板, **_参数):
                匹配次数["n"] += 1
                # 只有第一轮看到结算页回营按钮；回营后画面变为剧情引导。
                return (匹配次数["n"] == 1), (400, 520), None

        上下文 = Mock()
        上下文.停止事件 = 停止
        上下文.op.获取屏幕图像cv = Mock(return_value=np.zeros((600, 800, 3), np.uint8))
        上下文._已确认进入战斗 = False
        上下文._启动时已有战斗 = False
        上下文._获取点击页面识别器 = None
        上下文.设置运行节流场景 = None
        上下文.点击已确认安全按钮 = Mock(return_value=True)
        上下文.推进剧情引导 = Mock(side_effect=推进剧情引导)

        任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
        任务.模板识别 = 匹配器()
        任务.回营模板 = "回营.bmp"
        任务.回营按钮相似度阈值 = 0.8
        任务._画面仍在战斗 = Mock(return_value=False)
        任务._结果页按钮可信 = Mock(return_value=True)
        任务._复核最终结算页证据 = Mock(return_value=True)
        任务.记录战斗结果 = Mock(return_value=True)
        任务.等待主界面就绪 = Mock(return_value=False)

        self.assertFalse(任务.等待回营地按钮出现(上下文))
        self.assertEqual(上下文.推进剧情引导.call_count, 2)
        上下文.点击已确认安全按钮.assert_called_once_with(400, 520)

    def test_安全待命接入剧情引导且满仓只读待命不推进(self):
        import inspect

        from 线程.自动化机器人 import 自动化机器人

        待命源码 = inspect.getsource(自动化机器人._安全待命单次)
        self.assertIn("推进剧情引导", 待命源码)
        self.assertIn("if 允许断线重连 and callable(推进剧情)", 待命源码)


if __name__ == "__main__":
    unittest.main()

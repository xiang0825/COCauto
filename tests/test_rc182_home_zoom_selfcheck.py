"""rc182 实机：人工输入与机器人拖动重叠后游戏触控卡住，主页/进攻视角被拉近，
双指捏合只会平移 → 搜敌连续“未识别到资源建筑”。进攻前视距自检必须：
已在最远视距不动；拉近时捏合拉远；捏合无效时（受冷却限制）切后台重置触控再拉远；
只认新帧外围地形；不在主世界主页不动；绝不点击。"""
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import cv2

from 任务流程.基础任务框架 import 任务上下文
from 模块.ADB设备操作类 import ADB设备操作类

夹具 = Path(__file__).parent / "fixtures"


def _图(名):
    图 = cv2.imread(str(夹具 / 名))
    assert 图 is not None, 名
    return 图


拉近 = "home_zoomed_in_rc182.png"
拉近边缘 = "home_zoomed_in_edge_rc182.png"
最远 = "home_max_zoom_rc182.png"


def _上下文(帧序列, *, 主页=True, 重置结果=(True, "ok")):
    ctx = object.__new__(任务上下文)
    ctx.停止事件 = threading.Event()
    ctx._宝石保护已触发 = False
    ctx._内存保护已触发 = False
    ctx.日志 = []
    ctx.置脚本状态 = lambda m, *a, **k: ctx.日志.append(str(m))
    ctx.脚本延时 = lambda *a, **k: None
    帧 = [_图(n) for n in 帧序列]
    状态 = {"i": 0}

    def 截图(*a, **k):
        i = min(状态["i"], len(帧) - 1)
        状态["i"] += 1
        return 帧[i]

    ctx.op = SimpleNamespace(获取屏幕图像cv=截图, 点击=MagicMock())
    ctx.设备 = SimpleNamespace(重置游戏触控状态=MagicMock(return_value=重置结果))
    ctx.识别点击画面 = lambda 强制=True: SimpleNamespace(
        页面="主世界主页" if 主页 else "未知", 世界="主世界" if 主页 else "未知", 可信度=0.9
    )
    ctx.游戏内拉远视距 = MagicMock(return_value=True)
    return ctx


class 夹具判据测试(unittest.TestCase):
    def test_外围地形判据区分最远与拉近(self):
        self.assertTrue(任务上下文.评估最远视距外围地形(_图(最远))[0])
        for 名 in (拉近, 拉近边缘):
            已达, 详情 = 任务上下文.评估最远视距外围地形(_图(名))
            self.assertFalse(已达, 名)
            self.assertFalse(任务上下文.镜头位于地图左上角外围(详情), 名)


class 进攻前视距自检测试(unittest.TestCase):
    def test_已在最远视距不做任何手势(self):
        ctx = _上下文([最远])
        self.assertTrue(ctx.确保主页最远视距())
        ctx.游戏内拉远视距.assert_not_called()
        ctx.设备.重置游戏触控状态.assert_not_called()
        ctx.op.点击.assert_not_called()

    def test_拉近时捏合拉远成功不重置触控(self):
        ctx = _上下文([拉近, 最远])
        self.assertTrue(ctx.确保主页最远视距())
        ctx.游戏内拉远视距.assert_called_once()
        ctx.设备.重置游戏触控状态.assert_not_called()

    def test_捏合无效时重置触控后再拉远且冷却内不重复重置(self):
        ctx = _上下文([拉近, 拉近边缘, 最远])
        self.assertTrue(ctx.确保主页最远视距())
        ctx.设备.重置游戏触控状态.assert_called_once()
        self.assertEqual(ctx.游戏内拉远视距.call_count, 2)
        self.assertTrue(any("触控状态卡住" in m for m in ctx.日志))

        ctx2 = _上下文([拉近, 拉近边缘])
        ctx2._主页视距触控重置时间 = ctx._主页视距触控重置时间
        self.assertFalse(ctx2.确保主页最远视距())
        ctx2.设备.重置游戏触控状态.assert_not_called()
        self.assertTrue(any("冷却中" in m for m in ctx2.日志))

    def test_多尺度缩放比误判不算成功_只认新帧外围地形(self):
        # 触控卡住时 游戏内拉远视距 可能因平移被误读为 0.25 缩放而返回 True。
        ctx = _上下文([拉近, 拉近边缘, 拉近边缘], 重置结果=(False, "游戏不在前台"))
        ctx.游戏内拉远视距.return_value = True
        self.assertFalse(ctx.确保主页最远视距())

    def test_不在主世界主页不发手势(self):
        ctx = _上下文([拉近], 主页=False)
        self.assertFalse(ctx.确保主页最远视距())
        ctx.游戏内拉远视距.assert_not_called()
        ctx.设备.重置游戏触控状态.assert_not_called()

    def test_宝石保护或停止时不动(self):
        ctx = _上下文([拉近])
        ctx._宝石保护已触发 = True
        self.assertFalse(ctx.确保主页最远视距())
        ctx = _上下文([拉近])
        ctx.停止事件.set()
        self.assertFalse(ctx.确保主页最远视距())
        ctx.游戏内拉远视距.assert_not_called()


class 触控重置次数上限测试(unittest.TestCase):
    """独立复审：触控重置只有 30 分钟冷却，没有会话上限，也不会在无效时停用。"""

    def test_连续两次重置无效后本会话停用且不再切后台(self):
        ctx = _上下文([拉近, 拉近边缘, 拉近边缘])
        self.assertFalse(ctx.确保主页最远视距())
        self.assertEqual(ctx.设备.重置游戏触控状态.call_count, 1)
        self.assertFalse(getattr(ctx, "_主页视距触控重置已禁用", False))
        for _ in range(3):
            ctx._主页视距触控重置时间 = -1e12  # 跳过冷却，只检验次数逻辑
            self.assertFalse(ctx.确保主页最远视距())
        self.assertEqual(ctx.设备.重置游戏触控状态.call_count, 2)
        self.assertTrue(ctx._主页视距触控重置已禁用)
        self.assertTrue(any("本会话停用触控重置" in m for m in ctx.日志))

    def test_重置本身失败也计为无效(self):
        ctx = _上下文([拉近, 拉近边缘], 重置结果=(False, "游戏不在前台"))
        ctx.确保主页最远视距()
        ctx._主页视距触控重置时间 = -1e12
        ctx.确保主页最远视距()
        ctx._主页视距触控重置时间 = -1e12
        ctx.确保主页最远视距()
        self.assertEqual(ctx.设备.重置游戏触控状态.call_count, 2)
        self.assertTrue(ctx._主页视距触控重置已禁用)

    def test_每会话最多三次重置(self):
        ctx = _上下文([拉近, 拉近边缘])
        # 每次重置都“有效”（之后首帧仍拉近只是为了重复走到重置分支）：用补丁让结果判定为已修复。
        已修复序列 = iter([True, True, True])
        原记录 = ctx._记录触控重置结果
        ctx._记录触控重置结果 = lambda 已修复, 详情: 原记录(next(已修复序列, True), 详情)
        for _ in range(5):
            ctx._主页视距触控重置时间 = -1e12
            ctx.确保主页最远视距()
        self.assertEqual(ctx.设备.重置游戏触控状态.call_count, 3)
        self.assertTrue(ctx._主页视距触控重置已禁用)
        self.assertTrue(any("已达上限3次" in m for m in ctx.日志))


class 设备触控重置测试(unittest.TestCase):
    def _设备(self, 前台序列):
        设备 = object.__new__(ADB设备操作类)
        设备._目标包名 = "com.supercell.clashofclans"
        设备._验证目标 = MagicMock()
        设备._验证输入前台 = MagicMock()
        设备._输入显示参数 = lambda: []
        设备.执行 = MagicMock(return_value=b"")
        设备.打开应用 = MagicMock()
        设备.获取当前前台包名 = MagicMock(side_effect=list(前台序列))
        return 设备

    @patch("模块.ADB设备操作类.time.sleep", lambda *_: None)
    def test_游戏在前台时HOME后立即拉回且不结束进程(self):
        设备 = self._设备(["com.supercell.clashofclans", "com.supercell.clashofclans"])
        成功, _ = 设备.重置游戏触控状态()
        self.assertTrue(成功)
        命令 = [c.args[0] for c in 设备.执行.call_args_list]
        self.assertIn(["shell", "input", "keyevent", "3"], 命令)
        设备.打开应用.assert_called_once_with("com.supercell.clashofclans")
        for c in 命令:
            self.assertNotIn("force-stop", c)
            self.assertNotIn("kill", c)

    @patch("模块.ADB设备操作类.time.sleep", lambda *_: None)
    def test_游戏不在前台时不发HOME(self):
        设备 = self._设备(["com.bluestacks.launcher"])
        成功, 原因 = 设备.重置游戏触控状态()
        self.assertFalse(成功)
        设备.执行.assert_not_called()
        设备.打开应用.assert_not_called()


if __name__ == "__main__":
    unittest.main()

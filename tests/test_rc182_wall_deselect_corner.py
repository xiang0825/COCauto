"""rc182 实机：夜世界刷墙后镜头在最远视距但被平移到地图左上角，城墙选中取消不了 → 世界入口每轮被拒（停摆 20+ 分钟）。"""
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import cv2

from 任务流程.建造菜单公共 import _镜头位于地图左上角外围, 选墙后复位视距并取消选中

夹具 = Path(__file__).parent / "fixtures"


def _上下文(图名, 拉远结果):
    图 = cv2.imread(str(夹具 / 图名))
    assert 图 is not None
    ctx = SimpleNamespace(
        停止事件=threading.Event(),
        页面恢复失败=False,
        _宝石保护已触发=False,
        刷墙安全中止=False,
        _城墙选中未取消=True,
        op=MagicMock(),
        点击记录=[],
        日志=[],
    )
    ctx.op.获取屏幕图像cv.return_value = 图
    ctx.置脚本状态 = lambda m, *a, **k: ctx.日志.append(str(m))
    ctx.识别点击画面 = lambda 强制=True: SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.95)
    ctx.游戏内拉远视距 = lambda 次数=5: 拉远结果
    ctx.点击 = lambda x, y, 延时=0, 是否精确点击=False: ctx.点击记录.append((x, y)) or True
    ctx.安全返回键 = MagicMock(return_value=False)
    return ctx


class 角落镜头取消城墙选中测试(unittest.TestCase):
    def test_角落判据(self):
        self.assertTrue(_镜头位于地图左上角外围("外围地形占比 上=0.90 左=0.96 左下=0.88 右=0.15"))
        self.assertFalse(_镜头位于地图左上角外围("外围地形占比 上=0.01 左=0.03 左下=0.34 右=0.03"))
        self.assertFalse(_镜头位于地图左上角外围("外围地形占比 上=0.90 左=0.20 左下=0.30 右=0.15"))

    def test_拉远未确认但镜头在角落时在上方纯外围地形取消选中(self):
        ctx = _上下文("night_wall_selected_corner_rc182.png", 拉远结果=False)
        选墙后复位视距并取消选中(ctx, "切换世界前", 检查刷墙中止=False)
        self.assertEqual(len(ctx.点击记录), 1)
        x, y = ctx.点击记录[0]
        self.assertLess(y, 90)
        self.assertTrue(130 <= x <= 460)
        self.assertFalse(ctx._城墙选中未取消)

    def test_镜头对着基地时仍不点击(self):
        ctx = _上下文("night_wall_selected_base_rc182.png", 拉远结果=False)
        选墙后复位视距并取消选中(ctx, "切换世界前", 检查刷墙中止=False)
        self.assertEqual(ctx.点击记录, [])
        self.assertTrue(ctx._城墙选中未取消)

    def test_拉远已确认但未见左右地形且镜头对着基地仍不点击(self):
        # night_wall_selected_base_rc182.png 实为夜世界二阶段山洞灰蓝岩画面（rock=0.612），
        # rc184/rc185 在「夜世界刷墙」场景允许命中安全山洞岩空白点取消选中；
        # 非夜世界二阶段场景（如主世界刷墙）仍严格不点击。
        ctx_main = _上下文("night_wall_selected_base_rc182.png", 拉远结果=True)
        选墙后复位视距并取消选中(ctx_main, "主世界刷墙", 检查刷墙中止=False)
        self.assertEqual(ctx_main.点击记录, [])
        self.assertTrue(ctx_main._城墙选中未取消)

        ctx_bb = _上下文("night_wall_selected_base_rc182.png", 拉远结果=True)
        选墙后复位视距并取消选中(ctx_bb, "夜世界刷墙", 检查刷墙中止=False)
        self.assertEqual(len(ctx_bb.点击记录), 1)
        self.assertFalse(ctx_bb._城墙选中未取消)


if __name__ == "__main__":
    unittest.main()


class 角落镜头拉远确认测试(unittest.TestCase):
    """rc182 实机：镜头在角落时启动拉远永远“未生效”，启动护栏直接停止整个会话。"""

    def _拉远(self, 前图, 后图):
        from unittest.mock import Mock

        from 任务流程.基础任务框架 import 任务上下文

        日志 = []
        ctx = 任务上下文.__new__(任务上下文)
        ctx.设备 = SimpleNamespace(游戏内拉远视距=Mock(return_value=True))
        ctx.op = SimpleNamespace(设备=ctx.设备, 获取屏幕图像cv=Mock(side_effect=[前图, 后图] * 3))
        ctx.置脚本状态 = lambda s, *a, **k: 日志.append(str(s))
        ctx.脚本延时 = Mock()
        ctx.识图引擎 = None
        return ctx.游戏内拉远视距(次数=5), 日志

    def test_角落最远视距捏合无变化判成功(self):
        图 = cv2.imread(str(夹具 / "night_wall_selected_corner_rc182.png"))
        成功, 日志 = self._拉远(图, 图.copy())
        self.assertTrue(成功, 日志)
        self.assertTrue(any("镜头位于地图角落" in m for m in 日志), 日志)

    def test_拉近到村庄上缘的森林帧不按角落放行(self):
        图 = cv2.imread(str(夹具 / "rc179_zoom" / "home_zoomed_top_forest.jpg"))
        self.assertIsNotNone(图)
        成功, 日志 = self._拉远(图, 图.copy())
        self.assertFalse(成功, 日志)

    def test_对着基地的帧不按角落放行(self):
        图 = cv2.imread(str(夹具 / "night_wall_selected_base_rc182.png"))
        成功, _ = self._拉远(图, 图.copy())
        self.assertFalse(成功)

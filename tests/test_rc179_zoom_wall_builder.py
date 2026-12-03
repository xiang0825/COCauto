"""rc179 复审追加：
1) 【发布阻断】相机已在最远视距时拉远“无变化”不能判失败——用新帧外围地形特征确认；
   回归帧来自实机 01:07（r2）与 phase7 17:21 两次登录卡死现场。
2) 主/夜刷墙打开建造菜单前预检空闲建筑工人，全忙直接跳过（城墙戒指不用）。
3) 建造菜单选墙后游戏会把镜头拉近到墙上，结束后必须拉回最远视距并确认。
"""

from __future__ import annotations

import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文, 基础任务
from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务

_夹具 = Path(__file__).resolve().parent / "fixtures" / "rc179_zoom"


def _图(名称: str) -> np.ndarray:
    图 = cv2.imread(str(_夹具 / 名称))
    assert 图 is not None, 名称
    return 图


def _ocr项(x1, y1, x2, y2, 文本, 置信度=0.95):
    return [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 文本, 置信度]


def _缩放上下文(帧序列):
    日志: list[str] = []
    ctx = 任务上下文.__new__(任务上下文)
    ctx.设备 = SimpleNamespace(游戏内拉远视距=Mock(return_value=True))
    ctx.op = SimpleNamespace(设备=ctx.设备, 获取屏幕图像cv=Mock(side_effect=list(帧序列)))
    ctx.置脚本状态 = lambda s, *a, **k: 日志.append(str(s))
    ctx.脚本延时 = Mock()
    ctx.识图引擎 = None  # 旧“不用拉远视距”模板在 16:9 下本就不匹配
    return ctx, 日志


# ---------------------------------------------------------------- 1) 最远视距
class Test1最远视距新帧特征(unittest.TestCase):
    最远帧 = (
        "home_max_phase7_a.jpg",
        "home_max_phase7_b.jpg",
        "home_max_0107_a.jpg",
        "home_max_0107_b.jpg",
        "home_max_0107_popup.jpg",
        "night_max_a.jpg",
        "night_max_b.jpg",
        "night_max_pine_reload.jpg",  # r3 实机：重连后夜世界松林场景
        "home_max_panned_wall_selected.jpg",  # r3 实机：最远视距但画面平移、上方是村庄
    )
    非最远帧 = (
        "home_zoomed_in.jpg",
        "home_zoomed_wall.jpg",
        "home_zoomed_sea_edge.jpg",  # 拉近到海边：只有左/下有海水
        "home_zoomed_top_forest.jpg",  # r3 实机：选墙后拉近到村庄上缘，只有上/左有森林
        "night_zoomed_in.jpg",
        "night_zoomed_mid.jpg",
    )

    def test_实机最远视距帧外围地形命中(self):
        for 名称 in self.最远帧:
            with self.subTest(名称):
                命中, 详情 = 任务上下文.评估最远视距外围地形(_图(名称))
                self.assertTrue(命中, 详情)

    def test_拉近帧外围地形不命中(self):
        for 名称 in self.非最远帧:
            with self.subTest(名称):
                命中, 详情 = 任务上下文.评估最远视距外围地形(_图(名称))
                self.assertFalse(命中, 详情)

    def test_无变化判定区分真实缩放(self):
        self.assertTrue(任务上下文.评估拉远前后画面无变化(
            _图("home_max_phase7_a.jpg"), _图("home_max_phase7_b.jpg"))[0])
        self.assertFalse(任务上下文.评估拉远前后画面无变化(
            _图("home_zoomed_in.jpg"), _图("home_max_0107_a.jpg"))[0])

    def _断言最远视距无变化视为成功(self, 前, 后):
        ctx, 日志 = _缩放上下文([_图(前), _图(后)])
        self.assertTrue(ctx.游戏内拉远视距(次数=5), 日志)
        self.assertEqual(ctx.设备.游戏内拉远视距.call_count, 1)
        self.assertTrue(any("已在最远视距" in m for m in 日志), 日志)
        self.assertFalse(any("未生效" in m for m in 日志), 日志)

    def test_phase7现场_已在最远视距拉远无变化判成功(self):
        self._断言最远视距无变化视为成功("home_max_phase7_a.jpg", "home_max_phase7_b.jpg")

    def test_0107现场_已在最远视距拉远无变化判成功(self):
        self._断言最远视距无变化视为成功("home_max_0107_a.jpg", "home_max_0107_b.jpg")

    def test_夜世界最远视距拉远无变化判成功(self):
        self._断言最远视距无变化视为成功("night_max_a.jpg", "night_max_b.jpg")

    def test_重连后夜世界松林场景最远视距判成功(self):
        self._断言最远视距无变化视为成功("night_max_pine_reload.jpg", "night_max_pine_reload.jpg")

    def test_外围地形空白点只在最远视距帧返回且整块是地形(self):
        for 名称 in self.最远帧:
            with self.subTest(名称):
                图 = _图(名称)
                点 = 任务上下文.查找外围地形空白点(图)
                self.assertIsNotNone(点)
                地形, 有效 = 任务上下文._最远视距外围地形掩码(图)
                x, y = 点
                self.assertGreaterEqual(float(地形[y - 18:y + 18, x - 18:x + 18].mean()), 0.93)
                self.assertEqual(int(有效[y - 18:y + 18, x - 18:x + 18].min()), 1)
        for 名称 in ("home_zoomed_in.jpg", "night_zoomed_in.jpg"):
            with self.subTest(名称):
                self.assertIsNone(任务上下文.查找外围地形空白点(_图(名称)))

    def test_拉近状态下手势未生效仍判失败(self):
        帧 = _图("home_zoomed_in.jpg")
        ctx, 日志 = _缩放上下文([帧.copy() for _ in range(6)])
        self.assertFalse(ctx.游戏内拉远视距(次数=5, 最大重试次数=2))
        self.assertEqual(ctx.设备.游戏内拉远视距.call_count, 3)
        self.assertTrue(any("未见最远视距外围地形" in m for m in 日志), 日志)

    def test_拉近到海边手势未生效仍判失败(self):
        帧 = _图("home_zoomed_sea_edge.jpg")
        ctx, 日志 = _缩放上下文([帧.copy() for _ in range(6)])
        self.assertFalse(ctx.游戏内拉远视距(次数=5, 最大重试次数=2))

    def test_真实缩放仍走原视觉缩放比路径(self):
        ctx, 日志 = _缩放上下文([_图("home_zoomed_in.jpg"), _图("home_max_0107_a.jpg")])
        self.assertTrue(ctx.游戏内拉远视距(次数=5))
        self.assertTrue(any("已确认生效" in m for m in 日志), 日志)


# ---------------------------------------------------------------- 2)/3) 主世界刷墙
def _墙上下文():
    ctx = SimpleNamespace(
        机器人标志="robot_rc179",
        停止事件=threading.Event(),
        数据库=MagicMock(),
        op=SimpleNamespace(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)),
        ocr引擎=MagicMock(),
        模板识别=MagicMock(),
        状态日志=[],
        页面恢复失败=False,
        _最近资源识别成功=True,
        游戏内拉远视距=Mock(return_value=True),
    )
    ctx.置脚本状态 = lambda msg, *a, **kw: ctx.状态日志.append(str(msg))
    ctx.脚本延时 = lambda ms: None
    ctx.识别点击画面 = Mock(return_value=SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.9))
    ctx.安全返回键 = Mock(return_value=False)
    ctx.检查宝石商店危险页面 = Mock(return_value=True)
    return ctx


def _工人HUD(空闲, 总数):
    # 右下 HUD 区域内相对坐标：左侧建筑工人计数，右侧建筑学徒 0/1
    return [_ocr项(12, 40, 42, 56, f"{空闲}/{总数}"), _ocr项(70, 40, 96, 56, "0/1")]


class Test2主世界刷墙建筑工人预检(unittest.TestCase):
    def _任务(self, ctx, HUD):
        任务 = 城墙升级任务(ctx)
        任务.进入城墙界面 = Mock(return_value=True)
        任务.通过建造菜单选中城墙 = Mock(return_value=True)
        任务._升级已选中城墙 = Mock(return_value=True)
        补丁 = patch.object(基础任务, "执行OCR识别", return_value=HUD)
        补丁.start()
        self.addCleanup(补丁.stop)
        return 任务

    def test_全部忙碌时不打开建造菜单并清楚记录跳过(self):
        ctx = _墙上下文()
        任务 = self._任务(ctx, _工人HUD(0, 6))
        with patch("任务流程.升级城墙.更新家乡资源状态任务") as 资源任务:
            self.assertFalse(任务.刷一次墙())
        资源任务.assert_not_called()
        任务.通过建造菜单选中城墙.assert_not_called()
        self.assertTrue(ctx.刷墙无空闲建筑工人)
        self.assertTrue(any("建筑工人全部忙碌（0/6），跳过刷墙" in m for m in ctx.状态日志), ctx.状态日志)
        ctx.游戏内拉远视距.assert_not_called()

    def test_执行入口遇全忙只尝试一次即结束(self):
        ctx = _墙上下文()
        任务 = self._任务(ctx, _工人HUD(0, 6))
        任务.刷一次墙 = Mock(wraps=任务.刷一次墙)
        self.assertTrue(任务.执行(忽略开关=True))
        self.assertEqual(任务.刷一次墙.call_count, 1)
        self.assertTrue(any("刷墙结束：无空闲建筑工人" in m for m in ctx.状态日志), ctx.状态日志)

    def test_有空闲工人时放行(self):
        ctx = _墙上下文()
        任务 = self._任务(ctx, _工人HUD(1, 6))
        self.assertTrue(任务._检查主世界建筑工人空闲(ctx))
        self.assertFalse(ctx.刷墙无空闲建筑工人)

    def test_实机合并读数1斜60斜1解析为1空闲(self):
        # r3 实机 02:06：右下 HUD “1/6 0/1” 被 OCR 合并成一项“1/60/1”，旧解析器整项拒绝。
        from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
        for 文本, 期望 in (("1/60/1", (1, 6)), ("1/6 0/1", (1, 6)), ("0/60/1", (0, 6)), ("1/2 1/1", (1, 2))):
            with self.subTest(文本):
                self.assertEqual(
                    更新工人状态任务.解析工人计数([_ocr项(0, 0, 40, 16, 文本)], 0, None, 取最左=True), 期望
                )
        for 非法 in ("1/61", "12/6", "1/8"):
            with self.subTest(非法):
                with self.assertRaises(ValueError):
                    更新工人状态任务.解析工人计数([_ocr项(0, 0, 40, 16, 非法)], 0, None, 取最左=True)

    def test_合并读数全忙时跳过刷墙(self):
        ctx = _墙上下文()
        任务 = self._任务(ctx, [_ocr项(12, 40, 96, 56, "0/60/1")])
        self.assertFalse(任务._检查主世界建筑工人空闲(ctx))
        self.assertTrue(ctx.刷墙无空闲建筑工人)

    def test_首读失败时走增强OCR回退(self):
        ctx = _墙上下文()
        任务 = self._任务(ctx, [])
        with patch(
            "任务流程.建筑升级.更新工人状态.更新工人状态任务._放大工人区域OCR",
            return_value=[_ocr项(12, 40, 96, 56, "0/6 0/1")],
        ) as 增强:
            self.assertFalse(任务._检查主世界建筑工人空闲(ctx))
        增强.assert_called_once()

    def test_读不到计数时不误判忙碌(self):
        ctx = _墙上下文()
        任务 = self._任务(ctx, [_ocr项(10, 40, 60, 56, "建造")])
        self.assertIsNone(任务._检查主世界建筑工人空闲(ctx))
        self.assertFalse(ctx.刷墙无空闲建筑工人)


class Test3建造菜单选墙后复位视距(unittest.TestCase):
    def _跑一次(self, 升级结果, **上下文属性):
        ctx = _墙上下文()
        for k, v in 上下文属性.items():
            setattr(ctx, k, v)
        任务 = 城墙升级任务(ctx)
        任务.进入城墙界面 = Mock(return_value=True)
        任务._检查主世界建筑工人空闲 = Mock(return_value=True)
        任务.获取当前墙体资源 = Mock(return_value=(5_000_000, 5_000_000))
        任务.通过建造菜单选中城墙 = Mock(return_value=True)
        任务._升级已选中城墙 = Mock(return_value=升级结果)
        任务._安全关闭非城墙选中面板 = Mock(return_value=True)
        任务.生成城墙候选点 = Mock(return_value=[])
        任务.滑动屏幕 = Mock()
        with patch("任务流程.升级城墙.更新家乡资源状态任务") as 资源任务:
            资源任务.return_value.执行.return_value = True
            结果 = 任务.刷一次墙()
        return ctx, 结果

    def test_升级成功后拉回最远视距(self):
        ctx, 结果 = self._跑一次(True)
        self.assertTrue(结果)
        ctx.游戏内拉远视距.assert_called_once_with(次数=5)
        self.assertTrue(any("刷墙后已拉回最远视距" in m for m in ctx.状态日志), ctx.状态日志)

    def test_升级未提交也要复位视距(self):
        ctx, 结果 = self._跑一次(False)
        self.assertFalse(结果)
        ctx.游戏内拉远视距.assert_called_once_with(次数=5)

    def test_选中目标不是城墙改地图扫描前先复位视距(self):
        ctx, _ = self._跑一次(None)
        ctx.游戏内拉远视距.assert_called_once_with(次数=5)

    def test_复位未确认时如实记录(self):
        ctx, _ = self._跑一次(True, 游戏内拉远视距=Mock(return_value=False))
        self.assertTrue(any("视距复位未确认" in m for m in ctx.状态日志), ctx.状态日志)

    def test_复位后点外围地形取消城墙选中(self):
        ctx = _墙上下文()
        ctx.op = SimpleNamespace(获取屏幕图像cv=lambda *a, **k: _图("home_max_panned_wall_selected.jpg"))
        ctx.点击 = Mock(return_value=True)
        任务 = 城墙升级任务(ctx)
        self.assertTrue(任务._建造菜单选墙后复位视距(ctx))
        ctx.点击.assert_called_once()
        x, y = ctx.点击.call_args.args[:2]
        地形, _ = 任务上下文._最远视距外围地形掩码(_图("home_max_panned_wall_selected.jpg"))
        self.assertGreaterEqual(float(地形[y - 18:y + 18, x - 18:x + 18].mean()), 0.93)
        self.assertTrue(any("取消城墙选中" in m for m in ctx.状态日志), ctx.状态日志)

    def test_复位未确认或找不到外围地形时不点击(self):
        ctx = _墙上下文()
        ctx.op = SimpleNamespace(获取屏幕图像cv=lambda *a, **k: _图("home_zoomed_wall.jpg"))
        ctx.点击 = Mock(return_value=True)
        任务 = 城墙升级任务(ctx)
        任务._建造菜单选墙后复位视距(ctx)  # 拉远“成功”但新帧不是最远视距（上缘仅有一角森林）
        ctx.点击.assert_not_called()
        ctx.游戏内拉远视距 = Mock(return_value=False)
        ctx.op = SimpleNamespace(获取屏幕图像cv=lambda *a, **k: _图("home_max_0107_a.jpg"))
        任务._建造菜单选墙后复位视距(ctx)
        ctx.点击.assert_not_called()

    def test_非城墙面板关闭失败时不缩放(self):
        ctx = _墙上下文()
        任务 = 城墙升级任务(ctx)
        任务.进入城墙界面 = Mock(return_value=True)
        任务._检查主世界建筑工人空闲 = Mock(return_value=True)
        任务.获取当前墙体资源 = Mock(return_value=(5_000_000, 5_000_000))
        任务.通过建造菜单选中城墙 = Mock(return_value=True)
        任务._升级已选中城墙 = Mock(return_value=None)

        def 关闭失败(c):
            c.页面恢复失败 = True
            return False

        任务._安全关闭非城墙选中面板 = Mock(side_effect=关闭失败)
        with patch("任务流程.升级城墙.更新家乡资源状态任务") as 资源任务:
            资源任务.return_value.执行.return_value = True
            self.assertFalse(任务.刷一次墙())
        ctx.游戏内拉远视距.assert_not_called()

    def test_宝石保护已触发时不做任何手势(self):
        ctx, _ = self._跑一次(False, _宝石保护已触发=True)
        ctx.游戏内拉远视距.assert_not_called()


class Test4复位前安全门(unittest.TestCase):
    """复审 must-fix：sendevent 捏合不经过点击护栏，复位前必须确认干净主页。"""

    def _任务(self, ctx):
        任务 = 城墙升级任务(ctx)
        任务.进入城墙界面 = Mock(return_value=True)
        任务._检查主世界建筑工人空闲 = Mock(return_value=True)
        任务.获取当前墙体资源 = Mock(return_value=(5_000_000, 5_000_000))
        任务.通过建造菜单选中城墙 = Mock(return_value=True)
        任务.生成城墙候选点 = Mock(return_value=[])
        任务.滑动屏幕 = Mock()
        return 任务

    def _刷一次(self, 任务):
        with patch("任务流程.升级城墙.更新家乡资源状态任务") as 资源任务:
            资源任务.return_value.执行.return_value = True
            return 任务.刷一次墙()

    def test_确认后出现12宝石提示置刷墙安全中止时不缩放不点击(self):
        ctx = _墙上下文()
        ctx.点击 = Mock(return_value=True)
        任务 = self._任务(ctx)

        def 宝石提示后中止(*_a, **_k):
            ctx.刷墙安全中止 = True  # 升级城墙.py 确认后建筑工人宝石提示分支
            return False

        任务._升级已选中城墙 = Mock(side_effect=宝石提示后中止)
        self.assertFalse(self._刷一次(任务))
        ctx.游戏内拉远视距.assert_not_called()
        ctx.点击.assert_not_called()
        self.assertTrue(any("刷墙已安全中止" in m for m in ctx.状态日志), ctx.状态日志)

    def test_页面恢复失败时不缩放(self):
        ctx = _墙上下文()
        ctx.页面恢复失败 = True
        self.assertFalse(城墙升级任务(ctx)._建造菜单选墙后复位视距(ctx))
        ctx.游戏内拉远视距.assert_not_called()

    def test_新帧是弹窗时只做受限ESC不缩放(self):
        ctx = _墙上下文()
        ctx.识别点击画面 = Mock(return_value=SimpleNamespace(页面="升级详情弹窗", 世界=None, 可信度=0.96))
        self.assertFalse(城墙升级任务(ctx)._建造菜单选墙后复位视距(ctx))
        ctx.游戏内拉远视距.assert_not_called()
        ctx.安全返回键.assert_called_once()
        self.assertTrue(ctx.安全返回键.call_args.kwargs.get("已确认可关闭面板"))
        self.assertTrue(ctx.页面恢复失败)

    def test_主页上叠加中央宝石模板时走宝石护栏不缩放(self):
        ctx = _墙上下文()
        ctx._存在中央宝石危险模板 = Mock(return_value=(True, "宝石1.bmp"))
        self.assertFalse(城墙升级任务(ctx)._建造菜单选墙后复位视距(ctx))
        ctx.游戏内拉远视距.assert_not_called()
        ctx.检查宝石商店危险页面.assert_called_once_with(强制=True)
        ctx.安全返回键.assert_not_called()

    def test_未知页面不发ESC也不缩放(self):
        ctx = _墙上下文()
        ctx.识别点击画面 = Mock(return_value=SimpleNamespace(页面="未知", 世界=None, 可信度=0.0))
        self.assertFalse(城墙升级任务(ctx)._建造菜单选墙后复位视距(ctx))
        ctx.游戏内拉远视距.assert_not_called()
        ctx.安全返回键.assert_not_called()
        ctx.检查宝石商店危险页面.assert_not_called()
        self.assertTrue(ctx.页面恢复失败)

    def test_找不到外围地形取消选中时ESC复核并阻止世界跳转(self):
        ctx = _墙上下文()
        ctx.op = SimpleNamespace(获取屏幕图像cv=lambda *a, **k: _图("home_zoomed_wall.jpg"))
        ctx.点击 = Mock(return_value=True)
        self.assertTrue(城墙升级任务(ctx)._建造菜单选墙后复位视距(ctx))
        ctx.点击.assert_not_called()
        ctx.安全返回键.assert_called_once()
        self.assertTrue(ctx._城墙选中未取消)
        self.assertGreaterEqual(ctx.识别点击画面.call_count, 2)  # ESC 后再次复核主页

        from 任务流程.世界跳转.到夜世界任务 import 到夜世界任务

        跳转 = 到夜世界任务.__new__(到夜世界任务)
        跳转.上下文 = ctx
        跳转.状态文本 = "夜世界"
        跳转.是否在目标世界 = Mock(return_value=False)
        ctx.清理主世界活动弹窗 = Mock(return_value=False)
        ctx.关闭升级详情弹窗 = Mock(return_value=False)
        self.assertFalse(跳转.执行())
        跳转.是否在目标世界.assert_not_called()
        ctx.点击.assert_not_called()
        self.assertTrue(ctx._夜世界入口暂不可用)
        self.assertTrue(any("本轮不点击世界入口" in m for m in ctx.状态日志), ctx.状态日志)

    def test_世界跳转前重试取消选中成功后继续(self):
        ctx = _墙上下文()
        ctx._城墙选中未取消 = True
        ctx.刷墙安全中止 = True  # 刷墙残留标志不应阻止世界跳转前的取消选中
        ctx.op = SimpleNamespace(获取屏幕图像cv=lambda *a, **k: _图("home_max_panned_wall_selected.jpg"))
        ctx.点击 = Mock(return_value=True)
        ctx.清理主世界活动弹窗 = Mock(return_value=False)
        ctx.关闭升级详情弹窗 = Mock(return_value=False)
        from 任务流程.世界跳转.到夜世界任务 import 到夜世界任务

        跳转 = 到夜世界任务.__new__(到夜世界任务)
        跳转.上下文 = ctx
        跳转.状态文本 = "夜世界"
        跳转.是否在目标世界 = Mock(return_value=True)
        self.assertTrue(跳转.执行())
        self.assertFalse(ctx._城墙选中未取消)
        ctx.点击.assert_called_once()


# ---------------------------------------------------------------- 夜世界
class Test夜世界刷墙预检与复位(unittest.TestCase):
    def _任务(self, HUD):
        ctx = _墙上下文()
        ctx.识别点击画面 = Mock(return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.97))
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1)
        补丁 = patch.object(基础任务, "执行OCR识别", return_value=HUD)
        补丁.start()
        self.addCleanup(补丁.stop)
        任务.通过建造菜单选中夜世界城墙 = Mock(return_value=True)
        任务._升级已选中夜世界城墙 = Mock(return_value=False)
        return ctx, 任务

    def test_建筑大师全忙不打开建造菜单(self):
        ctx, 任务 = self._任务([_ocr项(12, 40, 42, 56, "0/2"), _ocr项(70, 40, 96, 56, "1/1")])
        self.assertFalse(任务.执行())
        任务.通过建造菜单选中夜世界城墙.assert_not_called()
        self.assertTrue(任务.无可用建筑大师)
        self.assertTrue(any("建筑大师全部忙碌（0/2），跳过刷墙" in m for m in ctx.状态日志), ctx.状态日志)
        ctx.游戏内拉远视距.assert_not_called()

    def test_选墙后无论成败都复位视距(self):
        ctx, 任务 = self._任务([_ocr项(12, 40, 42, 56, "1/2"), _ocr项(70, 40, 96, 56, "1/1")])
        self.assertFalse(任务.执行())
        任务.通过建造菜单选中夜世界城墙.assert_called_once()
        ctx.游戏内拉远视距.assert_called_once_with(次数=5)
        self.assertTrue(any("夜世界刷墙后已拉回最远视距" in m for m in ctx.状态日志), ctx.状态日志)

    def test_夜世界任务安全中止时不缩放(self):
        ctx, 任务 = self._任务([_ocr项(12, 40, 42, 56, "1/2")])

        def 危险弹窗后中止(*_a, **_k):
            任务.安全中止 = True  # 升级夜世界城墙.py 危险词/货币不一致分支
            return False

        任务._升级已选中夜世界城墙 = Mock(side_effect=危险弹窗后中止)
        任务.执行()
        ctx.游戏内拉远视距.assert_not_called()

    def test_夜世界刷墙安全中止或页面非主页时不缩放(self):
        ctx, 任务 = self._任务([_ocr项(12, 40, 42, 56, "1/2")])

        def 上下文中止(*_a, **_k):
            ctx.刷墙安全中止 = True
            return False

        任务._升级已选中夜世界城墙 = Mock(side_effect=上下文中止)
        任务.执行()
        ctx.游戏内拉远视距.assert_not_called()

        ctx2, 任务2 = self._任务([_ocr项(12, 40, 42, 56, "1/2")])
        ctx2.识别点击画面 = Mock(side_effect=[
            SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.97),  # 刷墙前确认夜世界主页
            SimpleNamespace(页面="多按钮弹窗", 世界=None, 可信度=0.9),  # 复位前新帧
        ])
        任务2.执行()
        ctx2.游戏内拉远视距.assert_not_called()
        ctx2.安全返回键.assert_called_once()

    def test_未选中墙时不做多余手势(self):
        ctx, 任务 = self._任务([_ocr项(12, 40, 42, 56, "1/2")])
        任务.通过建造菜单选中夜世界城墙 = Mock(return_value=False)
        任务.执行()
        ctx.游戏内拉远视距.assert_not_called()


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- 复审追加：_城墙选中未取消 的置位与清除
class Test5城墙选中标记(unittest.TestCase):
    def test_中止分支跳过复位时置选中未取消(self):
        ctx = _墙上下文()
        ctx.刷墙安全中止 = True
        self.assertFalse(城墙升级任务(ctx)._建造菜单选墙后复位视距(ctx))
        ctx.游戏内拉远视距.assert_not_called()
        self.assertTrue(ctx._城墙选中未取消)

    def test_复位前新帧不是主页时置选中未取消(self):
        ctx = _墙上下文()
        ctx.识别点击画面 = Mock(return_value=SimpleNamespace(页面="未知", 世界=None, 可信度=0.0))
        城墙升级任务(ctx)._建造菜单选墙后复位视距(ctx)
        self.assertTrue(ctx._城墙选中未取消)

    def test_登录检测成功清除标记失败保留(self):
        from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务

        for 结果, 期望 in ((True, False), (False, True)):
            with self.subTest(结果=结果):
                ctx = _墙上下文()
                ctx._城墙选中未取消 = True
                任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
                任务.上下文 = ctx
                with patch.object(检测游戏登录状态任务, "_执行登录检测", return_value=结果):
                    self.assertIs(任务.执行(首次登录=False), 结果)
                self.assertIs(ctx._城墙选中未取消, 期望)

    def test_安全重新拉起游戏后清除标记(self):
        ctx = 任务上下文.__new__(任务上下文)
        日志 = []
        ctx.置脚本状态 = lambda s, *a, **k: 日志.append(str(s))
        ctx.脚本延时 = Mock()
        ctx.设备 = SimpleNamespace(
            _目标包名="com.supercell.clashofclans",
            安全拉起游戏应用=Mock(return_value=(True, "已通过 am start 拉回前台")),
        )
        ctx._城墙选中未取消 = True
        self.assertTrue(ctx.安全重启游戏应用())
        self.assertFalse(ctx._城墙选中未取消)

    def _跳转(self, ctx):
        from 任务流程.世界跳转.到夜世界任务 import 到夜世界任务

        跳转 = 到夜世界任务.__new__(到夜世界任务)
        跳转.上下文 = ctx
        跳转.状态文本 = "夜世界"
        跳转.是否在目标世界 = Mock(return_value=True)
        ctx.清理主世界活动弹窗 = Mock(return_value=False)
        ctx.关闭升级详情弹窗 = Mock(return_value=False)
        return 跳转

    def test_新帧无操作条时清除标记且不做手势(self):
        ctx = _墙上下文()
        ctx._城墙选中未取消 = True
        ctx.获取OCR引擎 = lambda: (lambda 图: ([[[[0, 0], [1, 0], [1, 1], [0, 1]], "建造", 0.9]], 0.1))
        ctx.点击 = Mock(return_value=True)
        self.assertTrue(self._跳转(ctx).执行())
        self.assertFalse(ctx._城墙选中未取消)
        ctx.游戏内拉远视距.assert_not_called()
        ctx.点击.assert_not_called()

    def test_新帧仍有操作条时先重试取消选中(self):
        ctx = _墙上下文()
        ctx._城墙选中未取消 = True
        ctx.获取OCR引擎 = lambda: (lambda 图: ([[[[0, 0], [1, 0], [1, 1], [0, 1]], "信息", 0.9]], 0.1))
        ctx.op = SimpleNamespace(获取屏幕图像cv=lambda *a, **k: _图("home_max_panned_wall_selected.jpg"))
        ctx.点击 = Mock(return_value=True)
        self.assertTrue(self._跳转(ctx).执行())
        ctx.游戏内拉远视距.assert_called_once_with(次数=5)
        ctx.点击.assert_called_once()
        self.assertFalse(ctx._城墙选中未取消)

    def test_真实OCR识别实机选中操作条(self):
        try:
            from 模块.检测.OCR识别器 import 安全OCR引擎

            引擎 = 安全OCR引擎()
        except Exception as 异常:  # pragma: no cover - 环境缺 OCR 模型
            self.skipTest(f"OCR 不可用：{异常}")
        from 任务流程.建造菜单公共 import 存在建筑选中操作条

        ctx = SimpleNamespace(获取OCR引擎=lambda: 引擎)
        self.assertTrue(存在建筑选中操作条(ctx, _图("home_max_panned_wall_selected.jpg")))
        self.assertFalse(存在建筑选中操作条(ctx, _图("home_max_deselected.jpg")))

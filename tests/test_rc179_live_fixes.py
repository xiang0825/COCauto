"""rc179 实机复测问题回归：
(a) 搜索页 OCR 异常复读超出侦察倒计时、按钮失效后结算页永不回营；
(b) 前置闪电耗尽三分钟战斗时间导致仅投放 3/18；
(c) 16:9 整栏 OCR 把宝石行“29”归到黑油行；
(d) 建造菜单扫描遇断线弹窗仍持续滑动数分钟。
"""

from __future__ import annotations

import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import numpy as np

from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.更新主世界账号资源状态 import 更新家乡资源状态任务
from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务


def _ocr项(x1, y1, x2, y2, 文本, 置信度=0.95):
    return [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 文本, 置信度]


def _行(中心y, 文本, 置信度, x1=90, x2=200):
    return _ocr项(x1, 中心y - 6, x2, 中心y + 6, 文本, 置信度)


class _时钟:
    def __init__(self, 起点=1000.0):
        self.当前 = float(起点)

    def __call__(self):
        return self.当前


# ---------------------------------------------------------------- (a)
class TestA搜索页复读预算与结算回营(unittest.TestCase):
    def _造任务(self):
        任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
        任务._读取单帧资源与位数校验 = Mock(
            return_value=((9_000_000, 600_000, 7_000), (None, None, None))
        )
        return 任务

    def _造上下文(self, 时钟):
        日志 = []

        def 延时(毫秒):
            时钟.当前 += 毫秒 / 1000.0 + 5.0  # 模拟慢截图通道下每次复读约 5 秒

        return SimpleNamespace(
            停止事件=threading.Event(),
            保活心跳=Mock(),
            脚本延时=延时,
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
            置脚本状态=lambda 文本, *a, **k: 日志.append(str(文本)),
            日志=日志,
        )

    def test_超出侦察预算后不再复读并按不可信安全跳过(self):
        时钟 = _时钟()
        任务 = self._造任务()
        任务._搜索页确认时间 = 时钟.当前 - 11.0
        上下文 = self._造上下文(时钟)
        with patch("任务流程.主世界打鱼.搜索敌人.time.monotonic", 时钟):
            结果 = 任务.识别当前资源(上下文, np.zeros((600, 800, 3), np.uint8))
        self.assertTrue(结果.get("资源识别异常"))
        self.assertEqual(任务._读取单帧资源与位数校验.call_count, 1)
        self.assertTrue(any("超出复读预算" in 文本 for 文本 in 上下文.日志))

    def test_预算内复读最多到预算为止(self):
        时钟 = _时钟()
        任务 = self._造任务()
        任务._搜索页确认时间 = 时钟.当前
        上下文 = self._造上下文(时钟)
        with patch("任务流程.主世界打鱼.搜索敌人.time.monotonic", 时钟):
            结果 = 任务.识别当前资源(上下文, np.zeros((600, 800, 3), np.uint8))
        self.assertTrue(结果.get("资源识别异常"))
        # 首读 + 第 1 次复读（开始前已用 0s）+ 第 2 次复读（开始前已用 5.25s < 10s）。
        self.assertEqual(任务._读取单帧资源与位数校验.call_count, 3)

    def test_无搜索页确认时间时保持原复读次数(self):
        时钟 = _时钟()
        任务 = self._造任务()
        上下文 = self._造上下文(时钟)
        with patch("任务流程.主世界打鱼.搜索敌人.time.monotonic", 时钟):
            任务.识别当前资源(上下文, np.zeros((600, 800, 3), np.uint8))
        self.assertEqual(
            任务._读取单帧资源与位数校验.call_count,
            1 + int(搜索目标敌人任务.资源异常复读最大次数),
        )

    def test_搜索失效后遇到结算页交给回营流程而不是空等失败(self):
        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            识别点击画面=Mock(return_value=SimpleNamespace(
                页面="战斗结算", 世界=None, 可信度=0.96
            )),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        with patch.object(
            搜索目标敌人任务, "_搜索失效后结算回营", return_value=True
        ) as 回营, patch("任务流程.主世界打鱼.搜索敌人.time.monotonic", return_value=0.0):
            self.assertTrue(搜索目标敌人任务.等待搜索失效后自然回营(上下文))
        回营.assert_called_once_with(上下文)

    def test_结算回营失败时不放行任务链(self):
        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            识别点击画面=Mock(return_value=SimpleNamespace(
                页面="战斗结算", 世界=None, 可信度=0.96
            )),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        with patch.object(
            搜索目标敌人任务, "_搜索失效后结算回营", return_value=False
        ), patch("任务流程.主世界打鱼.搜索敌人.time.monotonic", return_value=0.0):
            self.assertFalse(搜索目标敌人任务.等待搜索失效后自然回营(上下文))

    def test_低可信结算视觉不触发回营(self):
        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            识别点击画面=Mock(return_value=SimpleNamespace(
                页面="战斗结算", 世界=None, 可信度=0.60
            )),
            置脚本状态=Mock(),
        )
        上下文.脚本延时 = Mock(side_effect=lambda _ms: 上下文.停止事件.set())
        with patch.object(搜索目标敌人任务, "_搜索失效后结算回营") as 回营, \
                patch("任务流程.主世界打鱼.搜索敌人.time.monotonic", return_value=0.0):
            self.assertFalse(搜索目标敌人任务.等待搜索失效后自然回营(上下文))
        回营.assert_not_called()

    def test_结算回营委托正规回营任务(self):
        上下文 = SimpleNamespace(置脚本状态=Mock())
        with patch(
            "任务流程.主世界打鱼.等待战斗结束并回营.等待战斗结束并回营任务"
        ) as 回营类:
            回营类.return_value.等待回营地按钮出现.return_value = True
            self.assertTrue(搜索目标敌人任务._搜索失效后结算回营(上下文))
            回营类.return_value.等待回营地按钮出现.assert_called_once_with(上下文)
            回营类.return_value.等待回营地按钮出现.return_value = False
            self.assertFalse(搜索目标敌人任务._搜索失效后结算回营(上下文))


# ---------------------------------------------------------------- (b)
class TestB前置闪电时间预算(unittest.TestCase):
    def _造(self, 数量=11):
        任务 = 进攻任务.__new__(进攻任务)
        任务.战斗是否仍在进行 = Mock(return_value=True)
        读数 = list(range(数量, -1, -1))
        任务.读取槽位显示兵量 = Mock(side_effect=读数)
        任务.读取兵栏槽位图像 = Mock(return_value=None)
        日志 = []
        上下文 = SimpleNamespace(
            当前兵栏清单=[{
                "名称": "法术_闪电法术", "类别": "药水", "数量已确认": True,
                "数量": 数量, "区域": (320, 493, 376, 594),
            }],
            本场进攻方向=["左下"],
            置脚本状态=lambda 文本, *a, **k: 日志.append(str(文本)),
        )
        return 任务, 上下文, 日志

    def test_超出预算时停止前置闪电并返回False留给部队后补投(self):
        任务, 上下文, 日志 = self._造()
        时钟 = _时钟()

        def 点击(*_a, **_k):
            时钟.当前 += 10.0  # 实机每发约 10 秒
            return True

        上下文.点击 = 点击
        with patch("任务流程.主世界打鱼.进攻.time.monotonic", 时钟):
            结果 = 任务.执行已识别闪电法术(上下文, 最长秒数=15.0)
        self.assertFalse(结果)
        self.assertTrue(any("先下英雄和部队" in 文本 for 文本 in 日志))
        self.assertTrue(any("1/11个" in 文本 for 文本 in 日志))  # 选槽+首发已用 20s

    def test_无预算时保持逐发投完(self):
        任务, 上下文, 日志 = self._造(数量=3)
        上下文.点击 = Mock(return_value=True)
        self.assertTrue(任务.执行已识别闪电法术(上下文))
        self.assertTrue(any("3/3个" in 文本 for 文本 in 日志))

    def test_预算内投完返回True(self):
        任务, 上下文, 日志 = self._造(数量=3)
        上下文.点击 = Mock(return_value=True)
        self.assertTrue(任务.执行已识别闪电法术(上下文, 最长秒数=15.0))

    def test_前置预算中断后其他法术流程再次按槽位补投(self):
        任务 = 进攻任务.__new__(进攻任务)
        任务.乱生效类法术列表 = ["法术_闪电法术.bmp"]
        任务.执行已识别闪电法术 = Mock(return_value=True)
        上下文 = SimpleNamespace(_闪电已提前处理=False)
        任务.执行其他法术流程(上下文)
        任务.执行已识别闪电法术.assert_called_once_with(上下文)


# ---------------------------------------------------------------- (c)
class TestC整栏OCR排除宝石行(unittest.TestCase):
    def _造任务(self, OCR结果):
        任务 = 更新家乡资源状态任务.__new__(更新家乡资源状态任务)
        任务.ocr引擎 = Mock(return_value=(OCR结果, None))
        return 任务

    def test_四行时丢弃最下方宝石行_实机黑油62117不被29覆盖(self):
        # 实机 1920×1080 裁剪缩放到 210×160 后的行位：32/73/113/154。
        任务 = self._造任务([
            _行(32, "632160", 1.0),
            _行(73, "2843664", 1.0),
            _行(113, "62117", 0.94),
            _行(154, "29", 0.99),
        ])
        self.assertEqual(
            任务._完整资源栏复核单次(np.zeros((160, 210, 3), np.uint8)),
            (632160, 2843664, 62117),
        )

    def test_黑油行漏检时宝石数不得补位成黑油(self):
        任务 = self._造任务([
            _行(32, "632160", 1.0),
            _行(73, "2843664", 1.0),
            _行(154, "29", 0.99),
        ])
        self.assertIsNone(
            任务._完整资源栏复核单次(np.zeros((160, 210, 3), np.uint8))
        )

    def test_旧版4比3三行布局仍按坐标归位(self):
        任务 = self._造任务([
            _行(33, "17819777", 0.98),
            _行(69, "15000000", 0.98),
            _行(103, "300000", 0.98),
        ])
        self.assertEqual(
            任务._完整资源栏复核单次(np.zeros((160, 210, 3), np.uint8)),
            (17819777, 15000000, 300000),
        )

    def test_旧版布局附带宝石行仍取上方三行(self):
        任务 = self._造任务([
            _行(33, "17819777", 0.9),
            _行(69, "15000000", 0.9),
            _行(103, "300000", 0.9),
            _行(137, "1234", 0.99),
        ])
        self.assertEqual(
            任务._完整资源栏复核单次(np.zeros((160, 210, 3), np.uint8)),
            (17819777, 15000000, 300000),
        )


# ---------------------------------------------------------------- (d)
def _造墙上下文(页面="断线弹窗", 可信度=0.98):
    ctx = SimpleNamespace(
        机器人标志="robot_rc179",
        停止事件=threading.Event(),
        数据库=MagicMock(),
        op=SimpleNamespace(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)),
        ocr引擎=MagicMock(),
        模板识别=MagicMock(),
        鼠标=None,
        点击记录=[],
        滑动记录=[],
        状态日志=[],
        页面恢复失败=False,
    )
    ctx.置脚本状态 = lambda msg, *a, **kw: ctx.状态日志.append(str(msg))
    ctx.脚本延时 = lambda ms: None
    ctx.保活心跳 = lambda reason="", **k: None
    ctx.点击 = lambda x, y, 延时=0, 是否精确点击=False: (
        ctx.点击记录.append((int(x), int(y))) or True
    )
    ctx.点击已确认安全按钮 = ctx.点击
    ctx.滑动屏幕 = lambda p1, p2: ctx.滑动记录.append((p1, p2))
    ctx.安全返回键 = Mock()
    ctx.识别点击画面 = Mock(return_value=SimpleNamespace(
        页面=页面, 世界=None, 可信度=可信度
    ))
    return ctx


_菜单页 = [
    _ocr项(610, 12, 735, 36, "建筑和英雄"),
    _ocr项(620, 120, 720, 150, "加农炮"),
    _ocr项(620, 180, 720, 210, "升级"),
]


class TestD建造菜单遇断线弹窗立即中止(unittest.TestCase):
    def test_主世界扫描遇断线弹窗立即中止不滑动不ESC(self):
        ctx = _造墙上下文()
        任务 = 城墙升级任务(ctx)
        任务._识别建造菜单 = MagicMock(return_value=_菜单页)
        self.assertFalse(任务.通过建造菜单选中城墙(ctx))
        self.assertEqual(任务._识别建造菜单.call_count, 1)
        self.assertEqual(ctx.滑动记录, [])
        ctx.安全返回键.assert_not_called()
        # 只点击了右下角建造按钮，没有任何菜单内点击
        self.assertEqual(len(ctx.点击记录), 1)
        self.assertEqual(任务._建造菜单中断原因, "断线弹窗")
        self.assertTrue(any("立即中止扫描" in 文本 for 文本 in ctx.状态日志))

    def test_主世界扫描中途出现断线弹窗下一轮立即中止(self):
        ctx = _造墙上下文()
        正常 = SimpleNamespace(页面="建造菜单展开", 世界=None, 可信度=0.96)
        断线 = SimpleNamespace(页面="断线弹窗", 世界=None, 可信度=0.98)
        ctx.识别点击画面 = Mock(side_effect=[正常, 正常, 正常, 断线, 断线, 断线])
        任务 = 城墙升级任务(ctx)
        页2 = [_ocr项(610, 12, 735, 36, "建筑和英雄"), _ocr项(620, 120, 720, 150, "迫击炮")]
        任务._识别建造菜单 = MagicMock(side_effect=[_菜单页, 页2] + [_菜单页] * 30)
        任务._公共_等待建造菜单静止 = lambda *a, **k: True
        self.assertFalse(任务.通过建造菜单选中城墙(ctx))
        self.assertLessEqual(任务._识别建造菜单.call_count, 3)
        ctx.安全返回键.assert_not_called()

    def test_低可信度断线识别不误中止(self):
        ctx = _造墙上下文(可信度=0.5)
        任务 = 城墙升级任务(ctx)
        self.assertIsNone(任务._公共_检测建造菜单中断弹窗(ctx))
        self.assertEqual(任务._建造菜单中断原因, "")

    def test_夜世界扫描遇断线弹窗中止且不写满墙记忆(self):
        ctx = _造墙上下文()
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1)
        任务._识别建造菜单 = MagicMock(return_value=_菜单页)
        self.assertFalse(任务.通过建造菜单选中夜世界城墙())
        self.assertEqual(ctx.滑动记录, [])
        self.assertFalse(getattr(任务, "未找到城墙", False))
        ctx.安全返回键.assert_not_called()

    def test_重新打开菜单时清除上次中断状态(self):
        ctx = _造墙上下文(页面="建造菜单展开", 可信度=0.96)
        任务 = 城墙升级任务(ctx)
        任务._建造菜单中断原因 = "断线弹窗"
        任务._识别建造菜单 = MagicMock(return_value=[])
        任务.通过建造菜单选中城墙(ctx)
        self.assertEqual(任务._建造菜单中断原因, "")


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- 实机新增：城墙确认后建筑工人忙碌宝石提示
class TestE城墙确认后建筑工人忙碌提示(unittest.TestCase):
    def test_确认后弹出无宝石字样的建筑工人忙碌提示按危险页安全退出(self):
        任务 = 城墙升级任务.__new__(城墙升级任务)
        确认页 = [
            _ocr项(330, 20, 470, 45, "将城墙升至16级？"),
            _ocr项(540, 495, 580, 512, "确认"),
            _ocr项(510, 520, 600, 545, "4000000"),
            _ocr项(650, 470, 700, 490, "升级时间"),
            _ocr项(665, 500, 685, 520, "无"),
        ]
        # 实机帧：确认框之上叠加“所有建筑工人都很忙！…空出一个建筑工人？[12💎]”
        忙碌提示 = 确认页 + [
            _ocr项(230, 140, 470, 160, "所有建筑工人都很忙！"),
            _ocr项(150, 190, 560, 225, "立刻完成建筑工人手上的一项工作，空出一个建筑工人？"),
            _ocr项(380, 270, 400, 290, "12"),
        ]
        任务.执行OCR识别 = Mock(side_effect=[确认页, 忙碌提示, 忙碌提示, 忙碌提示])
        任务.定位城墙升级确认按钮 = Mock(return_value=(561, 504))
        上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            点击=Mock(return_value=True),
            脚本延时=Mock(),
            检查宝石商店危险页面=Mock(return_value=True),
        )
        self.assertFalse(任务.确认城墙升级提交(上下文))
        # 只点击过一次确认按钮，绝不点击 12 宝石按钮
        上下文.点击.assert_called_once()
        self.assertEqual(上下文.点击.call_args.args[:2], (561, 504))
        上下文.检查宝石商店危险页面.assert_called_once_with(强制=True)
        self.assertTrue(上下文.刷墙安全中止)
        self.assertFalse(上下文._城墙升级确认中)

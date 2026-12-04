"""独立复审：61885b3 在安全待命超时处新增的第二个 HOME 调用方缺少停止/内存/宝石
保护与限频。现在两处都经 任务上下文.受控重置游戏触控状态，共享会话上限与停用标志。"""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from 任务流程.基础任务框架 import 任务上下文
from 线程.自动化机器人 import 自动化机器人


def _上下文():
    ctx = object.__new__(任务上下文)
    ctx.停止事件 = threading.Event()
    ctx._宝石保护已触发 = False
    ctx._内存保护已触发 = False
    ctx.日志 = []
    ctx.置脚本状态 = lambda m, *a, **k: ctx.日志.append(str(m))
    ctx.设备 = SimpleNamespace(重置游戏触控状态=MagicMock(return_value=(True, "ok")))
    ctx.op = SimpleNamespace()
    return ctx


class 受控重置入口测试(unittest.TestCase):
    def test_正常时调用一次且同来源冷却内不重复(self):
        ctx = _上下文()
        self.assertEqual(ctx.受控重置游戏触控状态("待命")[0], True)
        成功, 原因 = ctx.受控重置游戏触控状态("待命")
        self.assertFalse(成功)
        self.assertIn("冷却中", 原因)
        ctx.设备.重置游戏触控状态.assert_called_once()

    def test_停止_宝石_内存保护时不切后台(self):
        for 字段 in ("停止", "_宝石保护已触发", "_内存保护已触发"):
            ctx = _上下文()
            if 字段 == "停止":
                ctx.停止事件.set()
            else:
                setattr(ctx, 字段, True)
            self.assertFalse(ctx.受控重置游戏触控状态("待命")[0], 字段)
            ctx.设备.重置游戏触控状态.assert_not_called()

    def test_与视距自检共享会话上限与停用标志(self):
        ctx = _上下文()
        ctx._主页视距触控重置次数 = 任务上下文.主页视距触控重置每会话上限
        self.assertFalse(ctx.受控重置游戏触控状态("待命")[0])
        self.assertTrue(ctx._主页视距触控重置已禁用)
        ctx2 = _上下文()
        ctx2._主页视距触控重置已禁用 = True
        self.assertFalse(ctx2.受控重置游戏触控状态("待命")[0])
        ctx2.设备.重置游戏触控状态.assert_not_called()

    def test_设备层仍复核游戏在前台(self):
        ctx = _上下文()
        ctx.设备.重置游戏触控状态.return_value = (False, "游戏不在前台（当前：launcher），不做触控重置")
        成功, 原因 = ctx.受控重置游戏触控状态("待命")
        self.assertFalse(成功)
        self.assertIn("不在前台", 原因)


class 安全待命超时调用方测试(unittest.TestCase):
    def _机器人(self):
        机器人 = object.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.记录日志 = MagicMock()
        return 机器人

    def _待命上下文(self, 受控结果=(True, "ok")):
        日志 = []
        return SimpleNamespace(
            安全重启游戏应用=MagicMock(return_value=False),
            受控重置游戏触控状态=MagicMock(return_value=受控结果),
            置脚本状态=lambda m, *a, **k: 日志.append(str(m)),
            设备=SimpleNamespace(重置游戏触控状态=MagicMock(return_value=(True, "直接调用"))),
            日志=日志,
            _战斗中=True,
        )

    def test_云层页超时只经受控入口而不直接调设备(self):
        机器人 = self._机器人()
        上下文 = self._待命上下文()
        self.assertTrue(机器人._安全待命超时重启游戏(上下文, 900, "搜索对手中"))
        上下文.受控重置游戏触控状态.assert_called_once()
        上下文.设备.重置游戏触控状态.assert_not_called()

    def test_停止事件已置时不切后台(self):
        机器人 = self._机器人()
        机器人.停止事件.set()
        上下文 = self._待命上下文()
        self.assertFalse(机器人._安全待命超时重启游戏(上下文, 900, "搜索对手中"))
        上下文.受控重置游戏触控状态.assert_not_called()

    def test_受控入口拒绝时按未成功处理(self):
        机器人 = self._机器人()
        上下文 = self._待命上下文(受控结果=(False, "内存保护已触发，不切后台"))
        self.assertFalse(机器人._安全待命超时重启游戏(上下文, 900, "搜索对手中"))

    def test_非云层页不切后台(self):
        机器人 = self._机器人()
        上下文 = self._待命上下文()
        self.assertFalse(机器人._安全待命超时重启游戏(上下文, 900, "战斗结算"))
        上下文.受控重置游戏触控状态.assert_not_called()


if __name__ == "__main__":
    unittest.main()

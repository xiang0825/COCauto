import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建造菜单公共 import _复位前确认主页


def _读模板(名称: str) -> np.ndarray:
    数据 = np.fromfile(f"img/{名称}", dtype=np.uint8)
    图像 = cv2.imdecode(数据, cv2.IMREAD_COLOR)
    if 图像 is None:
        raise AssertionError(f"无法读取测试模板：{名称}")
    return 图像


def _造宝石帧() -> np.ndarray:
    模板 = _读模板("宝石.bmp")
    模板1 = _读模板("宝石1.bmp")
    屏幕 = np.zeros((600, 800, 3), dtype=np.uint8)
    屏幕[230:230 + 模板.shape[0], 390:390 + 模板.shape[1]] = 模板
    屏幕[230:230 + 模板1.shape[0], 414:414 + 模板1.shape[1]] = 模板1
    return 屏幕


def _造干净帧() -> np.ndarray:
    return np.zeros((600, 800, 3), dtype=np.uint8)


def _造上下文(帧序列: list[np.ndarray]):
    上下文 = 任务上下文.__new__(任务上下文)
    索引 = {"i": 0}

    def 取图(*_args, **_kwargs):
        idx = min(索引["i"], len(帧序列) - 1)
        索引["i"] += 1
        return 帧序列[idx]

    上下文.op = SimpleNamespace(获取屏幕图像cv=Mock(side_effect=取图))
    上下文.键盘 = SimpleNamespace(按字符按压=Mock())
    上下文.鼠标 = SimpleNamespace(移动到=Mock(), 左键点击=Mock())
    上下文.脚本延时 = Mock()
    上下文.置脚本状态 = Mock()
    上下文.停止事件 = Mock()
    上下文.停止事件.set = Mock()
    上下文.停止事件.is_set.return_value = False
    上下文._宝石保护确认主页面 = Mock(return_value=True)
    上下文._战斗中 = False
    上下文._战斗结束已确认 = False
    上下文._最近点击页面结果 = None
    上下文._获取点击页面识别器 = Mock()
    上下文._获取点击页面识别器.return_value.识别.return_value = SimpleNamespace(
        页面="未知",
        世界=None,
        可信度=0.0,
        依据=(),
        摘要=lambda: "未知",
    )
    return 上下文


class 全局过渡帧双帧防抖测试(unittest.TestCase):
    def test_单帧过渡抖动只暂缓点击不误触发宝石停机也不发ESC(self):
        上下文 = _造上下文([_造宝石帧(), _造干净帧(), _造干净帧()])
        上下文.标记过渡画面保护("选墙镜头拉近", 时长秒=2.0)

        # 第 1 次检查：第 1 帧命中、延时 380ms 复核第 2 帧消失 -> 仅暂缓本次点击
        结果 = 上下文.检查宝石商店危险页面(强制=True)
        self.assertTrue(结果)
        self.assertFalse(getattr(上下文, "_宝石保护已触发", False))
        self.assertFalse(getattr(上下文, "页面恢复失败", False))
        上下文.键盘.按字符按压.assert_not_called()
        上下文.鼠标.左键点击.assert_not_called()
        上下文.停止事件.set.assert_not_called()
        上下文.脚本延时.assert_called_once()
        延时值 = 上下文.脚本延时.call_args.args[0]
        self.assertGreaterEqual(延时值, 350)
        self.assertLessEqual(延时值, 500)

        # 下一拍干净帧立即放行（节流已复位）
        self.assertFalse(上下文.检查宝石商店危险页面(强制=False))

    def test_连续两帧真宝石页百分百触发保护并发送ESC(self):
        宝石帧 = _造宝石帧()
        上下文 = _造上下文([宝石帧, 宝石帧])

        self.assertTrue(上下文.检查宝石商店危险页面(强制=True))
        self.assertEqual(
            [调用.args[0] for 调用 in 上下文.键盘.按字符按压.call_args_list],
            ["esc"],
        )
        上下文.鼠标.左键点击.assert_not_called()

    def test_单帧命中防抖期间点击方法零泄漏(self):
        上下文 = _造上下文([_造宝石帧(), _造干净帧()])
        上下文.标记过渡画面保护("弹窗关闭", 时长秒=2.0)

        点击结果 = 上下文.点击(400, 300, 延时=0)
        self.assertFalse(点击结果)
        上下文.鼠标.左键点击.assert_not_called()
        上下文.键盘.按字符按压.assert_not_called()
        self.assertFalse(getattr(上下文, "_宝石保护已触发", False))

    def test_哥布林宝石提示与无宝石商店页依然立即强拦截(self):
        上下文 = _造上下文([_造干净帧()])
        上下文._获取点击页面识别器.return_value.识别.return_value = SimpleNamespace(
            页面="哥布林宝石提示",
            世界=None,
            可信度=0.98,
            依据=("哥布林10宝石",),
            摘要=lambda: "哥布林宝石提示",
        )
        上下文._关掉哥布林宝石提示 = Mock(return_value=False)      # 关不掉才停
        self.assertTrue(上下文.检查宝石商店危险页面(强制=True))
        self.assertTrue(上下文.页面恢复失败)
        上下文.停止事件.set.assert_called_once()

        上下文2 = _造上下文([_造干净帧()])
        上下文2._获取点击页面识别器.return_value.识别.return_value = SimpleNamespace(
            页面="活动弹窗",
            世界=None,
            可信度=0.92,
            依据=("活动弹窗",),
            摘要=lambda: "活动弹窗",
        )
        上下文2._检测无宝石商店危险页 = Mock(return_value=(True, "超值礼包"))
        上下文2._宝石保护确认主页面 = Mock(return_value=False)
        self.assertTrue(上下文2.检查宝石商店危险页面(强制=True))
        self.assertTrue(上下文2._宝石保护已触发)
        self.assertTrue(上下文2.页面恢复失败)

    def test_复位前确认主页单帧误报防抖后放行(self):
        ctx = SimpleNamespace(
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.78)
            ),
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=[_造宝石帧(), _造干净帧()])),
            _存在中央宝石危险模板=Mock(side_effect=[(True, "宝石.bmp、宝石1.bmp@400,260"), (False, "")]),
            检查宝石商店危险页面=Mock(return_value=True),
            安全返回键=Mock(return_value=True),
            脚本延时=Mock(),
            页面恢复失败=False,
        )
        日志列表 = []

        通过 = _复位前确认主页(ctx, "主世界刷墙", 日志列表.append)
        self.assertTrue(通过)
        self.assertFalse(ctx.页面恢复失败)
        ctx.检查宝石商店危险页面.assert_not_called()
        ctx.安全返回键.assert_not_called()
        ctx.脚本延时.assert_called_once()
        self.assertTrue(any("仅单帧命中" in m for m in 日志列表), 日志列表)

    def test_复位前确认主页连续两帧真宝石页强拦截(self):
        ctx = SimpleNamespace(
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.78)
            ),
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=[_造宝石帧(), _造宝石帧()])),
            _存在中央宝石危险模板=Mock(
                side_effect=[
                    (True, "宝石.bmp、宝石1.bmp@400,260"),
                    (True, "宝石.bmp、宝石1.bmp@400,260"),
                ]
            ),
            检查宝石商店危险页面=Mock(return_value=True),
            安全返回键=Mock(return_value=True),
            脚本延时=Mock(),
            页面恢复失败=False,
        )
        日志列表 = []

        通过 = _复位前确认主页(ctx, "主世界刷墙", 日志列表.append)
        self.assertFalse(通过)
        self.assertTrue(ctx.页面恢复失败)
        ctx.检查宝石商店危险页面.assert_called_once_with(强制=True)
        ctx.安全返回键.assert_not_called()


if __name__ == "__main__":
    unittest.main()

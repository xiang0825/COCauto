import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 模块.检测.页面识别器 import 页面识别器


def _构造上下文(ocr序列, *, 宝石命中=None, 点击返回=True):
    ctx = 任务上下文.__new__(任务上下文)
    ctx.置脚本状态 = Mock()
    ctx.是否内存异常 = Mock(return_value=False)
    ctx.触发内存保护 = Mock()
    ctx._匹配中央宝石危险模板 = Mock(return_value=宝石命中)
    ctx.点击已确认安全按钮 = Mock(return_value=点击返回)
    ctx.点击 = Mock(return_value=点击返回)
    ctx._正在清理零食提示弹窗 = False
    ctx._零食提示弹窗安全关闭次数 = 0
    迭代器 = iter(ocr序列)
    ctx.获取OCR引擎 = Mock(return_value=lambda img: (next(迭代器, []), 0.01))
    ctx.op = SimpleNamespace(
        获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))
    )
    return ctx


class A3A4零食提示弹窗安全关闭测试(unittest.TestCase):
    def test_2star_battle_bake_and_5star_snack_popup_safe_close(self):
        """2★ 战斗糕点与 5★ 零食包弹窗：仅点击右上 X 或底部取消/关闭，绝不点确定/使用。"""
        画面 = np.zeros((600, 800, 3), dtype=np.uint8)
        # 2★ Battle Bake 带底部“关闭”按钮
        ctx = _构造上下文([
            [
                ([[250, 120], [540, 120], [540, 160], [250, 160]], "获得战斗糕点 Battle Bake", 0.96),
                ([[340, 440], [460, 440], [460, 485], [340, 485]], "关闭", 0.98),
            ],
            [],  # 点击后复核消失
        ])
        self.assertTrue(ctx.清理零食提示弹窗(画面))
        ctx.点击已确认安全按钮.assert_called_once_with(400, 462, 延时=500)

        # 5★ 零食包同时有“立即使用”和右上角红 X：只点右上红 X，绝不点“立即使用”
        ctx2 = _构造上下文([
            [
                ([[240, 100], [560, 100], [560, 140], [240, 140]], "5星奖励 魔法零食包已放入临时仓库", 0.95),
                ([[240, 440], [360, 440], [360, 485], [240, 485]], "立即使用", 0.99),
                ([[650, 80], [690, 80], [690, 118], [650, 118]], "X", 0.95),
            ],
            [],
        ])
        self.assertTrue(ctx2.清理零食提示弹窗(画面))
        ctx2.点击已确认安全按钮.assert_called_once_with(670, 99, 延时=500)

        # 页面识别器.识别战后奖励按钮 同步支持 2★/5★ 零食包安全关闭（只点取消/关闭/X）
        识别器 = 页面识别器.__new__(页面识别器)
        结果 = 识别器.识别战后奖励按钮(
            画面,
            [
                ([[250, 120], [550, 120], [550, 160], [250, 160]], "获得魔法零食包", 0.96),
                ([[240, 440], [360, 440], [360, 485], [240, 485]], "立即使用", 0.99),
                ([[460, 440], [560, 440], [560, 485], [460, 485]], "取消", 0.98),
            ],
        )
        self.assertEqual(结果, ("安全关闭零食弹窗", (510, 462)))

    def test_confirm_use_magic_snack_dialog_never_clicks_ok(self):
        """遇到「是否使用魔法零食（含确定/取消按钮）」对话框时，绝不点确定，只点取消/X 或忽略。"""
        画面 = np.zeros((600, 800, 3), dtype=np.uint8)
        识别器 = 页面识别器.__new__(页面识别器)

        # 1) 裸词「是否使用魔法零食？」不再误触发零食包关闭器（两个路径均绝不点确定）
        普通确认OCR = [
            ([[230, 160], [570, 160], [570, 200], [230, 200]], "是否使用魔法零食？", 0.98),
            ([[260, 400], [380, 400], [380, 445], [260, 445]], "确定", 0.99),
            ([[430, 400], [550, 400], [550, 445], [430, 445]], "取消", 0.99),
        ]
        ctx_plain = _构造上下文([普通确认OCR])
        self.assertFalse(ctx_plain.清理零食提示弹窗(画面))
        ctx_plain.点击已确认安全按钮.assert_not_called()
        ctx_plain.点击.assert_not_called()
        self.assertIsNone(识别器.识别战后奖励按钮(画面, 普通确认OCR))

        # 2) 即便标题命中「魔法零食包」且同时出现「确定」和「取消」，也只允许点「取消」，绝不点「确定」
        含零食包确认OCR = [
            ([[220, 150], [580, 150], [580, 195], [220, 195]], "是否使用魔法零食包？", 0.98),
            ([[260, 400], [380, 400], [380, 445], [260, 445]], "确定", 0.99),
            ([[430, 400], [550, 400], [550, 445], [430, 445]], "取消", 0.99),
        ]
        ctx_cancel = _构造上下文([含零食包确认OCR, []])
        self.assertTrue(ctx_cancel.清理零食提示弹窗(画面))
        ctx_cancel.点击已确认安全按钮.assert_called_once_with(490, 422, 延时=500)
        self.assertEqual(
            识别器.识别战后奖励按钮(画面, 含零食包确认OCR),
            ("安全关闭零食弹窗", (490, 422)),
        )

        # 3) 仅有「确定/確定/OK/继续/好的/知道了」且无取消/X 时，硬拦截 0 次点击
        for 禁止词 in ("确定", "確定", "OK", "继续", "好的", "知道了", "领取并使用"):
            仅确认OCR = [
                ([[220, 150], [580, 150], [580, 195], [220, 195]], "魔法零食包确认使用", 0.98),
                ([[340, 420], [460, 420], [460, 465], [340, 465]], 禁止词, 0.99),
            ]
            ctx_block = _构造上下文([仅确认OCR])
            self.assertFalse(ctx_block.清理零食提示弹窗(画面), 禁止词)
            ctx_block.点击已确认安全按钮.assert_not_called()
            ctx_block.点击.assert_not_called()
            self.assertIsNone(识别器.识别战后奖励按钮(画面, 仅确认OCR), 禁止词)

        # 4) 泛词「临时仓库/已生效/自动生效」与子串「rookie(含ok)」不再误触发
        泛词OCR = [
            ([[220, 150], [580, 150], [580, 195], [220, 195]], "临时仓库已生效", 0.98),
            ([[340, 420], [460, 420], [460, 465], [340, 465]], "rookie", 0.99),
        ]
        ctx_broad = _构造上下文([泛词OCR])
        self.assertFalse(ctx_broad.清理零食提示弹窗(画面))
        self.assertIsNone(识别器.识别战后奖励按钮(画面, 泛词OCR))

    def test_snack_popup_with_use_or_activate_button_strictly_blocked(self):
        """仅有「立即使用/激活/兑换/领取并激活」消耗按钮且无安全关闭点时，硬拦截 0 次点击。"""
        画面 = np.zeros((600, 800, 3), dtype=np.uint8)
        for 动作 in ("立即使用", "使用", "激活", "兑换", "领取并激活", "Use", "Activate"):
            ctx = _构造上下文([
                [
                    ([[250, 120], [540, 120], [540, 160], [250, 160]], "魔法零食 部落城堡切片", 0.96),
                    ([[330, 440], [470, 440], [470, 485], [330, 485]], 动作, 0.99),
                ],
            ])
            self.assertFalse(ctx.清理零食提示弹窗(画面), 动作)
            ctx.点击已确认安全按钮.assert_not_called()
            ctx.点击.assert_not_called()

        # 页面识别器同样绝不返回消耗按钮
        识别器 = 页面识别器.__new__(页面识别器)
        self.assertIsNone(
            识别器.识别战后奖励按钮(
                画面,
                [
                    ([[250, 120], [550, 120], [550, 160], [250, 160]], "魔法零食包", 0.96),
                    ([[340, 440], [460, 440], [460, 485], [340, 485]], "领取并激活", 0.99),
                ],
            )
        )

    def test_snack_popup_with_gem_or_buy_danger_word_blocked(self):
        """弹窗混入宝石模板或购买/通行证/免费礼包危险词时，立即拦截 0 次点击。"""
        画面 = np.zeros((600, 800, 3), dtype=np.uint8)
        # 1) 中央宝石模板命中
        ctx_gem = _构造上下文(
            [[([[250, 120], [540, 120], [540, 160], [250, 160]], "魔法零食已生效", 0.96)]],
            宝石命中="宝石.bmp@0.92",
        )
        self.assertFalse(ctx_gem.清理零食提示弹窗(画面))
        ctx_gem.点击已确认安全按钮.assert_not_called()

        # 2) 混入危险词
        for 危险文案 in ("购买零食礼包", "免费领取制作通行证", "特惠宝石"):
            ctx_word = _构造上下文([
                [
                    ([[250, 120], [540, 120], [540, 160], [250, 160]], f"魔法零食 {危险文案}", 0.96),
                    ([[340, 440], [460, 440], [460, 485], [340, 485]], "确定", 0.98),
                ],
            ])
            self.assertFalse(ctx_word.清理零食提示弹窗(画面), 危险文案)
            ctx_word.点击已确认安全按钮.assert_not_called()

    def test_login_auto_active_snack_popup_closed_without_timeout(self):
        """登录阶段出现 24h 到期魔法零食自动生效提示弹窗时，仅通过 X/关闭安全关闭并复核消失。"""
        画面 = np.zeros((600, 800, 3), dtype=np.uint8)
        ctx = _构造上下文([
            [
                ([[210, 140], [590, 140], [590, 190], [210, 190]], "魔法零食已自动生效！", 0.97),
                ([[650, 80], [690, 80], [690, 118], [650, 118]], "X", 0.96),
            ],
            [],
        ])
        self.assertTrue(ctx.清理零食提示弹窗(画面))
        ctx.点击已确认安全按钮.assert_called_once_with(670, 99, 延时=500)

    def test_safe_standby_recovers_from_snack_popup_with_retry_cap(self):
        """安全待命遇到零食提示弹窗：连续两帧确认后关闭，最多尝试 2 次不死循环。"""
        from 线程.自动化机器人 import 自动化机器人
        from unittest.mock import patch

        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.停止原因 = ""
        机器人.继续事件 = threading.Event()
        机器人.继续事件.set()
        机器人._等待暂停事件 = None
        机器人._防休眠 = None
        机器人._已记录无敌对等待 = False
        机器人.记录日志 = Mock()

        时间步 = [10.0]

        def _单调时间():
            时间步[0] += 3.0
            return 时间步[0]

        页面序列 = iter([
            SimpleNamespace(页面="零食提示弹窗", 世界="主世界", 可信度=0.95),
            SimpleNamespace(页面="零食提示弹窗", 世界="主世界", 可信度=0.95),
        ])
        默认主页 = SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.95)
        上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            识别点击画面=Mock(side_effect=lambda 强制=True: next(页面序列, 默认主页)),
            清理零食提示弹窗=Mock(return_value=True),
            _最近点击页面结果=None,
            _战斗中=False,
        )
        with patch("线程.自动化机器人._安全待命单调时间", side_effect=_单调时间), \
             patch.object(机器人.停止事件, "wait", return_value=False):
            恢复结果 = 机器人._等待人工恢复主世界(上下文, "测试零食弹窗恢复", 允许断线重连=False)
        self.assertTrue(恢复结果)
        上下文.清理零食提示弹窗.assert_called_once()


if __name__ == "__main__":
    unittest.main()

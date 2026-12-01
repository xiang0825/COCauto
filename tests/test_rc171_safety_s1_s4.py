import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from 任务流程.兵种或法术升级.完成兵种或法术升级 import 完成兵种或法术升级任务
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建筑升级.升级安全识别 import 定位安全升级按钮
from 任务流程.战宠升级.完成宠物升级 import 完成宠物升级任务
from 任务流程.战宠升级.打开要升级的宠物 import 打开要升级的宠物任务
from 任务流程.活动.部落竞赛 import 是墙类任务
from 核心.鼠标操作 import 鼠标控制器


def _框(cx: int, cy: int, w: int = 60, h: int = 24):
    x1, x2 = cx - w // 2, cx + w // 2
    y1, y2 = cy - h // 2, cy + h // 2
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


class S1_S2_升级安全识别测试(unittest.TestCase):
    def test_S1_实验室升级含宝石或购买危险词被拦截(self):
        for 危险文案 in ("使用宝石立即完成", "購買金幣", "立即完成"):
            任务 = 完成兵种或法术升级任务.__new__(完成兵种或法术升级任务)
            任务.上下文 = SimpleNamespace(
                op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=object())),
                置脚本状态=Mock(),
                点击=Mock(return_value=True),
                安全返回键=Mock(return_value=True),
            )
            任务.执行OCR识别 = Mock(return_value=[
                (_框(550, 420), "圣水", 0.99),
                (_框(610, 420), "4500000", 0.99),
                (_框(580, 450), 危险文案, 0.99),
                (_框(585, 495), "确认", 0.99),
            ])
            with patch(
                "任务流程.兵种或法术升级.完成兵种或法术升级.是否包含指定颜色_HSV",
                return_value=False,
            ):
                self.assertFalse(任务.执行(), 危险文案)
            任务.上下文.点击.assert_not_called()

    def test_S1_实验室与战宠简繁体正常货币放行并动态点击(self):
        用例 = [
            (完成兵种或法术升级任务, "任务流程.兵种或法术升级.完成兵种或法术升级.是否包含指定颜色_HSV", "圣水", "确认", (594, 502)),
            (完成兵种或法术升级任务, "任务流程.兵种或法术升级.完成兵种或法术升级.是否包含指定颜色_HSV", "聖水", "確認", (602, 488)),
            (完成宠物升级任务, "任务流程.战宠升级.完成宠物升级.是否包含指定颜色_HSV", "暗黑重油", "确认", (568, 506)),
            (完成宠物升级任务, "任务流程.战宠升级.完成宠物升级.是否包含指定颜色_HSV", "暗黑重油", "升級", (612, 496)),
        ]
        for 任务类, hsv补丁路径, 货币, 按钮字, 期望点 in 用例:
            任务 = 任务类.__new__(任务类)
            任务.上下文 = SimpleNamespace(
                op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=object())),
                置脚本状态=Mock(),
                点击=Mock(return_value=True),
                安全返回键=Mock(return_value=True),
            )
            任务.执行OCR识别 = Mock(return_value=[
                (_框(540, 420), 货币, 0.99),
                (_框(610, 420), "240000", 0.99),
                (_框(*期望点), 按钮字, 0.99),
            ])
            with patch(hsv补丁路径, return_value=False):
                self.assertTrue(任务.执行(), (任务类.__name__, 按钮字))
            任务.上下文.点击.assert_called_once_with(*期望点)

    def test_S1_打开宠物识别繁体完成升級和級(self):
        for 文案 in ("完成升級", "升至10級"):
            任务 = 打开要升级的宠物任务.__new__(打开要升级的宠物任务)
            任务.欲打开的宠物 = "独角"
            任务.上下文 = SimpleNamespace(置脚本状态=Mock())
            任务.执行OCR识别 = Mock(return_value=[(_框(650, 200), 文案, 0.95)])
            任务.关闭战宠小屋页面 = Mock(return_value=True)

            self.assertFalse(任务.执行(), 文案)
            任务.关闭战宠小屋页面.assert_called_once()

    def test_S2_繁简危险词与繁简混排均被拦截(self):
        按钮区域 = (500, 455, 670, 540)
        费用区域 = (460, 380, 680, 540)
        按钮标签 = {"确认", "確認", "升级", "升級"}

        # 正常基线放行
        基线 = [
            (_框(530, 420), "金幣", 0.99),
            (_框(610, 420), "3200000", 0.99),
            (_框(580, 495), "確認", 0.99),
        ]
        self.assertEqual(
            定位安全升级按钮(基线, 按钮区域, 费用区域, 按钮标签),
            (580, 495),
        )

        # 各类繁简危险词均拦截
        for 危险词 in (
            "使用寶石購買金幣",
            "購買",
            "馬上完成",
            "使用寶石",
            "加速",
            "跳过",
            "跳過",
            "特惠",
            "礼包",
            "禮包",
            "月卡",
            "通行证",
            "通行證",
        ):
            数据 = list(基线) + [(_框(580, 450), 危险词, 0.99)]
            self.assertIsNone(
                定位安全升级按钮(数据, 按钮区域, 费用区域, 按钮标签),
                f"危险词未被拦截: {危险词}",
            )


class S3_部落竞赛墙类拉黑测试(unittest.TestCase):
    def test_S3_繁简围墙与OCR错字均被拉黑且不误伤兵种(self):
        for 文本 in (
            "摧毁25块围墙",
            "摧毀25塊牆",
            "摧毀牆",
            "摧毀30塊圍牆",
            "在多人对战中拆摘50块",
            "拆瘤25块",
            "拆境50块",
            "破墙专家任务",
            "炸墙50段",
            "撞墙任务",
            "摧毁墙体25块",
        ):
            self.assertTrue(是墙类任务(文本), f"应拉黑但未拉黑: {文本}")

        for 正常文本 in (
            "在1场多人对战中赢得1颗胜利之星，至少需使用城墙破坏者x1",
            "在多人对战中摧毁3座城墙炮",
            "在多人对战中掠夺500000金币",
        ):
            self.assertFalse(是墙类任务(正常文本), f"不应误伤: {正常文本}")


class S4_点击已确认安全按钮竞态测试(unittest.TestCase):
    def test_S4_延时期间并发点击仍走安全检查回调且结束后回调完整(self):
        设备 = SimpleNamespace(
            触控=Mock(return_value=True),
            滑动=Mock(return_value=True),
        )
        鼠标 = 鼠标控制器(设备)
        安全回调调用次数 = 0
        并发已触发 = threading.Event()
        并发结果 = []

        def 安全回调():
            nonlocal 安全回调调用次数
            安全回调调用次数 += 1
            return True  # 模拟阻断普通点击

        鼠标._安全点击检查回调 = 安全回调

        上下文 = 任务上下文.__new__(任务上下文)
        上下文.停止事件 = threading.Event()
        上下文.鼠标 = 鼠标
        上下文.置脚本状态 = Mock()

        def 模拟延时(毫秒):
            # 在延时期间启动并发线程发起普通左键点击，验证仍受安全回调保护
            def 并发点击():
                鼠标.移动到(100, 100)
                并发结果.append(鼠标.左键点击())
                并发已触发.set()

            t = threading.Thread(target=并发点击)
            t.start()
            t.join(timeout=2.0)

        上下文.脚本延时 = 模拟延时

        self.assertTrue(上下文.点击已确认安全按钮(262, 378, 延时=50))
        self.assertTrue(并发已触发.is_set())
        # 并发普通点击必须被安全回调拦截
        self.assertEqual(并发结果, [False])
        self.assertGreaterEqual(安全回调调用次数, 1)
        # 已确认按钮触控成功一次（且只有这一次，并发普通点击未触控）
        设备.触控.assert_called_once_with(262, 378)
        # 结束后安全回调保持不变
        self.assertIs(鼠标._安全点击检查回调, 安全回调)


if __name__ == "__main__":
    unittest.main()

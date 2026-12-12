import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2

from 模块 import 战斗奖励选择 as 奖励

样本 = Path(__file__).parent / "回放样本" / "16比9" / "battle_reward_choice_20261210_183504.jpg"


def 框(x1, y1, x2, y2, 文本):
    return [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 文本, 0.99]


# 800x600 逻辑坐标下的真实 OCR 结果（来自样本图）。
样本OCR = [
    框(357, 94, 439, 117, "选择一项奖励！"),
    框(218, 318, 261, 340, "X106"),
    框(369, 315, 434, 339, "122698"),
    框(224, 367, 255, 390, "石材"),
    框(386, 368, 415, 388, "金币"),
    框(527, 367, 594, 389, "冰霜大雪怪"),
    框(222, 389, 258, 405, "活动货币"),
    框(714, 419, 744, 437, "推率"),
    框(47, 442, 72, 457, "放弃"),
    框(236, 454, 272, 468, "0/1000"),
]


class 战斗奖励解析测试(unittest.TestCase):
    def test_样本OCR解析三张卡片并优先活动材料(self):
        self.assertTrue(奖励.标题确认(样本OCR))
        卡片 = 奖励.解析奖励卡片(样本OCR)
        self.assertEqual([卡.类型 for 卡 in 卡片], ["材料", "金币", "兵种"])
        self.assertEqual(卡片[0].数量, 106)
        self.assertEqual((卡片[0].已有, 卡片[0].上限), (0, 1000))
        self.assertEqual(卡片[1].数量, 122698)
        选中 = 奖励.选择奖励卡片(卡片)
        self.assertEqual(选中.序号, 0)
        x, y = 选中.点击坐标
        self.assertTrue(178 <= x <= 306 and 183 <= y <= 446)

    def test_材料已满改选资源(self):
        ocr = [项 for 项 in 样本OCR if 项[1] != "0/1000"] + [框(236, 454, 272, 468, "1000/1000")]
        选中 = 奖励.选择奖励卡片(奖励.解析奖励卡片(ocr))
        self.assertEqual(选中.类型, "金币")

    def test_暗黑重油优先于金币圣水(self):
        ocr = [
            框(360, 94, 440, 117, "选择一项奖励！"),
            框(220, 318, 262, 340, "900000"), 框(225, 367, 256, 390, "圣水"),
            框(380, 318, 420, 340, "4500"), 框(370, 367, 430, 390, "暗黑重油"),
            框(530, 367, 594, 389, "野蛮人"),
        ]
        选中 = 奖励.选择奖励卡片(奖励.解析奖励卡片(ocr))
        self.assertEqual(选中.类型, "暗黑重油")

    def test_无标题不确认(self):
        self.assertFalse(奖励.标题确认([框(330, 94, 470, 117, "胜利")]))
        self.assertFalse(奖励.标题确认([框(330, 300, 470, 320, "选择一项奖励")]))

    def test_区域偏移(self):
        左, 上 = 奖励.OCR区域[:2]
        偏移OCR = [[[[x - 左, y - 上] for x, y in 项[0]], 项[1], 项[2]] for 项 in 样本OCR]
        self.assertTrue(奖励.标题确认(偏移OCR, (左, 上)))
        self.assertEqual(len(奖励.解析奖励卡片(偏移OCR, (左, 上))), 3)


class 战斗奖励框架流程测试(unittest.TestCase):
    def _上下文(self, ocr结果, 点击后页面):
        from 任务流程.基础任务框架 import 任务上下文

        上下文 = 任务上下文.__new__(任务上下文)
        日志 = []
        点击 = []
        上下文.置脚本状态 = lambda 文本, *a, **k: 日志.append(文本)
        上下文.脚本延时 = lambda *a, **k: None
        上下文.局部OCR = lambda 区域: ocr结果(区域)
        上下文.点击已确认安全按钮 = lambda x, y, 延时=100: 点击.append((x, y)) or True
        上下文.识别点击画面 = lambda *a, **k: SimpleNamespace(页面=点击后页面)
        return 上下文, 日志, 点击

    def test_标题确认后点击材料卡并放行(self):
        左, 上 = 奖励.OCR区域[:2]
        偏移OCR = [[[[x - 左, y - 上] for x, y in 项[0]], 项[1], 项[2]] for 项 in 样本OCR]
        上下文, 日志, 点击 = self._上下文(lambda 区域: 偏移OCR, "战斗中")
        上下文._战斗奖励弹窗已确认 = True
        self.assertTrue(上下文.尝试选择战斗奖励())
        self.assertEqual(点击, [(242, 290)])
        self.assertFalse(上下文._战斗奖励弹窗已确认)

    def test_无标题不点击(self):
        上下文, 日志, 点击 = self._上下文(lambda 区域: [], "战斗中")
        self.assertFalse(上下文.尝试选择战斗奖励())
        self.assertEqual(点击, [])

    def test_点击后仍在奖励页返回失败并限次(self):
        左, 上 = 奖励.OCR区域[:2]
        偏移OCR = [[[[x - 左, y - 上] for x, y in 项[0]], 项[1], 项[2]] for 项 in 样本OCR]
        def ocr(区域):
            if 区域 == 奖励.标题区域:
                return [[[[x - 区域[0], y - 区域[1]] for x, y in 样本OCR[0][0]], 样本OCR[0][1], 0.99]]
            return 偏移OCR
        上下文, 日志, 点击 = self._上下文(ocr, "战斗奖励选择")
        for _ in range(5):
            self.assertFalse(上下文.尝试选择战斗奖励())
        self.assertEqual(len(点击), 3)

    def test_上下文OCR助手裁剪并调用共享引擎(self):
        from 任务流程.基础任务框架 import 任务上下文

        上下文 = 任务上下文.__new__(任务上下文)
        调用 = []
        上下文.op = SimpleNamespace(获取屏幕图像cv=lambda *区域: 调用.append(区域) or "图")
        上下文.获取OCR引擎 = lambda: (lambda 图: ([["框", "文本", 0.9]], 0.1))
        self.assertEqual(上下文.局部OCR((1, 2, 3, 4)), [["框", "文本", 0.9]])
        self.assertEqual(调用, [(1, 2, 3, 4)])


@unittest.skipUnless(样本.exists(), "缺少奖励页样本")
class 战斗奖励真实OCR测试(unittest.TestCase):
    def test_样本图真实OCR选材料卡(self):
        from 模块.检测.OCR识别器 import 安全OCR引擎

        图 = cv2.resize(cv2.imread(str(样本)), (800, 600))
        x1, y1, x2, y2 = 奖励.OCR区域
        结果 = 安全OCR引擎()(图[y1:y2, x1:x2])
        结果 = 结果[0] if isinstance(结果, tuple) else 结果
        self.assertTrue(奖励.标题确认(结果, (x1, y1)))
        选中 = 奖励.选择奖励卡片(奖励.解析奖励卡片(结果, (x1, y1)))
        self.assertEqual((选中.序号, 选中.类型), (0, "材料"))

    def test_实机黏土帧真实OCR选材料卡(self):
        from 模块.检测.OCR识别器 import 安全OCR引擎

        路径 = 样本.with_name("battle_reward_choice_clay_20261211.jpg")
        图 = cv2.resize(cv2.imread(str(路径)), (800, 600))
        x1, y1, x2, y2 = 奖励.OCR区域
        结果 = 安全OCR引擎()(图[y1:y2, x1:x2])
        结果 = 结果[0] if isinstance(结果, tuple) else 结果
        self.assertTrue(奖励.标题确认(结果, (x1, y1)))
        卡片 = 奖励.解析奖励卡片(结果, (x1, y1))
        self.assertEqual([卡.类型 for 卡 in 卡片], ["材料", "圣水", "兵种"])
        self.assertEqual((卡片[0].已有, 卡片[0].上限), (100, 1000))
        self.assertEqual(奖励.选择奖励卡片(卡片).序号, 0)



@unittest.skipUnless(样本.exists(), "缺少奖励页样本")
class 选奖励太慢不停手测试(unittest.TestCase):
    """2026-12-13 03:06 实机：弹出到选完 4.3 秒，超过候选 3 秒上限，被当成异常停手，王技能没放。"""

    def test_读到标题后重新计时_弹窗还在也不算超时(self):
        import threading

        from 任务流程.基础任务框架 import 任务上下文
        from 模块.检测 import 页面识别器 as 识别模块
        from 模块.检测.模板匹配器 import 模板匹配引擎

        钟 = [100.0]
        图 = cv2.resize(cv2.imread(str(样本)), (800, 600))
        识别器 = 识别模块.页面识别器(模板匹配引擎(图片库路径="img"))
        左, 上 = 奖励.OCR区域[:2]
        偏移OCR = [[[[x - 左, y - 上] for x, y in 项[0]], 项[1], 项[2]] for 项 in 样本OCR]
        上下文 = 任务上下文.__new__(任务上下文)
        上下文.停止事件, 上下文.页面恢复失败 = threading.Event(), False
        日志, 页面们 = [], []
        上下文.置脚本状态 = lambda 文本, *a, **k: 日志.append(文本)
        上下文.脚本延时 = lambda 毫秒=0, *a, **k: 钟.__setitem__(0, 钟[0] + 毫秒 / 1000)
        上下文._获取点击页面识别器 = lambda: 识别器
        上下文.局部OCR = lambda 区域: 偏移OCR
        上下文.点击已确认安全按钮 = lambda *a, **k: True

        def 识别画面(*_a, **_k):
            # 弹窗的关闭动画还要两张画面才结束。
            结果 = 识别器.识别(图.copy(), 战斗中=True) if len(页面们) < 2 else SimpleNamespace(页面="战斗中")
            页面们.append(结果.页面)
            return 结果

        上下文.识别点击画面 = 识别画面
        with mock.patch.object(识别模块, "_奖励候选单调时间", lambda: 钟[0]):
            self.assertIn(识别器.识别(图.copy(), 战斗中=True).页面, {"战斗过渡", "战斗奖励选择"})
            钟[0] += 2.6      # 读三张卡片很慢
            self.assertTrue(上下文.尝试选择战斗奖励())
        self.assertEqual(页面们, ["战斗奖励选择", "战斗奖励选择", "战斗中"])
        self.assertFalse(上下文.停止事件.is_set())


if __name__ == "__main__":
    unittest.main()

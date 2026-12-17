"""rc247：新版英雄确认窗「将大守护者升至18级？」只画币种图标，旧识别认不出。"""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import cv2

from 任务流程.建筑升级.升级英雄 import 升级英雄任务

夹具 = os.path.join(
    os.path.dirname(__file__), "fixtures", "rc246", "大守护者升级确认窗.png"
)


def _框(cx, cy, 宽=40, 高=16):
    return [[cx - 宽 / 2, cy - 高 / 2], [cx + 宽 / 2, cy - 高 / 2],
            [cx + 宽 / 2, cy + 高 / 2], [cx - 宽 / 2, cy + 高 / 2]]


# 12/17 19:47 实机帧的 OCR（800×600 坐标），右侧抽屉价格一并保留。
确认窗OCR = [
    (_框(787, 18, 16), "X", 0.9),
    (_框(398, 43, 200), "将大守护者升至18级？", 0.99),
    (_框(708, 47, 16), "X", 0.9),
    (_框(449, 117, 60), "生命值：", 0.99),
    (_框(628, 117, 80), "每秒伤害值：", 0.99),
    (_框(464, 136, 70), "1199+25", 0.99),
    (_框(768, 223, 50), "47500", 0.99),
    (_框(759, 269, 60), "2550000", 0.99),
    (_框(548, 432, 160), "使用黄金令牌最高可省：", 0.99),
    (_框(508, 460, 60), "510000", 0.99),
    (_框(611, 460, 80), "2小时24分钟", 0.99),
    (_框(561, 504, 36), "确认", 0.99),
    (_框(678, 509, 60), "升级时间", 0.99),
    (_框(549, 523, 70), "2550000", 0.99),
    (_框(677, 537, 50), "12小时", 0.99),
    (_框(550, 542, 70), "B100 000", 0.9),
]


def _任务(允许升王: bool, 识别页面=None):
    图 = cv2.imread(夹具)
    任务 = 升级英雄任务.__new__(升级英雄任务)
    任务.要升级的英雄 = "大守护者"
    任务.安全跳过 = False
    任务.上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图)),
        允许升王=Mock(return_value=允许升王),
        点击已确认安全按钮=Mock(return_value=True),
        点击=Mock(return_value=True),
        脚本延时=Mock(),
        识别点击画面=Mock(return_value=识别页面 or SimpleNamespace(
            页面="主世界主页", 世界="主世界", 依据=())),
        置脚本状态=Mock(),
        页面恢复失败=False,
        _最近存在合法消耗=False,
    )
    # 第一次是确认窗；点完后再读一次为空（窗已关）。
    任务.执行OCR识别 = Mock(side_effect=[确认窗OCR, []])
    任务.关闭英雄升级页面 = Mock(return_value=True)
    return 任务


class 新版英雄确认窗测试(unittest.TestCase):
    def test_旧识别认不出新版确认窗(self):
        图 = cv2.imread(夹具)
        self.assertFalse(升级英雄任务._识别英雄升级确认页(确认窗OCR, 图, "大守护者"))

    def test_新手号点亮绿确认钮提交(self):
        任务 = _任务(允许升王=True)
        self.assertTrue(任务.执行())
        任务.上下文.点击已确认安全按钮.assert_called_once()
        x, y = 任务.上下文.点击已确认安全按钮.call_args[0][:2]
        # 绿色确认钮在 800×600 约 (497..625, 488..558)，不能点到右侧升级时间卡或上方令牌条。
        self.assertTrue(500 <= x <= 620 and 495 <= y <= 550, (x, y))
        self.assertTrue(任务.上下文._最近存在合法消耗)
        任务.上下文.点击.assert_not_called()

    def test_大号不点确认_王留给用户(self):
        任务 = _任务(允许升王=False)
        self.assertFalse(任务.执行())
        任务.上下文.点击已确认安全按钮.assert_not_called()
        任务.上下文.点击.assert_not_called()
        self.assertTrue(任务.安全跳过)
        任务.关闭英雄升级页面.assert_called_once()

    def test_标题不是目标英雄不点(self):
        任务 = _任务(允许升王=True)
        任务.要升级的英雄 = "弓箭女皇"
        self.assertFalse(任务.执行())
        任务.上下文.点击已确认安全按钮.assert_not_called()

    def test_点完窗还在算失败不报成功(self):
        任务 = _任务(允许升王=True)
        任务.执行OCR识别 = Mock(side_effect=[确认窗OCR, 确认窗OCR])
        self.assertFalse(任务.执行())
        self.assertTrue(任务.安全跳过)
        self.assertFalse(任务.上下文._最近存在合法消耗)

    def test_提交后剩建造菜单就收起(self):
        菜单 = SimpleNamespace(页面="建造菜单展开", 世界="未知", 依据=())
        任务 = _任务(允许升王=True, 识别页面=菜单)
        任务._收起剩下的建造菜单 = Mock(return_value=True)
        self.assertTrue(任务.执行())
        任务._收起剩下的建造菜单.assert_called_once()


if __name__ == "__main__":
    unittest.main()

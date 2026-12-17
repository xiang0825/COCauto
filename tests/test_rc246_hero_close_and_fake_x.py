"""rc246：英雄详情关掉后收起建造菜单；熔岩墙红块不再当成建筑详情关闭钮。"""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建筑升级.升级英雄 import 升级英雄任务

夹具 = os.path.join(
    os.path.dirname(__file__), "fixtures", "rc246", "选中升级中建筑_无关闭钮.png"
)

_操作条OCR = (
    [
        ([[135, 470], [200, 470], [200, 490], [135, 490]], "信息", 0.99),
        ([[215, 470], [280, 470], [280, 490], [215, 490]], "取消", 0.99),
        ([[290, 490], [355, 490], [355, 508], [290, 508]], "立即完成", 0.99),
        ([[445, 490], [510, 490], [510, 508], [445, 508]], "加速建筑工人", 0.99),
    ],
    None,
)


def _上下文(ocr返回):
    上下文 = 任务上下文.__new__(任务上下文)
    上下文.获取OCR引擎 = Mock(return_value=Mock(return_value=ocr返回))
    return 上下文


class 假关闭钮测试(unittest.TestCase):
    def test_实机选中升级中建筑_熔岩墙红块不当关闭钮(self):
        图像 = cv2.imread(夹具)
        self.assertIsNotNone(图像)
        # 底部操作条确实有「取消/立即完成」，旧逻辑据此去点 (727,92) 的资源栏。
        self.assertIsNone(_上下文(_操作条OCR)._检测主世界建筑详情关闭点(图像))

    def test_没有白叉的纯红块不当关闭钮(self):
        图像 = np.zeros((600, 800, 3), dtype=np.uint8)
        cv2.rectangle(图像, (760, 30), (782, 54), (0, 0, 220), -1)
        self.assertIsNone(_上下文(_操作条OCR)._检测主世界建筑详情关闭点(图像))

    def test_红底白叉照常定位(self):
        图像 = np.zeros((600, 800, 3), dtype=np.uint8)
        cv2.rectangle(图像, (760, 30), (782, 54), (0, 0, 220), -1)
        cv2.line(图像, (764, 34), (778, 50), (255, 255, 255), 3)
        cv2.line(图像, (778, 34), (764, 50), (255, 255, 255), 3)
        点 = _上下文(_操作条OCR)._检测主世界建筑详情关闭点(图像)
        self.assertIsNotNone(点)
        self.assertLess(abs(点[0] - 771), 4)
        self.assertLess(abs(点[1] - 42), 4)


class 英雄详情关后收起建造菜单测试(unittest.TestCase):
    def _任务(self, 页面序列):
        任务 = 升级英雄任务.__new__(升级英雄任务)
        画面 = np.zeros((600, 800, 3), dtype=np.uint8)
        点击 = Mock(return_value=True)
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=画面)),
            _当前画面是英雄升级详情=Mock(return_value=True),
            点击=点击,
            点击已确认安全按钮=Mock(return_value=True),
            脚本延时=Mock(),
            识别点击画面=Mock(side_effect=页面序列),
            置脚本状态=Mock(),
            页面恢复失败=False,
        )
        任务._检测英雄殿堂关闭点 = Mock(side_effect=[(706, 47), None])
        任务.执行OCR识别 = Mock(return_value=[])
        return 任务

    def test_详情关后剩建造菜单_点红叉收起并回主页(self):
        菜单 = SimpleNamespace(页面="建造菜单展开", 世界="未知", 依据=())
        主页 = SimpleNamespace(页面="主世界主页", 世界="主世界", 依据=())
        任务 = self._任务([菜单, 主页])
        with patch(
            "任务流程.建造菜单公共.建造菜单助手._公共_关闭建造菜单"
        ) as 关菜单:
            self.assertTrue(任务.关闭英雄升级页面())
        关菜单.assert_called_once()
        self.assertFalse(任务.上下文.页面恢复失败)
        任务.上下文.点击已确认安全按钮.assert_called_once_with(706, 47, 延时=350)

    def test_单帧建造菜单候选也收起(self):
        候选 = SimpleNamespace(
            页面="未知", 世界="未知", 依据=("建造菜单展开候选需两帧一致确认",)
        )
        主页 = SimpleNamespace(页面="主世界主页", 世界="主世界", 依据=())
        任务 = self._任务([候选, 主页])
        with patch(
            "任务流程.建造菜单公共.建造菜单助手._公共_关闭建造菜单"
        ) as 关菜单:
            self.assertTrue(任务.关闭英雄升级页面())
        关菜单.assert_called_once()

    def test_收起后仍不在主页_照旧停手(self):
        菜单 = SimpleNamespace(页面="建造菜单展开", 世界="未知", 依据=())
        任务 = self._任务([菜单, 菜单, 菜单, 菜单])
        with patch("任务流程.建造菜单公共.建造菜单助手._公共_关闭建造菜单"):
            self.assertFalse(任务.关闭英雄升级页面())
        self.assertTrue(任务.上下文.页面恢复失败)

    def test_其他未知页面照旧停手不去关菜单(self):
        弹窗 = SimpleNamespace(页面="活动弹窗", 世界="未知", 依据=())
        任务 = self._任务([弹窗])
        with patch(
            "任务流程.建造菜单公共.建造菜单助手._公共_关闭建造菜单"
        ) as 关菜单:
            self.assertFalse(任务.关闭英雄升级页面())
        关菜单.assert_not_called()
        self.assertTrue(任务.上下文.页面恢复失败)


if __name__ == "__main__":
    unittest.main()

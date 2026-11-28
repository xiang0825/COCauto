"""rc169 F3：资源数字位数校验，防止 CTC 合并相邻相同数字写入错误状态。"""
import pathlib
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np

from 工具包.工具函数 import 估计资源数字位数, 单行资源识别, 合并相邻重复数字, _资源行白色数字范围
from 任务流程.夜世界.更新夜世界账号资源状态 import 更新夜世界资源状态任务

样本目录 = pathlib.Path(__file__).resolve().parent / "回放样本"


def _数字行(分组: list[int], 字宽=7, 字距=2, 组距=6, 高=13):
    """画一行白色描边数字块：每位一个独立白块，组间留千分位空格。"""
    彩色 = np.zeros((46, 120, 3), dtype=np.uint8)
    彩色[:, :] = (40, 160, 200)  # 黄色资源条（高饱和，不算白色）
    x = 10
    for 组序, 位数 in enumerate(分组):
        if 组序:
            x += 组距 - 字距
        for _ in range(位数):
            cv2.rectangle(彩色, (x - 1, 15), (x + 字宽, 16 + 高), (20, 20, 20), -1)
            cv2.rectangle(彩色, (x, 16), (x + 字宽 - 1, 15 + 高), (250, 250, 250), -1)
            x += 字宽 + 字距
    return 彩色


class 资源位数估计测试(unittest.TestCase):
    def test_按连通域与千分位分组估计位数(self):
        for 分组, 期望 in (([1, 3, 3], 7), ([2, 3, 3], 8), ([3, 3], 6), ([1, 3], 4)):
            with self.subTest(分组=分组):
                self.assertEqual(估计资源数字位数(_数字行(分组)), 期望)

    def test_分组不合法或位数过少时不约束(self):
        self.assertIsNone(估计资源数字位数(_数字行([2, 2, 3])))
        self.assertIsNone(估计资源数字位数(_数字行([3])))
        self.assertIsNone(估计资源数字位数(np.zeros((46, 120, 3), dtype=np.uint8)))
        self.assertIsNone(估计资源数字位数(None))

    def test_实机夜世界主页资源栏位数(self):
        路径 = 样本目录 / "standby_night_home_20261127_220053.png"
        图像 = cv2.imdecode(np.fromfile(路径, dtype=np.uint8), cv2.IMREAD_COLOR)
        行区 = 图像[3:105, 593:793]
        行高 = 行区.shape[0] // 2
        for 行 in (行区[:行高], 行区[行高:2 * 行高]):
            高, 宽 = 行.shape[:2]
            行 = 行[int(round(高 * 0.05)):int(round(高 * 0.95))]
            范围 = _资源行白色数字范围(行, int(round(宽 * 0.20)), int(round(宽 * 0.86)))
            self.assertIsNotNone(范围)
            self.assertEqual(估计资源数字位数(行[:, 范围[0]:范围[1]]), 7)

    def test_合并相邻重复数字(self):
        self.assertEqual(合并相邻重复数字("3644819"), "364819")
        self.assertEqual(合并相邻重复数字("1777970"), "17970")


class 单行资源识别位数校验测试(unittest.TestCase):
    def _OCR(self, 轻量, 完整=None):
        def 识别(_图, **参数):
            if 参数.get("use_det", True) is False:
                return ([[轻量, 0.9]], [0.0])
            return (完整 or [], [0.0])
        return Mock(side_effect=识别)

    def test_CTC合并的短读数被拒并改用完整OCR(self):
        图像 = _数字行([1, 3, 3])
        OCR = self._OCR("364819", [[[[0, 0], [10, 0], [10, 5], [0, 5]], "3 644 819", 0.96]])
        self.assertEqual(单行资源识别(OCR, 图像), 3644819)

    def test_完整OCR拆成两框时按横坐标拼接(self):
        图像 = _数字行([1, 3, 3])
        OCR = self._OCR("199205", [
            [[[98, 53], [182, 54], [181, 106], [97, 105]], "205", 0.99],
            [[[1, 55], [97, 55], [97, 103], [1, 103]], "1991", 0.99],
        ])
        self.assertEqual(单行资源识别(OCR, 图像), 1991205)

    def test_所有读数位数不符时返回0不写错误值(self):
        图像 = _数字行([1, 3, 3])
        OCR = self._OCR("602351", [[[[0, 0], [10, 0], [10, 5], [0, 5]], "6 023 51", 0.9]])
        self.assertEqual(单行资源识别(OCR, 图像), 0)

    def test_位数一致时照常采用轻量读数(self):
        图像 = _数字行([1, 3, 3])
        OCR = self._OCR("6023511")
        self.assertEqual(单行资源识别(OCR, 图像), 6023511)


class 夜世界资源不可信标记测试(unittest.TestCase):
    def _上下文(self, 旧资源):
        数据库 = Mock()
        数据库.获取最新完整状态.return_value = SimpleNamespace(
            状态数据={"夜世界资源": 旧资源} if 旧资源 else {}
        )
        return SimpleNamespace(数据库=数据库, 机器人标志="r", 置脚本状态=Mock())

    def test_识别失败保留上次值并标记不可信(self):
        旧 = {"金币": 2173970, "圣水": 3644819, "总资源": 5818789, "识别成功": True}
        上下文 = self._上下文(旧)
        任务 = 更新夜世界资源状态任务.__new__(更新夜世界资源状态任务)
        任务.上下文 = 上下文
        任务.识别当前资源 = Mock(return_value={"金币": 2173970, "圣水": 0, "识别成功": False})
        self.assertFalse(任务.执行())
        写入 = 上下文.数据库.更新状态.call_args.args[2]
        self.assertEqual((写入["金币"], 写入["圣水"]), (2173970, 3644819))
        self.assertTrue(写入["识别成功"])
        self.assertFalse(写入["可信"])
        self.assertFalse(上下文._夜世界资源可信)

    def test_识别成功写入并标记可信(self):
        上下文 = self._上下文(None)
        任务 = 更新夜世界资源状态任务.__new__(更新夜世界资源状态任务)
        任务.上下文 = 上下文
        任务.识别当前资源 = Mock(return_value={
            "金币": 2173970, "圣水": 3644819, "总资源": 5818789, "识别成功": True,
        })
        self.assertTrue(任务.执行())
        写入 = 上下文.数据库.更新状态.call_args.args[2]
        self.assertTrue(写入["可信"])
        self.assertTrue(上下文._夜世界资源可信)

    def test_没有历史可信值时失败不写库(self):
        上下文 = self._上下文(None)
        任务 = 更新夜世界资源状态任务.__new__(更新夜世界资源状态任务)
        任务.上下文 = 上下文
        任务.识别当前资源 = Mock(return_value={"金币": 0, "圣水": 0, "识别成功": False})
        self.assertFalse(任务.执行())
        上下文.数据库.更新状态.assert_not_called()


if __name__ == "__main__":
    unittest.main()

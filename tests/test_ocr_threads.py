import unittest

from 模块.检测.OCR识别器 import 平台默认OCR参数


class OCR线程数测试(unittest.TestCase):
    def test_Mac默认两线程(self):
        self.assertEqual(平台默认OCR参数({}, "darwin")["intra_op_num_threads"], 2)

    def test_Windows保持配置文件单线程(self):
        self.assertNotIn("intra_op_num_threads", 平台默认OCR参数({}, "win32"))

    def test_显式参数优先(self):
        self.assertEqual(平台默认OCR参数({"intra_op_num_threads": 1}, "darwin")["intra_op_num_threads"], 1)


if __name__ == "__main__":
    unittest.main()

"""rc183 实机：新版建造菜单点城墙分组后抽屉不收起、镜头拉近到选中墙，
整帧被宽松“结果横幅+回营视觉”判成战斗结算 0.94 → 安全返回键拒绝关闭建造菜单、
刷墙中止，回营流程还会去点“回营”（主页同位置是“战斗”按钮）。"""
import unittest
from pathlib import Path

import cv2

from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

夹具 = Path(__file__).parent / "fixtures"
根 = Path(__file__).resolve().parents[1]
实机帧 = (
    "home_wall_selected_build_menu_open_rc183.png",
    "home_wall_selected_build_menu_open2_rc183.png",
)


class 建造菜单选墙帧不是结算页测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.识别器 = 页面识别器(模板匹配引擎(图片库路径=根 / "img"))

    def _图(self, 名):
        图 = cv2.imread(str(夹具 / 名))
        self.assertIsNotNone(图, 名)
        return 图

    def test_夹具确实会触发宽松结算视觉(self):
        # 保证夹具复现了实机误判条件，而不是一张普通建造菜单图
        for 名 in 实机帧:
            self.assertGreaterEqual(self.识别器._结算结果视觉分数(self._图(名)), 0.90, 名)

    def test_建造菜单抽屉在场时识别为建造菜单而非战斗结算(self):
        for 名 in 实机帧:
            图 = self._图(名)
            单帧 = self.识别器._识别单帧(图)
            self.assertEqual(单帧.页面, "建造菜单候选", (名, 单帧.依据))
            # 两帧一致后确认为建造菜单展开，安全返回键才会关闭它
            self.识别器.识别(图)
            结果 = self.识别器.识别(图.copy())
            self.assertEqual(结果.页面, "建造菜单展开", (名, 结果.依据))

    def test_战斗中标志下不撤销结算视觉判据(self):
        # 撤销只在非战斗状态生效；战斗中仍走原有战斗/结算优先级
        图 = self._图(实机帧[0])
        结果 = self.识别器._识别单帧(图, 战斗中=True)
        self.assertNotEqual(结果.页面, "建造菜单候选")


if __name__ == "__main__":
    unittest.main()

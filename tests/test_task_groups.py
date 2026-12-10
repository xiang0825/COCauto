"""MAA 式任务组：组总开关、顺序展开、子任务归属。"""
import unittest

from 数据库.任务数据库 import (
    任务组定义列表, 任务计划定义列表, 任务计划是否启用, 任务组顺序, 子任务所属组, 子任务短名,
    按组展开顺序, 机器人设置,
)


class 任务组测试(unittest.TestCase):
    def test_每个任务都属于且只属于一个组(self):
        全部 = [子 for 组 in 任务组定义列表 for 子 in 组.子任务]
        self.assertEqual(sorted(全部), sorted(定义.键 for 定义 in 任务计划定义列表))
        self.assertEqual(len(全部), len(set(全部)))
        self.assertTrue(all(键 in 子任务短名 for 键 in 全部))
        self.assertTrue(all(键 in 子任务所属组 for 键 in 全部))

    def test_按组展开保持组内顺序并补齐缺失组(self):
        顺序 = 按组展开顺序(["upgrade", "main"])
        self.assertEqual(顺序[:6], ["wall", "building", "hero", "pet", "research", "keep_busy"])
        self.assertEqual(sorted(顺序), sorted(定义.键 for 定义 in 任务计划定义列表))
        self.assertEqual(任务组顺序(顺序)[:2], ["upgrade", "main"])

    def test_组停用后子任务不执行(self):
        设置 = 机器人设置(是否刷夜世界=True)
        self.assertTrue(任务计划是否启用(设置, "night_resource"))
        设置.已停用任务组 = ["night"]
        self.assertFalse(任务计划是否启用(设置, "night_resource"))


if __name__ == "__main__":
    unittest.main()

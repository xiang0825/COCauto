import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
from 任务流程.夜世界.夜世界打鱼.打开进攻页面任务 import 打开进攻页面 as 夜世界打开进攻页面
from 任务流程.夜世界.更新夜世界账号资源状态 import 更新夜世界资源状态任务


class RC179两项低风险遗留修复测试(unittest.TestCase):
    def test_夜世界打开进攻页面在主世界主页拒绝点击进攻入口(self):
        上下文 = SimpleNamespace(
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.88)
            ),
            点击=Mock(return_value=True),
            置脚本状态=Mock(),
            页面恢复失败=False,
        )
        任务 = 夜世界打开进攻页面.__new__(夜世界打开进攻页面)
        任务.上下文 = 上下文

        结果 = 任务.执行()
        self.assertFalse(结果)
        上下文.点击.assert_not_called()
        self.assertTrue(
            any("主世界主页" in 调用.args[0] for 调用 in 上下文.置脚本状态.call_args_list)
        )

    def test_更新夜世界资源状态在主世界拒绝把主世界资源写入夜世界(self):
        数据库 = SimpleNamespace(
            更新状态=Mock(),
            获取最新完整状态=Mock(return_value=None),
        )
        上下文 = SimpleNamespace(
            机器人标志="bot1",
            数据库=数据库,
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.86)
            ),
            置脚本状态=Mock(),
            _夜世界资源可信=True,
        )
        任务 = 更新夜世界资源状态任务.__new__(更新夜世界资源状态任务)
        任务.上下文 = 上下文
        任务.识别当前资源 = Mock(
            return_value={"金币": 5_000_000, "圣水": 4_000_000, "识别成功": True, "位数已校验": True}
        )

        结果 = 任务.执行()
        self.assertFalse(结果)
        self.assertFalse(上下文._夜世界资源可信)
        任务.识别当前资源.assert_not_called()
        数据库.更新状态.assert_not_called()

    def test_进攻入口超时边界识别到侦察页下一个按钮不跳过搜索评估(self):
        任务 = 打开进攻页面任务.__new__(打开进攻页面任务)
        任务._进攻入口超时后确认秒 = 1.0
        任务._是否出现下一个 = Mock(return_value=True)
        任务._识别已存在的战斗页面 = Mock(return_value="战斗中")

        上下文 = SimpleNamespace(
            停止事件=SimpleNamespace(is_set=lambda: False),
            op=SimpleNamespace(
                获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))
            ),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            _进攻入口最近确认战斗时间=time.monotonic(),
            _入口已进入战斗=False,
        )

        结果 = 任务._超时后接管已进入战斗(
            上下文, 已点击攻击入口=True, 已点击寻找目标=True
        )
        self.assertTrue(结果)
        self.assertFalse(上下文._入口已进入战斗)
        self.assertEqual(上下文.本场资源评分状态, "待评分")
        self.assertTrue(
            any("敌方搜索页" in 调用.args[0] for 调用 in 上下文.置脚本状态.call_args_list)
        )

    def test_进攻入口超时边界确认无下一个且在战斗中仍正常接管(self):
        任务 = 打开进攻页面任务.__new__(打开进攻页面任务)
        任务._进攻入口超时后确认秒 = 1.0
        任务._是否出现下一个 = Mock(return_value=False)
        任务._识别已存在的战斗页面 = Mock(return_value="战斗中")

        上下文 = SimpleNamespace(
            停止事件=SimpleNamespace(is_set=lambda: False),
            op=SimpleNamespace(
                获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))
            ),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            _进攻入口最近确认战斗时间=0.0,
            _入口已进入战斗=False,
        )

        结果 = 任务._超时后接管已进入战斗(
            上下文, 已点击攻击入口=True, 已点击寻找目标=True
        )
        self.assertTrue(结果)
        self.assertTrue(上下文._入口已进入战斗)


if __name__ == "__main__":
    unittest.main()

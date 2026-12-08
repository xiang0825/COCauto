import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.夜世界.收集圣水车 import 收集圣水车任务
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标, 取进攻方向


def _构造带高亮槽位图像(
    区域: tuple[int, int, int, int],
    高亮行数: int,
    *,
    底色: tuple[int, int, int] = (140, 90, 40),
    高亮色: tuple[int, int, int] = (200, 0, 255),
    偏移像素: int = 0,
) -> np.ndarray:
    图像 = np.zeros((600, 800, 3), dtype=np.uint8)
    左, 上, 右, 下 = 区域
    图像[上:下, 左:右] = 底色
    起行 = min(下, 上 + 偏移像素)
    止行 = min(下, 起行 + 高亮行数)
    if 止行 > 起行:
        图像[起行:止行, 左:右] = 高亮色
    return 图像


class T9英雄技能状态与空军集中测试(unittest.TestCase):
    def test_未部署高饱和头像英雄不误判为可用(self):
        任务 = 进攻任务.__new__(进攻任务)
        任务.模板识别 = Mock()
        任务.模板识别._安全加载模板.return_value = None
        区域 = (316, 493, 372, 594)
        # 约 20% 紫色像素，模拟亡灵王子/飞龙公爵未下场时的彩色头像。
        战前图像 = _构造带高亮槽位图像(区域, 高亮行数=20)
        当前图像 = 战前图像.copy()
        上下文 = SimpleNamespace(
            当前兵栏清单=[{
                "槽位": 5,
                "类别": "英雄",
                "名称": "英雄_亡灵王子",
                "区域": 区域,
            }],
            _战斗开始兵栏画面=战前图像,
            _本场已部署槽位=set(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=当前图像)),
            置脚本状态=Mock(),
        )
        状态 = 任务.识别英雄技能状态(上下文)
        self.assertEqual(状态["第5格/英雄_亡灵王子"], "未部署")

    def test_选中抬起但高亮未跃升的英雄不误判为可用(self):
        任务 = 进攻任务.__new__(进攻任务)
        任务.模板识别 = Mock()
        任务.模板识别._安全加载模板.return_value = None
        区域 = (377, 493, 433, 594)
        战前图像 = _构造带高亮槽位图像(区域, 高亮行数=20, 偏移像素=0)
        # 模拟卡片选中上移或轻微背景变化：变化比例 >= 4%，但高亮比例仍约 20%（增量 < 5%）。
        当前图像 = _构造带高亮槽位图像(区域, 高亮行数=20, 偏移像素=12)
        上下文 = SimpleNamespace(
            当前兵栏清单=[{
                "槽位": 6,
                "类别": "英雄",
                "名称": "英雄_飞龙公爵",
                "区域": 区域,
            }],
            _战斗开始兵栏画面=战前图像,
            _本场已部署槽位={6},
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=当前图像)),
            置脚本状态=Mock(),
        )
        状态 = 任务.识别英雄技能状态(上下文)
        self.assertEqual(状态["第6格/英雄_飞龙公爵"], "已部署/待复核")

    def test_真实落地高亮跃升的英雄正确判为可用(self):
        任务 = 进攻任务.__new__(进攻任务)
        任务.模板识别 = Mock()
        任务.模板识别._安全加载模板.return_value = None
        区域 = (316, 493, 372, 594)
        战前图像 = _构造带高亮槽位图像(区域, 高亮行数=18)
        # 落地后技能光环出现，高亮从约 18% 跃升至约 38%。
        当前图像 = _构造带高亮槽位图像(区域, 高亮行数=38)
        上下文 = SimpleNamespace(
            当前兵栏清单=[{
                "槽位": 5,
                "类别": "英雄",
                "名称": "英雄_亡灵王子",
                "区域": 区域,
            }],
            _战斗开始兵栏画面=战前图像,
            _本场已部署槽位={5},
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=当前图像)),
            置脚本状态=Mock(),
        )
        状态 = 任务.识别英雄技能状态(上下文)
        self.assertEqual(状态["第5格/英雄_亡灵王子"], "可用")

    def test_英雄技能备用点击后仍可用时状态收敛不再误报可用(self):
        任务 = 进攻任务.__new__(进攻任务)
        任务.模板识别 = Mock()
        任务.模板识别._安全加载模板.return_value = None
        区域 = (316, 493, 372, 594)
        战前图像 = _构造带高亮槽位图像(区域, 高亮行数=0)
        当前图像 = _构造带高亮槽位图像(区域, 高亮行数=35)
        日志 = []
        上下文 = SimpleNamespace(
            当前兵栏清单=[{
                "槽位": 5,
                "类别": "英雄",
                "名称": "英雄_亡灵王子",
                "区域": 区域,
            }],
            _战斗开始兵栏画面=战前图像,
            _本场已部署槽位={5},
            _本场已释放英雄技能=set(),
            _本场技能复核重试槽位=set(),
            _本场技能状态已收敛槽位=set(),
            英雄技能状态={"第5格/英雄_亡灵王子": "可用"},
            停止事件=SimpleNamespace(is_set=lambda: False),
            点击=Mock(return_value=True),
            脚本延时=lambda _毫秒: None,
            置脚本状态=日志.append,
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=当前图像)),
        )
        任务.战斗是否仍在进行 = Mock(return_value=True)
        兵栏项 = {"槽位": 5, "名称": "英雄_亡灵王子", "区域": 区域}

        self.assertTrue(任务.尝试释放英雄技能(上下文, 兵栏项))
        self.assertIn(5, 上下文._本场技能状态已收敛槽位)
        self.assertEqual(上下文.英雄技能状态["第5格/英雄_亡灵王子"], "已尝试/状态未变")
        # 后续轮询复核也不再回弹为“可用”。
        后续状态 = 任务.识别英雄技能状态(上下文)
        self.assertEqual(后续状态["第5格/英雄_亡灵王子"], "已尝试/状态未变")

    def test_英雄技能点击成功复核后同步更新上下文状态(self):
        任务 = 进攻任务.__new__(进攻任务)
        上下文 = SimpleNamespace(
            _本场已部署槽位={5},
            _本场已释放英雄技能=set(),
            英雄技能状态={"第5格/英雄_亡灵王子": "可用"},
            停止事件=SimpleNamespace(is_set=lambda: False),
            点击=Mock(return_value=True),
            脚本延时=lambda _毫秒: None,
            置脚本状态=Mock(),
        )
        任务.战斗是否仍在进行 = Mock(return_value=True)
        任务.识别英雄技能状态 = Mock(
            return_value={"第5格/英雄_亡灵王子": "已使用/不可用"}
        )
        兵栏项 = {
            "槽位": 5,
            "名称": "英雄_亡灵王子",
            "区域": (316, 493, 372, 594),
        }

        self.assertTrue(任务.尝试释放英雄技能(上下文, 兵栏项))
        self.assertEqual(上下文.英雄技能状态["第5格/英雄_亡灵王子"], "已使用/不可用")

    def test_雷龙飞龙主力在资源模式收敛到单侧不四角分兵(self):
        任务 = 进攻任务.__new__(进攻任务)
        日志 = []
        上下文 = SimpleNamespace(
            设置=SimpleNamespace(
                是否自动配兵=False,
                自动配兵玩法="资源优先",
                战利品优先级="均衡",
            ),
            当前兵栏清单=[
                {"槽位": 1, "类别": "兵种", "名称": "兵种_雷龙", "数量": 11},
                {"槽位": 2, "类别": "兵种", "名称": "兵种_飞龙", "数量": 1},
                {"槽位": 3, "类别": "兵种", "名称": "兵种_弓箭手", "数量": 2},
                {"槽位": 4, "类别": "攻城器械", "名称": "兵种_攻城战车", "数量": 1},
                {"槽位": 5, "类别": "英雄", "名称": "英雄_亡灵王子", "数量": 1},
                {"槽位": 6, "类别": "英雄", "名称": "英雄_飞龙公爵", "数量": 1},
            ],
            置脚本状态=日志.append,
        )
        任务.读取自适应进攻策略 = Mock(return_value="分散探索")
        目标列表 = [
            {"类别名称": "金库", "中心坐标": 坐标(580, 140), "置信度": 0.95, "靠近边缘": True},
            {"类别名称": "圣水瓶", "中心坐标": 坐标(610, 180), "置信度": 0.92, "靠近边缘": True},
            {"类别名称": "暗黑重油罐", "中心坐标": 坐标(540, 160), "置信度": 0.90, "靠近边缘": True},
            {"类别名称": "金库", "中心坐标": 坐标(200, 140), "置信度": 0.90, "靠近边缘": True},
            {"类别名称": "圣水瓶", "中心坐标": 坐标(200, 420), "置信度": 0.90, "靠近边缘": True},
            {"类别名称": "金库", "中心坐标": 坐标(590, 420), "置信度": 0.90, "靠近边缘": True},
        ]

        结果 = 任务.选择集中进攻目标(上下文, 目标列表)

        self.assertTrue(2 <= len(结果) <= 3)
        方向集合 = {取进攻方向(目标["中心坐标"]) for 目标 in 结果}
        self.assertEqual(len(方向集合), 1)
        self.assertEqual(上下文.本场进攻策略, "空军单侧集中推进")
        self.assertEqual(len(上下文.本场进攻方向), 1)
        self.assertTrue(any("空军主力集中策略" in 行 for 行 in 日志))

    def test_非空军普通资源流保持原有判定(self):
        上下文 = SimpleNamespace(
            当前兵栏清单=[
                {"槽位": 1, "类别": "兵种", "名称": "兵种_超级哥布林", "数量": 60},
                {"槽位": 2, "类别": "兵种", "名称": "兵种_雷龙", "数量": 1},
            ]
        )
        self.assertFalse(进攻任务._是否为空军主力阵容(上下文))

    def test_兵栏已确认无镜像法术时跳过镜像法术无效尝试(self):
        任务 = 进攻任务.__new__(进攻任务)
        任务.下法术 = Mock()
        日志 = []
        上下文 = SimpleNamespace(
            当前兵栏清单=[
                {"槽位": 1, "类别": "兵种", "名称": "兵种_雷龙", "数量": 11},
                {"槽位": 7, "类别": "药水", "名称": "法术_闪电法术", "数量": 11},
            ],
            置脚本状态=日志.append,
        )

        任务.执行镜像法术流程(上下文, [(580, 140), (610, 180)])

        任务.下法术.assert_not_called()
        self.assertTrue(any("无镜像法术" in 行 for 行 in 日志))


class T10夜世界圣水车增强测试(unittest.TestCase):
    def _构造任务(self, 屏幕=None):
        if 屏幕 is None:
            屏幕 = np.zeros((600, 800, 3), dtype=np.uint8)
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=屏幕)),
            置脚本状态=Mock(),
            保活心跳=Mock(),
            脚本延时=Mock(),
            点击=Mock(return_value=True),
            停止事件=SimpleNamespace(is_set=lambda: False),
        )
        任务 = object.__new__(收集圣水车任务)
        任务.上下文 = 上下文
        任务.模板识别 = Mock()
        return 任务

    def test_圣水车模板多尺度缩放命中并按缩放修正偏移(self):
        任务 = self._构造任务()
        任务.模板识别.执行原尺度优先匹配.return_value = (
            True,
            0.84,
            (550, 210),
            "夜世界圣水车_16比9.bmp",
            (0.92, 0.92),
            (520, 185, 580, 235),
        )
        任务.是否在危险区域内 = Mock(return_value=False)

        命中, (点击x, 点击y), 分数 = 任务._查找圣水车模板()

        self.assertTrue(命中)
        self.assertAlmostEqual(分数, 0.84)
        # 偏移 (2, 18) * 0.92 -> (2, 17)
        self.assertEqual((点击x, 点击y), (552, 227))
        self.assertEqual(
            任务.模板识别.执行原尺度优先匹配.call_args.kwargs.get("尺度列表"),
            收集圣水车任务.圣水车缩放尺度,
        )

    def test_海岸船锚点原尺度未命中时多尺度安全兜底(self):
        任务 = self._构造任务()
        屏幕 = np.zeros((600, 800, 3), dtype=np.uint8)
        # 在还原后的多尺度锚点 (624, 196) 绘制红白船体与水面，满足 rc185 颜色复核且避开右上宝石/护盾 HUD
        cx, cy = 624, 196
        屏幕[cy - 60:cy + 60, cx - 60:cx + 60] = (140, 60, 20)
        for 偏移 in range(-20, 20, 8):
            x = cx + 偏移
            屏幕[cy - 20:cy + 20, x:x + 4] = (30, 30, 220)
            屏幕[cy - 20:cy + 20, x + 4:x + 8] = (240, 240, 240)
        任务.上下文.op.获取屏幕图像cv.return_value = 屏幕
        任务.模板识别.执行最佳匹配.return_value = (0.64, (530, 168), "夜世界的船1.bmp")
        任务.模板识别.执行多尺度最佳匹配.return_value = (
            0.86,
            (544, 196),
            "夜世界的船3.bmp",
            (0.90, 0.90),
        )

        命中, (x, y), 分数 = 任务._查找海岸船锚点()

        self.assertTrue(命中)
        self.assertEqual((x, y), (624, 196))
        self.assertAlmostEqual(分数, 0.86)
        任务.模板识别.执行多尺度最佳匹配.assert_called_once()

    def test_船旁候选覆盖16比9偏移并跳过HUD和危险区域(self):
        任务 = self._构造任务()
        候选 = 任务._生成圣水车候选点(704, 196)
        坐标列表 = [(x, y) for x, y, _ in 候选]
        # 实机确认 16:9 偏移覆盖 (-132,+34) 与 (-144,+28)
        self.assertIn((572, 230), 坐标列表)
        self.assertIn((560, 224), 坐标列表)

        # 危险区域或 HUD 内的候选会被安全跳过，不产生误点，且保持心跳。
        任务._夜世界仍在前台 = Mock(return_value=True)
        任务._查找圣水车模板 = Mock(return_value=(False, (0, 0), 0.0))
        任务._查找海岸船锚点 = Mock(return_value=(True, (704, 196), 0.91))
        任务._生成圣水车候选点 = Mock(return_value=[
            (760, 560, "商店HUD误点"),
            (560, 224, "安全车位"),
        ])
        任务.是否在危险区域内 = Mock(side_effect=lambda x, y: x > 740 and y > 520)
        任务.尝试收集圣水 = Mock(return_value=True)

        self.assertTrue(任务.执行())
        任务.上下文.点击.assert_called_once_with(560, 224)
        self.assertGreaterEqual(任务.上下文.保活心跳.call_count, 2)

    def test_圣水车未找到时安全跳过并保持每轮心跳(self):
        任务 = self._构造任务()
        任务._夜世界仍在前台 = Mock(return_value=True)
        任务._查找圣水车模板 = Mock(return_value=(False, (0, 0), 0.0))
        任务._查找海岸船锚点 = Mock(return_value=(False, (0, 0), 0.0))
        任务._生成动态紫色候选点 = Mock(return_value=[])
        任务._边缘拖动 = Mock(return_value=True)

        self.assertFalse(任务.执行())
        self.assertTrue(任务._本轮未发现可收集圣水车)
        任务.上下文.点击.assert_not_called()
        self.assertEqual(任务._边缘拖动.call_count, 8)
        self.assertGreaterEqual(任务.上下文.保活心跳.call_count, 9)


if __name__ == "__main__":
    unittest.main()

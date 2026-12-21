import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标, 取进攻方向
from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务
from 任务流程.夜世界.夜世界打鱼.打开进攻页面任务 import 打开进攻页面
from 任务流程.夜世界.收集圣水车 import 收集圣水车任务
from 模块.ADB设备操作类 import ADB设备操作类


class 测试1_夜世界立即寻找已进战斗过渡不误判失败(unittest.TestCase):
    def _造任务与上下文(self, *, 护栏页面="", 复核序列=(), 宝石保护=False, 页面恢复失败=False):
        日志 = []
        队列 = list(复核序列)

        def 识别点击画面(强制=False):
            页面 = 队列.pop(0) if 队列 else "未知"
            结果 = SimpleNamespace(页面=页面, 世界="夜世界", 可信度=0.95)
            上下文._最近点击页面结果 = 结果
            return 结果

        def 模拟点击(x, y, 延时=None, 是否精确点击=False):
            if (x, y) == (58, 536):
                return True
            if 宝石保护:
                上下文._宝石保护已触发 = True
            if 护栏页面:
                上下文._最近点击页面结果 = SimpleNamespace(
                    页面=护栏页面, 世界="夜世界", 可信度=0.95, 依据="夜世界VS匹配过场0.95"
                )
            return False

        上下文 = SimpleNamespace(
            识别点击画面=Mock(side_effect=识别点击画面),
            点击=Mock(side_effect=模拟点击),
            脚本延时=Mock(),
            置脚本状态=Mock(side_effect=lambda 消息, *a, **k: 日志.append(消息)),
            停止事件=SimpleNamespace(is_set=lambda: False),
            _最近点击页面结果=None,
            _宝石保护已触发=False,
            _内存保护已触发=False,
            页面恢复失败=页面恢复失败,
        )
        任务 = 打开进攻页面.__new__(打开进攻页面)
        任务.上下文 = 上下文
        任务.是否出现开始进攻 = Mock(return_value=True)
        任务.是否出现进攻需要等待 = Mock(return_value=False)
        任务._查找立即寻找按钮中心 = Mock(return_value=(592, 396))
        return 任务, 上下文, 日志

    def test_点立即寻找后护栏已见战斗过渡随后新帧为未知仍判定成功(self):
        任务, 上下文, 日志 = self._造任务与上下文(
            护栏页面="战斗过渡",
            复核序列=("夜世界主页", "未知"),
        )
        self.assertTrue(任务.执行())
        self.assertTrue(any("判定点击已生效" in m for m in 日志), 日志)
        self.assertFalse(any("立即寻找按钮点击未被接受" in m for m in 日志), 日志)

    def test_点立即寻找后护栏未知但短时复核见战斗中仍判定成功(self):
        任务, 上下文, 日志 = self._造任务与上下文(
            护栏页面="未知",
            复核序列=("夜世界主页", "未知", "战斗中"),
        )
        self.assertTrue(任务.执行())
        self.assertTrue(any("短时复核已进入战斗中" in m for m in 日志), 日志)

    def test_宝石保护已触发时绝不把立即寻找失败当成进入战斗(self):
        任务, 上下文, 日志 = self._造任务与上下文(
            护栏页面="战斗过渡",
            复核序列=("夜世界主页", "战斗过渡"),
            宝石保护=True,
        )
        self.assertFalse(任务.执行())
        self.assertTrue(any("立即寻找按钮点击未被接受" in m for m in 日志), 日志)


class 测试2_主世界搜敌点下一场切战不误进待命(unittest.TestCase):
    def _造搜索任务与上下文(self, 页面序列):
        日志 = []
        黑图 = np.zeros((600, 800, 3), dtype=np.uint8)
        队列 = list(页面序列)

        class 假识别器:
            def 识别(self, _图, 战斗中=False):
                if 队列:
                    return 队列.pop(0)
                return SimpleNamespace(页面="未知", 可信度=0.0, 依据="")

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=黑图)),
            页面识别器=假识别器(),
            脚本延时=Mock(),
            置脚本状态=Mock(side_effect=lambda 消息, *a, **k: 日志.append(消息)),
            _入口已进入结算=False,
        )
        任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
        任务.模板识别 = None
        return 任务, 上下文, 日志

    def test_无下一场按钮且连续高置信战斗中顺滑交接进攻(self):
        战斗帧 = SimpleNamespace(页面="战斗中", 可信度=0.96, 依据="红色放弃按钮0.93、战斗倒计时0.96")
        任务, 上下文, 日志 = self._造搜索任务与上下文([战斗帧] * 8)
        with patch("任务流程.主世界打鱼.搜索敌人.搜索页面识别器.查找下一个按钮", return_value=(False, None, "", 0.0)):
            结果 = 任务.执行单次搜索(上下文, 搜索次数=2, 最小资源=300000)
        self.assertTrue(结果)
        self.assertTrue(任务._已在战斗界面无下一场)
        self.assertFalse(上下文._入口已进入结算)
        self.assertTrue(any("直接进入进攻下兵" in m for m in 日志), 日志)

    def test_等待期间两帧确认战斗结算转交回营不误入进攻(self):
        结算帧 = SimpleNamespace(页面="战斗结算", 可信度=0.92, 依据="结果横幅+回营视觉0.92")
        任务, 上下文, 日志 = self._造搜索任务与上下文([结算帧, 结算帧])
        with patch("任务流程.主世界打鱼.搜索敌人.搜索页面识别器.查找下一个按钮", return_value=(False, None, "", 0.0)):
            结果 = 任务.执行单次搜索(上下文, 搜索次数=2, 最小资源=300000)
        self.assertTrue(结果)
        self.assertTrue(上下文._入口已进入结算)
        self.assertFalse(任务._已在战斗界面无下一场)
        self.assertTrue(any("战斗结算页" in m for m in 日志), 日志)

    def test_云层匹配重置战斗计数且未知卡死仍超时抛异常(self):
        未知帧 = SimpleNamespace(页面="未知", 可信度=0.0, 依据="无可靠页面特征")
        任务, 上下文, _ = self._造搜索任务与上下文([未知帧] * 4)
        with patch("任务流程.主世界打鱼.搜索敌人.time.time", side_effect=[0.0, 0.0, 31.0]), \
                patch("任务流程.主世界打鱼.搜索敌人.搜索页面识别器.查找下一个按钮", return_value=(False, None, "", 0.0)):
            with self.assertRaises(RuntimeError):
                任务.执行单次搜索(上下文, 搜索次数=2, 最小资源=300000)


class 测试3_主世界红边鲁棒性与空军同侧适度展开(unittest.TestCase):
    def test_雪地白底细淡红边可稳定识别且绿草白雪棕木橙顶零误报(self):
        任务 = 进攻任务.__new__(进攻任务)
        多边形 = np.array([[点.x, 点.y] for 点 in 任务.地图边界顶点], dtype=np.int32)

        # 冬季白雪底 + 2px 淡粉红禁下兵边线
        雪地红边 = np.full((600, 800, 3), (242, 240, 238), dtype=np.uint8)
        cv2.polylines(雪地红边, [多边形], True, (165, 165, 235), 2)
        状态, _ = 任务.识别敌方阵营边界(雪地红边)
        self.assertTrue(状态["颜色边界可见"], 状态)
        self.assertEqual(状态["识别方式"], "颜色边界+几何边界")
        self.assertGreaterEqual(状态["红色边界覆盖率"], 2.5)

        # 纯绿草、纯白雪、棕木、橙色屋顶不得产生红边误报
        for 名称, bgr in (
            ("绿草", (60, 140, 70)),
            ("白雪", (245, 242, 238)),
            ("棕木", (55, 95, 130)),
            ("橙顶", (30, 145, 225)),
        ):
            纯色图 = np.full((600, 800, 3), bgr, dtype=np.uint8)
            纯色状态, _ = 任务.识别敌方阵营边界(纯色图)
            self.assertFalse(纯色状态["颜色边界可见"], f"{名称}误报: {纯色状态}")
            self.assertEqual(纯色状态["红色边界覆盖率"], 0.0, f"{名称}误报: {纯色状态}")

    def test_空军单侧集中推进下雷龙同侧展开且遵守间距与红区校验(self):
        任务 = 进攻任务.__new__(进攻任务)
        任务._当前战利品优先级 = "均衡"
        兵栏项 = {"槽位": 1, "类别": "兵种", "名称": "兵种_雷龙", "数量": 11}
        上下文 = SimpleNamespace(
            本场进攻策略="空军单侧集中推进",
            本场可下兵区域={"颜色边界可见": False},
            _本场被拒绝下兵点=set(),
            _本场全局被拒绝下兵点=set(),
            _部署红色掩码=np.zeros((600, 800), dtype=np.uint8),
            设置=SimpleNamespace(启用分阵容精细下兵策略=False),
        )
        # 即使颜色边界回退，同侧 3 个目标的候选点应按最小间距展开，不再全堆单点 (622, 177)
        候选缓存 = [
            [(622, 177), (602, 161), (642, 193)],
            [(627, 181), (666, 213), (686, 229)],
            [(660, 208), (710, 248)],
        ]
        点位 = 任务.生成高速分散下兵点(
            上下文,
            兵栏项,
            当前目标索引=0,
            额外数量=10,
            有效目标数量=3,
            目标候选点缓存=候选缓存,
            当前下兵点=(622, 177),
        )
        self.assertEqual(len(点位), 10)
        唯一点 = set(点位)
        self.assertGreaterEqual(len(唯一点), 3, 点位)
        # 所有点仍在同一进攻方向（右上）
        主力方向 = 取进攻方向(坐标(622, 177))
        for x, y in 唯一点:
            self.assertEqual(取进攻方向(坐标(x, y)), 主力方向)
        # 太近的 (627, 181)（距 622,177 仅 6.4px）应被间距过滤掉
        self.assertNotIn((627, 181), 唯一点)


class 测试4_夜世界单边满仓选墙顺延与空圣水车高置信关闭(unittest.TestCase):
    def test_4a_单边圣水满仓临时跳过金币墙并在同轮选中圣水墙(self):
        日志 = []
        任务 = 升级夜世界城墙任务.__new__(升级夜世界城墙任务)
        任务.最大升级块数 = 3
        任务.已升级块数 = 0
        任务.安全中止 = False
        任务.停止阈值比例 = 90
        任务.满仓阈值比例 = 98
        任务.历史峰值 = {"金币": 6500000, "圣水": 6500000}
        任务.大厅等级 = 10
        任务.优先货币 = None
        任务.上下文 = SimpleNamespace(
            数据库=None,
            刷墙安全中止=False,
            置脚本状态=Mock(side_effect=lambda 消息, *a, **k: 日志.append(消息)),
        )
        任务._是否已停止 = lambda: False
        任务._保活 = lambda *_a, **_k: None
        任务._读取拒绝分组记忆 = lambda: {}
        任务._记住拒绝分组 = Mock()

        候选列表 = [
            {"文本": "城墙X74", "费用": 240000, "中心": (641, 292)},
            {"文本": "城墙X13", "费用": 400000, "中心": (640, 394)},
        ]
        选中序列 = []

        def 模拟选墙():
            可用 = 任务._过滤已拒绝分组(候选列表)
            if not 可用:
                return False
            任务._本次选中分组 = 任务._分组记忆键(可用[0])
            选中序列.append(任务._本次选中分组)
            return True

        def 模拟升级(优先货币=None):
            if 任务._本次选中分组 == "城墙X74|240000":
                任务._拒绝原因为临时 = True
                # 复用真实逻辑：加入本轮临时跳过，不写 24h 永久记忆
                任务._本轮临时跳过分组.add(任务._本次选中分组)
                任务._刚临时跳过分组 = True
                return False
            if 任务._本次选中分组 == "城墙X13|400000":
                return True
            return False

        任务.通过建造菜单选中夜世界城墙 = Mock(side_effect=模拟选墙)
        任务._升级已选中夜世界城墙 = Mock(side_effect=模拟升级)
        任务._读取最新夜世界资源 = Mock(return_value={"金币": 2765000, "圣水": 5700000, "识别成功": True})
        任务._仍高于停止阈值 = Mock(return_value=(False, {"金币满仓": False, "圣水满仓": False}))

        with patch("任务流程.夜世界.升级夜世界城墙.更新夜世界资源状态任务") as 刷新类:
            刷新类.return_value.执行.return_value = True
            任务._刷墙循环(当前优先货币="圣水")

        self.assertEqual(选中序列, ["城墙X74|240000", "城墙X13|400000"])
        self.assertEqual(任务.已升级块数, 1)
        任务._记住拒绝分组.assert_not_called()
        self.assertTrue(any("本轮临时跳过货币不匹配城墙分组" in m for m in 日志), 日志)

    def test_4b_高置信空圣水车结构安全关闭且不计旁建筑(self):
        日志 = []
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务._本轮圣水车为空 = False
        任务._输入已拒绝 = False
        任务._收集已点击 = False
        任务.收集圣水连续出错次数 = 2
        假图 = np.zeros((600, 800, 3), dtype=np.uint8)
        空车页面 = SimpleNamespace(
            页面="圣水车弹窗",
            世界="夜世界",
            可信度=0.97,
            依据="底部木质横幅+左下紫色圣水车、灰色禁用收集按钮（空车）、紫色圣水进度条、右上角红色关闭X",
        )
        假识别器 = SimpleNamespace(
            定位圣水车弹窗按钮=Mock(return_value={"空车": True, "收集": None, "关闭": (655, 45, 685, 75)}),
            识别=Mock(return_value=空车页面),
        )
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=假图)),
            _获取点击页面识别器=lambda: 假识别器,
            置脚本状态=Mock(side_effect=lambda 消息, *a, **k: 日志.append(消息)),
            点击=Mock(),
        )
        # 标题 OCR 命中“圣水车”，但空车正文 OCR 漏识“暂无新的防”
        任务.执行OCR识别 = Mock(side_effect=[
            [[[[0, 0], [10, 0], [10, 10], [0, 10]], "圣水车", 0.98]],
            [[[[0, 0], [10, 0], [10, 10], [0, 10]], "防御奖励", 0.90]],
        ])
        任务._关闭圣水车面板并确认主页 = Mock(return_value=True)

        self.assertTrue(任务.尝试收集圣水())
        self.assertTrue(任务._本轮圣水车为空)
        self.assertTrue(任务._本次候选命中圣水车弹窗)
        self.assertEqual(任务.收集圣水连续出错次数, 0)
        任务._关闭圣水车面板并确认主页.assert_called_once_with(空车=True)
        任务.上下文.点击.assert_not_called()

    def test_4b_空圣水车命中商店宝石危险词时严格拦截不关闭不放行(self):
        日志 = []
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务._本轮圣水车为空 = False
        假图 = np.zeros((600, 800, 3), dtype=np.uint8)
        假识别器 = SimpleNamespace(
            定位圣水车弹窗按钮=Mock(return_value={"空车": True, "收集": None, "关闭": (655, 45, 685, 75)}),
            识别=Mock(return_value=SimpleNamespace(
                页面="圣水车弹窗", 世界="夜世界", 可信度=0.97,
                依据="灰色禁用收集按钮（空车）、右上角红色关闭X",
            )),
        )
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=假图)),
            _获取点击页面识别器=lambda: 假识别器,
            置脚本状态=Mock(side_effect=lambda 消息, *a, **k: 日志.append(消息)),
        )
        任务.执行OCR识别 = Mock(side_effect=[
            [[[[0, 0], [10, 0], [10, 10], [0, 10]], "圣水车", 0.98]],
            [[[[0, 0], [10, 0], [10, 10], [0, 10]], "使用宝石立即完成", 0.95]],
        ])
        任务._关闭圣水车面板并确认主页 = Mock(return_value=True)

        self.assertFalse(任务.尝试收集圣水())
        任务._关闭圣水车面板并确认主页.assert_not_called()
        self.assertTrue(any("安全拦截" in m for m in 日志), 日志)


class 测试5_BlueStacks双指拉远手势序列完整性(unittest.TestCase):
    def test_分帧落指与分帧抬指且对角交替不复用负一(self):
        脚本0 = ADB设备操作类._生成通用双指缩放脚本("/dev/input/event2", 32767, 32767, 步数=6, 追踪基数=1600, 对角方向=0)
        脚本1 = ADB设备操作类._生成通用双指缩放脚本("/dev/input/event2", 32767, 32767, 步数=6, 追踪基数=1602, 对角方向=1)

        self.assertNotIn(" 3 57 -1", 脚本0)
        self.assertNotEqual(脚本0, 脚本1)

        # 验证 slot 0 按下 + BTN_TOUCH=1 + SYN_REPORT 发生在 slot 1 按下之前
        idx_s0_down = 脚本0.index("sendevent /dev/input/event2 3 57 1600")
        idx_btn_down = 脚本0.index("sendevent /dev/input/event2 1 330 1")
        idx_s1_down = 脚本0.index("sendevent /dev/input/event2 3 57 1601")
        self.assertLess(idx_s0_down, idx_btn_down)
        self.assertLess(idx_btn_down, idx_s1_down)
        # 两个落指之间必须有 SYN_REPORT
        self.assertIn("sendevent /dev/input/event2 0 0 0", 脚本0[idx_btn_down:idx_s1_down])

        # 验证抬指阶段先释放 slot 1，SYN_REPORT 后再释放 slot 0 和 BTN_TOUCH=0
        末尾 = 脚本0[脚本0.rindex("sleep 0.02"):]
        idx_rel_s1 = 末尾.index("sendevent /dev/input/event2 3 47 1; sendevent /dev/input/event2 3 57 4294967295")
        idx_rel_s0 = 末尾.index("sendevent /dev/input/event2 3 47 0; sendevent /dev/input/event2 3 57 4294967295")
        idx_btn_up = 末尾.index("sendevent /dev/input/event2 1 330 0")
        self.assertLess(idx_rel_s1, idx_rel_s0)
        self.assertLess(idx_rel_s0, idx_btn_up)
        self.assertIn("sendevent /dev/input/event2 0 0 0", 末尾[idx_rel_s1:idx_rel_s0])


if __name__ == "__main__":
    unittest.main()

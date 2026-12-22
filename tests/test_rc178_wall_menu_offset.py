"""rc178 回归测试：夜世界与主世界建造菜单城墙定位防偏移、等惯性静止与严禁沿用旧坐标。"""

from __future__ import annotations

import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import cv2
import numpy as np

from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务


FIXTURES_DIR = Path(__file__).with_name("fixtures")


def _ocr项(x1, y1, x2, y2, 文本, 置信度=0.95):
    return [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 文本, 置信度]


def _造纯色帧(值: int) -> np.ndarray:
    return np.full((600, 800, 3), int(值), dtype=np.uint8)


def _造夜世界上下文(帧序列=None):
    帧索引 = {"i": 0}
    帧列表 = list(帧序列) if 帧序列 else [_造纯色帧(0)]

    def 获取画面(l=0, t=0, r=800, b=600, *, 强制刷新=False):
        idx = min(帧索引["i"], len(帧列表) - 1)
        帧索引["i"] += 1
        return 帧列表[idx].copy()

    ctx = SimpleNamespace(
        停止事件=threading.Event(),
        数据库=MagicMock(),
        op=SimpleNamespace(获取屏幕图像cv=获取画面),
        ocr引擎=MagicMock(),
        模板识别=MagicMock(),
        鼠标=None,
        点击记录=[],
        安全点击记录=[],
        滑动记录=[],
        状态日志=[],
        心跳记录=[],
        延时记录=[],
        页面恢复失败=False,
    )
    ctx.置脚本状态 = lambda msg, *a, **kw: ctx.状态日志.append(str(msg))
    ctx.脚本延时 = lambda ms: ctx.延时记录.append(int(ms))
    ctx.保活心跳 = lambda reason="": ctx.心跳记录.append(str(reason))
    ctx.点击 = lambda x, y, 延时=0, 是否精确点击=False: (
        ctx.点击记录.append((int(x), int(y))) or True
    )
    ctx.点击已确认安全按钮 = lambda x, y, 延时=0: (
        ctx.安全点击记录.append((int(x), int(y))) or True
    )
    ctx.滑动屏幕 = lambda p1, p2: ctx.滑动记录.append((p1, p2))
    ctx.识别点击画面 = lambda 强制=True: SimpleNamespace(
        页面="夜世界主页", 世界="夜世界", 可信度=0.95
    )
    return ctx


class TestRc178NightWallMenuOffset(unittest.TestCase):
    def test_现场fixture存在且误点弹射陷阱弹窗不会被当成城墙(self):
        before_path = FIXTURES_DIR / "phase4_wall_before.png"
        after_path = FIXTURES_DIR / "phase4_wall_after.png"
        self.assertTrue(before_path.exists())
        self.assertTrue(after_path.exists())

        before_img = cv2.imdecode(np.fromfile(str(before_path), np.uint8), cv2.IMREAD_COLOR)
        after_img = cv2.imdecode(np.fromfile(str(after_path), np.uint8), cv2.IMREAD_COLOR)
        self.assertIsNotNone(before_img)
        self.assertIsNotNone(after_img)
        self.assertEqual(before_img.shape[:2], (1080, 1920))
        self.assertEqual(after_img.shape[:2], (1080, 1920))

        # 还原 phase4_wall_after.png 的弹窗文本：确定升至10级吗？/ 弹射陷阱 / 500 000
        误点弹窗OCR = [
            _ocr项(310, 20, 490, 55, "确定升至10级吗？"),
            _ocr项(200, 90, 290, 125, "弹射陷阱"),
            _ocr项(165, 240, 230, 290, "2天"),
            _ocr项(340, 490, 460, 540, "500000"),
        ]
        # 绝不能被解析为城墙条目
        self.assertEqual(升级夜世界城墙任务._解析夜世界城墙条目(误点弹窗OCR), [])

        # 且在 _升级已选中夜世界城墙 中必须拒绝点击升级
        ctx = _造夜世界上下文()
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1, 优先货币="金币")
        任务.执行OCR识别 = MagicMock(return_value=误点弹窗OCR)
        self.assertFalse(任务._升级已选中夜世界城墙(优先货币="金币"))
        self.assertEqual(ctx.点击记录, [])
        self.assertEqual(ctx.安全点击记录, [])

    def test_夜世界仅命中明确城墙条目并按自身文本框精确中心点击不误点弹射陷阱(self):
        ctx = _造夜世界上下文()
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1)
        # 列表同时出现“城墙×5 (50000)”和紧邻下方的“弹射陷阱 (500000)”及伪造高数量非城墙项
        菜单OCR = [
            _ocr项(610, 12, 735, 36, "建筑和英雄"),
            _ocr项(612, 340, 704, 366, "城墙×5"),
            _ocr项(710, 362, 782, 380, "50000"),
            _ocr项(612, 392, 718, 418, "弹射陷阱×20"),
            _ocr项(710, 414, 782, 432, "500000"),
        ]
        任务._识别建造菜单 = MagicMock(side_effect=[菜单OCR, []])

        self.assertTrue(任务.通过建造菜单选中夜世界城墙())
        # 必须精确命中“城墙×5”自身文本框中心 ((612+704)/2=658, (340+366)/2=353)
        self.assertEqual(ctx.安全点击记录, [(658, 353)])
        # 确认绝未点到下方弹射陷阱 y=405
        self.assertLess(ctx.安全点击记录[0][1], 380)

    def test_微调滚动后新帧无城墙绝不沿用滚动前旧坐标(self):
        ctx = _造夜世界上下文()
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1)
        # 第1帧：城墙出现在底部 y=488（触发 >470 微调上滑）
        底部旧帧OCR = [
            _ocr项(610, 12, 735, 36, "建筑和英雄"),
            _ocr项(614, 476, 706, 500, "城墙×5"),
            _ocr项(710, 498, 780, 514, "50000"),
        ]
        # 微调滚动后第2帧：旧位置 y=488 已变成“弹射陷阱”，城墙滑出或暂未识别到
        微调后无城墙OCR = [
            _ocr项(610, 12, 735, 36, "建筑和英雄"),
            _ocr项(614, 476, 714, 500, "弹射陷阱"),
            _ocr项(710, 498, 780, 514, "500000"),
        ]
        # 继续下一轮（同内容停手）+ 关闭菜单检查
        任务._识别建造菜单 = MagicMock(
            side_effect=[底部旧帧OCR, 微调后无城墙OCR, 微调后无城墙OCR, []]
        )

        self.assertFalse(任务.通过建造菜单选中夜世界城墙())
        # 绝不能沿用滚动前旧坐标 (660, 488) 去点弹射陷阱！
        self.assertEqual(ctx.安全点击记录, [])

    def test_滚动后等待惯性停止再OCR且点击前位移自动用新帧重定位(self):
        # 帧序列说明：
        # 1) 打开菜单时 _识别建造菜单 取帧0 (值10) -> 未见城墙 -> 触发滑动
        # 2) 滑动后 _等待建造菜单静止：
        #    初帧1 (值20) -> 复检帧2 (值50，仍在滑) -> 复检帧3 (值80，仍在滑) -> 复检帧4 (值80，已静止!)
        # 3) 滑动后 _识别建造菜单 取帧5 (值80) -> 识别到城墙在旧坐标 y=380
        # 4) 点击前 _确认建造菜单条目稳定 取帧6 (值120，OCR期间列表又回弹位移!)
        #    -> 触发重新 _等待建造菜单静止：帧7 (值120) -> 帧8 (值120，静止)
        #    -> 重新 _识别建造菜单 取帧9 (值120) -> 识别到城墙在新坐标 y=320
        # 5) 点击前再次核验帧10 (值120，与帧9一致 -> 静止通过!)
        # 6) 关闭菜单 _识别建造菜单 取帧11 (值120) -> OCR 返回 []
        帧序列 = [
            _造纯色帧(10),
            _造纯色帧(20),
            _造纯色帧(50),
            _造纯色帧(80),
            _造纯色帧(80),
            _造纯色帧(80),
            _造纯色帧(120),
            _造纯色帧(120),
            _造纯色帧(120),
            _造纯色帧(120),
            _造纯色帧(120),
            _造纯色帧(120),
        ]
        ctx = _造夜世界上下文(帧序列=帧序列)
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1)

        # 注意：ocr引擎接收的是裁剪后的 ROI（相对坐标，需加上 建造菜单区域 左=585, 上=0）
        def _roi项(x1, y1, x2, y2, 文本):
            return _ocr项(x1 - 585, y1, x2 - 585, y2, 文本)

        ocr返回值 = [
            ([_roi项(610, 12, 735, 36, "建筑和英雄"), _roi项(612, 160, 710, 186, "双管加农炮")], None),
            ([_roi项(610, 12, 735, 36, "建筑和英雄"), _roi项(616, 368, 704, 392, "城墙×5"), _roi项(710, 390, 780, 406, "50000")], None),
            ([_roi项(610, 12, 735, 36, "建筑和英雄"), _roi项(616, 308, 704, 332, "城墙×5"), _roi项(710, 330, 780, 346, "50000")], None),
            ([], None),
            ([], None),
        ]
        mock_ocr = MagicMock(side_effect=ocr返回值)
        任务.__dict__["ocr引擎"] = mock_ocr

        self.assertTrue(任务.通过建造菜单选中夜世界城墙())
        # 必须点击最新鲜稳定帧的精确中心 (660, 320)，而不是漂移前的 (660, 380)！
        self.assertEqual(ctx.安全点击记录, [(660, 320)])
        self.assertEqual(mock_ocr.call_count, 5)


class TestRc178MainWallMenuOffset(unittest.TestCase):
    def test_主世界建造菜单微调后新帧无城墙不沿用旧坐标且位移后用新帧重定位(self):
        # 场景1：微调后新帧无城墙，绝不沿用滚动前旧坐标
        ctx1 = _造夜世界上下文()
        任务1 = 城墙升级任务(ctx1)
        旧帧 = [
            _ocr项(610, 12, 735, 36, "建筑和英雄"),
            _ocr项(614, 476, 706, 500, "城墙×20"),
            _ocr项(710, 498, 780, 514, "1000000"),
        ]
        微调后无城墙 = [
            _ocr项(610, 12, 735, 36, "建筑和英雄"),
            _ocr项(614, 476, 714, 500, "迫击炮"),
        ]
        任务1._识别建造菜单 = MagicMock(side_effect=[旧帧, 微调后无城墙, 微调后无城墙, []])
        self.assertFalse(任务1.通过建造菜单选中城墙(ctx1))
        self.assertEqual(ctx1.安全点击记录, [])

        # 场景2：OCR 期间列表位移，点击前用最新鲜一帧重新 OCR 并按新帧坐标点击
        帧序列 = [
            _造纯色帧(30),  # 初次 OCR 帧
            _造纯色帧(90),  # 点击前复核发现位移！
            _造纯色帧(90),  # 等待静止初帧
            _造纯色帧(90),  # 等待静止复检帧（已静止）
            _造纯色帧(90),  # 重 OCR 帧
            _造纯色帧(90),  # 再次复核（静止通过）
            _造纯色帧(90),  # 关闭菜单检查
        ]
        ctx2 = _造夜世界上下文(帧序列=帧序列)
        任务2 = 城墙升级任务(ctx2)

        def _roi项(x1, y1, x2, y2, 文本):
            return _ocr项(x1 - 585, y1, x2 - 585, y2, 文本)

        任务2.__dict__["ocr引擎"] = MagicMock(side_effect=[
            ([_roi项(610, 12, 735, 36, "建筑和英雄"), _roi项(616, 368, 704, 392, "城墙×20"), _roi项(710, 390, 780, 406, "1000000")], None),
            ([_roi项(610, 12, 735, 36, "建筑和英雄"), _roi项(616, 288, 704, 312, "城墙×20"), _roi项(710, 310, 780, 326, "1000000")], None),
            ([], None),
        ])
        self.assertTrue(任务2.通过建造菜单选中城墙(ctx2))
        self.assertEqual(ctx2.安全点击记录, [(660, 300)])

    def test_点建造时被误认成结算页_菜单其实开了就接着用(self):
        """rc350：12/22 20:50 菜单滑出来那一瞬间被认成「战斗结算」，点击算没成，改去地图找墙，白绕 70 秒。"""
        菜单 = [
            _ocr项(610, 12, 735, 36, "建筑和英雄"),
            _ocr项(614, 300, 706, 324, "城墙×20"),
            _ocr项(710, 322, 780, 338, "1000000"),
        ]
        for 屏, 该 in ((菜单, True), ([_ocr项(100, 100, 200, 120, "村庄")], False)):
            ctx = _造夜世界上下文()
            ctx.点击 = lambda *a, **k: False
            任务 = 城墙升级任务(ctx)
            任务._识别建造菜单 = MagicMock(return_value=屏)
            self.assertIs(任务.通过建造菜单选中城墙(ctx), 该)
            self.assertIn(2600, ctx.延时记录)
            self.assertEqual(len(ctx.安全点击记录), int(该))

    def test_高清原图ROI坐标线性换算回800x600与HSV货币图标安全鉴定(self):
        # 1. 验证 1920x1080 _原始截图缓存 裁剪 ROI 后能精确线性换算回 800x600
        ctx = _造夜世界上下文()
        ctx.op._原始截图缓存 = np.zeros((1080, 1920, 3), dtype=np.uint8)
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1)
        # HD ROI 起点 hd_左 = round(585*1920/800)=1404, hd_上=0
        # 若 HD ROI 内框在 x=[100, 160], y=[600, 640]，换算回 800x600：
        # cx = ((130 + 1404) * 800 / 1920) = 639.17 -> 639
        # cy = (620 * 600 / 1080) = 344.44 -> 344
        任务.__dict__["ocr引擎"] = MagicMock(
            return_value=([_ocr项(100, 600, 160, 640, "城墙×18")], None)
        )
        结果 = 任务._识别建造菜单()
        条目 = 任务._解析夜世界城墙条目(结果)
        self.assertEqual(len(条目), 1)
        self.assertEqual(条目[0]["坐标"], (639, 344))

        # 2. 验证 HSV 图标安全鉴定：金色->金币，紫色->圣水，绿色宝石->拒绝(None)
        金图 = np.zeros((600, 800, 3), dtype=np.uint8)
        金图[480:510, 520:555] = (0, 215, 255)  # BGR 亮金色
        self.assertEqual(
            升级夜世界城墙任务._鉴定费用图标货币(金图, (480, 488, 525, 502)),
            "金币",
        )

        水图 = np.zeros((600, 800, 3), dtype=np.uint8)
        水图[480:510, 520:555] = (220, 40, 200)  # BGR 亮紫红圣水色
        self.assertEqual(
            升级夜世界城墙任务._鉴定费用图标货币(水图, (480, 488, 525, 502)),
            "圣水",
        )

        宝石图 = np.zeros((600, 800, 3), dtype=np.uint8)
        宝石图[480:510, 520:555] = (40, 230, 50)  # BGR 亮绿色宝石
        self.assertIsNone(
            升级夜世界城墙任务._鉴定费用图标货币(宝石图, (480, 488, 525, 502))
        )


class TestRc178PlanBBuildMenuPanelGuard(unittest.TestCase):
    @staticmethod
    def _读菜单展开图():
        路径 = FIXTURES_DIR / "night_wall_build_menu_open_rc178.png"
        图 = cv2.imdecode(np.fromfile(str(路径), np.uint8), cv2.IMREAD_COLOR)
        assert 图 is not None
        return cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)

    def test_建造菜单展开需双重特征且两帧一致才确认单帧与缺特征均拒判(self):
        from 模块.检测.模板匹配器 import 模板匹配引擎
        from 模块.检测.页面识别器 import 页面识别器

        识别器 = 页面识别器(模板匹配引擎())
        帧1 = self._读菜单展开图()
        帧2 = 帧1.copy()

        # 1. 第 1 帧单帧绝不放行
        r1 = 识别器.识别(帧1)
        self.assertEqual(r1.页面, "未知")
        # 同一帧对象重复调用也不算两帧
        r1_dup = 识别器.识别(帧1)
        self.assertEqual(r1_dup.页面, "未知")

        # 2. 第二张新帧一致 -> 确认为已确认可关闭的“建造菜单展开”面板
        r2 = 识别器.识别(帧2)
        self.assertEqual(r2.页面, "建造菜单展开")
        self.assertGreaterEqual(r2.可信度, 0.95)

        # 3. 抹掉右上角红色关闭 X -> 缺失关闭 X 特征，两帧均严格判为未知
        无X1 = 帧1.copy()
        无X1[0:40, 765:800] = (60, 60, 60)
        无X2 = 无X1.copy()
        self.assertIsNone(页面识别器.定位建造菜单关闭按钮(无X1))
        self.assertEqual(识别器.识别(无X1).页面, "未知")
        self.assertEqual(识别器.识别(无X2).页面, "未知")

        # 4. 抹掉右侧抽屉列表 -> 缺失标题/列表特征，两帧均严格判为未知
        无列表1 = 帧1.copy()
        无列表1[44:530, 586:796] = (40, 120, 40)
        无列表2 = 无列表1.copy()
        self.assertIsNone(页面识别器.定位建造菜单关闭按钮(无列表1))
        self.assertEqual(识别器.识别(无列表1).页面, "未知")
        self.assertEqual(识别器.识别(无列表2).页面, "未知")

        # 5. 普通未知黑图仍严格判为未知
        黑1 = np.zeros((600, 800, 3), dtype=np.uint8)
        黑2 = np.zeros((600, 800, 3), dtype=np.uint8)
        self.assertEqual(识别器.识别(黑1).页面, "未知")
        self.assertEqual(识别器.识别(黑2).页面, "未知")

    def test_建造菜单展开输入前安全检查仅放行右上角关闭X其余坐标严格阻断(self):
        from 任务流程.基础任务框架 import 任务上下文
        from 模块.检测.模板匹配器 import 模板匹配引擎
        from 模块.检测.页面识别器 import 页面识别器, 页面识别结果

        菜单图 = self._读菜单展开图()
        识别器 = 页面识别器(模板匹配引擎())
        关闭框 = 页面识别器.定位建造菜单关闭按钮(菜单图)
        self.assertIsNotNone(关闭框)
        cx = round((关闭框[0] + 关闭框[2]) / 2)
        cy = round((关闭框[1] + 关闭框[3]) / 2)

        ctx = 任务上下文.__new__(任务上下文)
        ctx.停止事件 = threading.Event()
        ctx._内存保护已触发 = False
        ctx._正在开启奖励宝箱 = False
        ctx._战斗中 = False
        ctx._点击识别截图 = 菜单图
        ctx._最近点击页面结果 = 页面识别结果(页面="建造菜单展开", 世界=None, 可信度=0.96, 依据=("测试",))
        ctx.检查宝石商店危险页面 = lambda *a, **kw: False
        ctx._获取点击页面识别器 = lambda: 识别器
        ctx.置脚本状态 = lambda *a, **kw: None

        # 点击右上角关闭 X -> 返回 False（不阻断，放行！）
        ctx.鼠标 = SimpleNamespace(_x=cx, _y=cy)
        self.assertFalse(ctx.输入前安全检查())

        # 点击菜单内条目或左侧 2x2 面板 -> 返回 True（严格阻断！）
        ctx.鼠标 = SimpleNamespace(_x=650, _y=380)
        self.assertTrue(ctx.输入前安全检查())
        ctx.鼠标 = SimpleNamespace(_x=336, _y=556)
        self.assertTrue(ctx.输入前安全检查())

    def test_确认页排除右边缘常驻商店HUD但中央商店与任意宝石仍严拦且图标确认按钮校验通过(self):
        # 1. 最右侧常驻 HUD “商店”(758, 326) 不应误拦确认页
        ocr_hud = [
            _ocr项(310, 20, 490, 55, "确定升至4级吗？"),
            _ocr项(200, 90, 290, 125, "城墙"),
            _ocr项(743, 315, 774, 338, "商店"),
        ]
        self.assertIsNone(升级夜世界城墙任务._包含危险词(ocr_hud))
        self.assertTrue(升级夜世界城墙任务._是确认弹窗文本(ocr_hud))

        # 2. 弹窗中央出现“商店”或任意位置出现“宝石”仍必须严格拦截
        self.assertEqual(
            升级夜世界城墙任务._包含危险词([_ocr项(350, 220, 450, 260, "商店")]),
            "商店",
        )
        self.assertEqual(
            升级夜世界城墙任务._包含危险词([_ocr项(743, 315, 774, 338, "使用宝石")]),
            "宝石",
        )

        # 3. 二次确认中央绿色图标按钮（50000 + 金币图标）安全通过；绿色宝石图标拒绝
        ctx = _造夜世界上下文()
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1)
        金图 = np.zeros((600, 800, 3), dtype=np.uint8)
        金图[508:534, 418:442] = (0, 215, 255)  # BGR 亮金色
        确认OCR = [_ocr项(360, 512, 420, 532, "50000")]
        self.assertEqual(
            任务._定位二次确认图标按钮(确认OCR, 金图, 当前资源={"金币": 3_103_821, "圣水": 2_420_192}),
            (390, 522),
        )
        # 余额不足拒绝
        self.assertIsNone(
            任务._定位二次确认图标按钮(确认OCR, 金图, 当前资源={"金币": 10_000, "圣水": 2_420_192})
        )
        # 绿色宝石图标拒绝
        宝石图 = np.zeros((600, 800, 3), dtype=np.uint8)
        宝石图[508:534, 418:442] = (40, 230, 50)
        self.assertIsNone(
            任务._定位二次确认图标按钮(确认OCR, 宝石图, 当前资源={"金币": 3_103_821, "圣水": 2_420_192})
        )


if __name__ == "__main__":
    unittest.main()

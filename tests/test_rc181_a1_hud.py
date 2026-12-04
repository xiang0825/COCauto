import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np

from 模块 import 画面几何
from 任务流程.世界跳转 import 新版界面坐标 as 坐标
from 任务流程.更新主世界账号资源状态 import 更新家乡资源状态任务
from 任务流程.建造菜单公共 import 建造菜单公共Mixin
from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务
from 任务流程.兵种或法术升级.打开研究面板 import 打开研究面板任务
from 任务流程.战宠升级.寻找战宠小屋 import 寻找战宠小屋任务
from 任务流程.活动.部落竞赛 import 部落竞赛任务


class _假OCR引擎:
    def __init__(self, 返回项):
        self._返回项 = 返回项

    def __call__(self, 图像, use_cls=False):
        return list(self._返回项), 0.01


class A1新版界面回归测试(unittest.TestCase):
    def tearDown(self):
        画面几何.清除设备尺寸()

    def test_resource_ocr_excludes_shield_timer(self):
        """左侧或下方混入护盾倒计时数字（如 11h 23m / 41分钟30秒 / 15分）时，不截断或拼错三行资源。"""
        画布 = np.zeros((140, 180, 3), dtype=np.uint8)
        假结果 = [
            ([[8, 12], [58, 12], [58, 36], [8, 36]], "11h 23m", 0.99),
            ([[70, 18], [150, 18], [150, 42], [70, 42]], "8 630 170", 0.98),
            ([[72, 60], [150, 60], [150, 84], [72, 84]], "7 044 762", 0.99),
            ([[85, 102], [150, 102], [150, 124], [85, 124]], "137 356", 0.99),
            ([[70, 130], [150, 130], [150, 139], [70, 139]], "41分钟30秒", 0.97),
            ([[70, 130], [150, 130], [150, 139], [70, 139]], "15分", 0.95),
        ]
        任务 = 更新家乡资源状态任务.__new__(更新家乡资源状态任务)
        任务.ocr引擎 = _假OCR引擎(假结果)

        读数 = 任务._完整资源栏复核单次(画布)
        self.assertEqual(读数, (8630170, 7044762, 137356))
        # 验证实机校准后的资源栏 OCR 区域左缘收紧且不覆盖宝石/护盾行
        self.assertEqual(坐标.主世界资源栏OCR区域, (620, 0, 800, 140))

    def test_hud_exclusion_covers_shield_magic_goldpass_war(self):
        """主页 HUD 禁区覆盖新护盾、宝石、魔法物品、Gold Pass、可折叠活动托盘与部落战按钮，不误伤采集器与飞艇帆。"""
        画面几何.记录设备尺寸(1920, 1080)
        # 新护盾条 (S01 实测 x660..792, y178..214)
        self.assertTrue(画面几何.点在主页HUD内(720, 195))
        # 宝石行 (S01 实测 y138..174)
        self.assertTrue(画面几何.点在主页HUD内(740, 156))
        # 部落战/CWL 入口 (S01 实测 x12..75, y355..425)
        self.assertTrue(画面几何.点在主页HUD内(42, 390))
        # Gold Pass 与可折叠活动托盘展开态 (S02/S03 实测 x110..328, y524..590)
        self.assertTrue(画面几何.点在主页HUD内(135, 555))
        self.assertTrue(画面几何.点在主页HUD内(295, 555))
        # 临时仓库与魔法物品背包 (S01 实测 x578..692, y524..590)
        self.assertTrue(画面几何.点在主页HUD内(605, 555))
        self.assertTrue(画面几何.点在主页HUD内(665, 555))
        # 商店与 FREE 红点 (S09 实测 x727..788, y260..344)
        self.assertTrue(画面几何.点在主页HUD内(758, 300))
        # 正常地图采集器与顶部飞艇帆边缘不被误拦截
        self.assertFalse(画面几何.点在主页HUD内(400, 300))
        self.assertFalse(画面几何.点在主页HUD内(553, 135))
        self.assertFalse(画面几何.点在主页HUD内(674, 2, 边距=0))

    def test_build_menu_wrong_tab_never_writes_full_wall_memory(self):
        """建造菜单停在军队升级/英雄装备/英雄战宠标签时，刷墙不点击条目且不写入 24h 满墙记忆。"""
        for 标题 in ("军队升级", "英雄装备", "英雄战宠"):
            假OCR = [
                ([[674, 12], [712, 12], [712, 29], [674, 29]], 标题, 0.95),
                ([[620, 110], [670, 110], [670, 130], [620, 130]], "城墙x5", 0.95),
            ]
            self.assertFalse(建造菜单公共Mixin.建造菜单已确认打开(假OCR, 预期标签="建筑和英雄"))
            self.assertFalse(建造菜单公共Mixin._确认建造菜单目标标签(假OCR, "建筑和英雄"))

        # 夜世界刷墙停在非建筑标签且切回失败时，直接安全关闭并拒绝写入满墙记忆
        任务 = 升级夜世界城墙任务.__new__(升级夜世界城墙任务)
        任务.建造按钮 = 坐标.主世界建造菜单
        任务.上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            点击=Mock(return_value=True),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))),
            停止事件=None,
        )
        任务._识别建造菜单 = Mock(return_value=[
            ([[675, 13], [710, 13], [710, 28], [675, 28]], "军队升级", 0.94),
        ])
        任务._关闭建造菜单 = Mock()
        任务.本轮可写入满墙记忆 = True

        self.assertFalse(任务.通过建造菜单选中夜世界城墙())
        任务._关闭建造菜单.assert_called_once()

    def test_build_menu_filter_active_guard(self):
        """建造菜单过滤器激活态（S05 橙金图标或筛选弹窗词）能被准确拦截，不误写满墙记忆。"""
        # 灰态未激活（S04）
        未激活图 = np.full((600, 800, 3), (110, 115, 120), dtype=np.uint8)
        self.assertFalse(建造菜单公共Mixin._建造菜单过滤器已激活(未激活图, []))

        # 橙金态激活（S05 实测 BGR≈(77, 163, 199)）
        激活图 = np.zeros((600, 800, 3), dtype=np.uint8)
        激活图[4:38, 586:634] = (77, 163, 199)
        self.assertTrue(建造菜单公共Mixin._建造菜单过滤器已激活(激活图, []))

        # 筛选浮窗 OCR 词命中
        self.assertTrue(
            建造菜单公共Mixin._建造菜单过滤器已激活(
                未激活图,
                [([[420, 376], [483, 376], [483, 403], [420, 403]], "最低花费", 0.99)],
            )
        )

    def test_research_and_pet_via_build_menu_tabs(self):
        """打开研究面板优先走「军队升级」标签、寻找战宠小屋优先走「英雄战宠」标签，未确认时安全回退。"""
        # 1) 研究面板通过建造菜单成功打开：点击建造菜单条目前 _研究面板已确认 必须保持 False，
        # 仅在 _等待研究面板确认 返回 True 后才置为 True
        研究任务 = 打开研究面板任务.__new__(打开研究面板任务)
        点击时标志状态 = []
        研究任务.上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            脚本延时=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))),
            _研究面板已确认=False,
        )

        def _记录点击(*args, **kwargs):
            点击时标志状态.append(bool(getattr(研究任务.上下文, "_研究面板已确认", False)))
            return True

        研究任务.上下文.点击 = Mock(side_effect=_记录点击)
        研究任务._公共_打开建造菜单并切换标签 = Mock(return_value=(
            True,
            [
                ([[675, 13], [710, 13], [710, 28], [675, 28]], "军队升级", 0.94),
                ([[621, 105], [654, 105], [654, 120], [621, 120]], "冰冻法术", 0.90),
            ],
        ))
        研究任务.执行OCR识别 = Mock(return_value=[([[654, 568], [679, 568], [679, 584], [654, 584]], "1/1", 0.99)])
        研究任务._等待研究面板确认 = Mock(return_value=True)
        研究任务._清理残留研究面板 = Mock(return_value=True)
        研究任务._清理普通建筑详情 = Mock(return_value=True)
        研究任务._检查实验室是否空闲 = Mock(return_value=False)

        self.assertTrue(研究任务.执行())
        self.assertEqual(点击时标志状态, [False])
        self.assertTrue(研究任务.上下文._研究面板已确认)
        研究任务._检查实验室是否空闲.assert_not_called()

        # 1b) 建造菜单点击后验证失败或异常时，_研究面板已确认 始终保持 False
        点击时标志状态.clear()
        研究任务.上下文._研究面板已确认 = False
        研究任务._公共_关闭建造菜单 = Mock()
        研究任务._等待研究面板确认 = Mock(return_value=False)
        研究任务._查找选中实验室研究按钮 = Mock(return_value=None)
        self.assertEqual(研究任务._通过建造菜单打开研究入口(), "回退")
        self.assertEqual(点击时标志状态, [False])
        self.assertFalse(研究任务.上下文._研究面板已确认)

        研究任务._等待研究面板确认 = Mock(side_effect=RuntimeError("ocr boom"))
        self.assertEqual(研究任务._通过建造菜单打开研究入口(), "回退")
        self.assertFalse(研究任务.上下文._研究面板已确认)

        # 2) 研究面板确认实验室忙碌(0/1)时直接关闭并返回 False，不触发地图扫描
        研究任务._等待研究面板确认 = Mock(return_value=True)
        研究任务.执行OCR识别 = Mock(return_value=[([[654, 568], [679, 568], [679, 584], [654, 584]], "0/1", 0.99)])
        self.assertFalse(研究任务.执行())
        研究任务._公共_关闭建造菜单.assert_called()
        研究任务._检查实验室是否空闲.assert_not_called()

        # 3) 战宠任务通过建造菜单「英雄战宠」成功进入
        战宠任务 = 寻找战宠小屋任务.__new__(寻找战宠小屋任务)
        战宠任务.上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            点击=Mock(return_value=True),
            脚本延时=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))),
        )
        战宠任务._点击打开按钮 = Mock(side_effect=[False, True])
        战宠任务._公共_打开建造菜单并切换标签 = Mock(return_value=(
            True,
            [
                ([[674, 12], [709, 12], [709, 29], [674, 29]], "英雄战宠", 0.90),
                ([[643, 106], [670, 106], [670, 120], [643, 120]], "大牦", 0.88),
            ],
        ))
        战宠任务.执行OCR识别 = Mock(return_value=[([[761, 568], [787, 568], [787, 584], [761, 584]], "1/1", 0.98)])
        战宠任务._检测放大地图区域 = Mock(return_value=[])

        self.assertTrue(战宠任务.执行())
        战宠任务._检测放大地图区域.assert_not_called()

        # 4) 战宠建造菜单未确认时安全回退到 YOLO 地图路径
        战宠任务._点击打开按钮 = Mock(return_value=False)
        战宠任务._公共_打开建造菜单并切换标签 = Mock(return_value=(False, []))
        self.assertFalse(战宠任务.执行())
        战宠任务._检测放大地图区域.assert_called_once()

    def test_clan_games_collapsed_event_tray_expand(self):
        """活动托盘折叠态时先展开托盘再重匹配活动按钮；展开失败时安全跳过不误点。"""
        任务 = 部落竞赛任务.__new__(部落竞赛任务)
        任务._超时设置 = Mock(return_value=1)
        任务._截图 = Mock(side_effect=["折叠帧", "展开帧"])
        任务._是主世界主页 = Mock(return_value=True)
        任务._日志 = Mock()
        任务._延时 = Mock()
        任务._记录活动按钮诊断 = Mock()
        任务._保存入口现场 = Mock()
        任务._设置面板标记 = Mock()
        任务._等待 = Mock(return_value=True)
        任务._找部落竞赛开启 = Mock(return_value=None)
        任务._活动列表已打开 = Mock(return_value=True)
        任务._点击 = Mock(return_value=True)

        def _假匹配(图像, 模板名):
            if 图像 == "折叠帧" and 模板名 == "活动按钮":
                return None
            if 图像 == "折叠帧" and 模板名 == "活动托盘折叠按钮":
                return (243, 556)
            if 图像 == "展开帧" and 模板名 == "活动按钮":
                return (200, 556)
            return None

        任务._匹配模板 = Mock(side_effect=_假匹配)
        结果 = 任务._打开竞赛面板()
        self.assertEqual(结果, "入口不存在")
        任务._点击.assert_any_call((243, 556), "活动托盘展开按钮")
        任务._点击.assert_any_call((200, 556), "活动按钮")


if __name__ == "__main__":
    unittest.main()

"""rc181 A2 单元测试：商店防误点与统一危险名单补全。"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from 模块 import 画面几何
from 工具包.商店安全词 import (
    匹配领奖页危险词,
    领奖页商店危险词_规范,
)
from 任务流程.主世界打鱼 import 奖励宝箱
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建筑升级.升级安全识别 import (
    匹配商店付费危险词,
    定位安全升级按钮,
)
from 任务流程.建造菜单公共 import 建造菜单公共Mixin
from 任务流程.日常 import 日常公共

仓库根 = Path(__file__).resolve().parents[1]


def _造框(x1: int, y1: int, x2: int, y2: int):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


class _假鼠标:
    def __init__(self):
        self.移动记录 = []
        self.点击次数 = 0

    def 移动到(self, x, y):
        self.移动记录.append((x, y))

    def 左键点击(self):
        self.点击次数 += 1
        return True


def _造轻量上下文(页面名: str = "主世界主页", 可信度: float = 0.95):
    ctx = object.__new__(任务上下文)
    ctx.停止事件 = threading.Event()
    ctx.鼠标 = _假鼠标()
    ctx.键盘 = SimpleNamespace(按字符按压=lambda *_a, **_k: True)
    ctx.日志 = []
    ctx.置脚本状态 = lambda 文本: ctx.日志.append(str(文本))
    ctx.脚本延时 = lambda *_a, **_k: None
    ctx._战斗中 = False
    ctx._最近点击页面结果 = SimpleNamespace(页面=页面名, 可信度=可信度, 世界="主世界")
    ctx._点击识别截图 = np.zeros((600, 800, 3), dtype=np.uint8)
    ctx.op = SimpleNamespace(
        获取屏幕图像cv=lambda *_a, **_k: np.zeros((600, 800, 3), dtype=np.uint8)
    )
    return ctx


def test_unified_danger_keywords_block_free_craftpass_medal_trader():
    危险样本 = (
        "FREE",
        "免费领取",
        "免費禮包",
        "Craft Pass",
        "制作通行证",
        "製作通行證",
        "排位声望商店",
        "超级奖牌",
        "超級獎牌",
        "商人兑换",
        "矿石礼包",
        "礦石禮包",
        "Ore Pack",
        "Ore Bundle",
        "Gold Pass",
    )

    for 样本 in 危险样本:
        assert 匹配商店付费危险词(样本) is not None, f"统一商店危险词应命中：{样本}"
        assert 匹配领奖页危险词(样本) is not None, f"领奖页危险词应命中：{样本}"
        assert 日常公共.含危险词(样本), f"日常公共.含危险词应拦截：{样本}"

        # 1) 定位安全升级按钮：费用区或按钮区混入危险词必须返回 None
        ocr升级 = [
            (_造框(360, 460, 440, 500), "升级"),
            (_造框(350, 420, 450, 450), "金币 500000"),
            (_造框(350, 390, 450, 415), 样本),
        ]
        assert (
            定位安全升级按钮(
                ocr升级,
                按钮区域=(300, 440, 500, 520),
                费用区域=(300, 380, 500, 460),
                按钮标签={"升级"},
            )
            is None
        ), f"定位安全升级按钮应拦截：{样本}"

        # 2) 宝箱领奖页 OCR 校验
        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        ocr宝箱 = [
            (_造框(360, 495, 440, 535), "继续"),
            (_造框(300, 200, 500, 240), 样本),
        ]
        通过, _原因 = 任务上下文._校验宝箱领奖页OCR(图, ocr宝箱, (400, 515))
        assert not 通过, f"宝箱领奖页OCR校验应拦截：{样本}"

        # 3) 奖励宝箱.定位继续按钮
        assert 奖励宝箱.定位继续按钮(ocr宝箱) is None, f"奖励宝箱应拦截：{样本}"

        # 4) 建造菜单危险词检查
        assert (
            建造菜单公共Mixin._公共_包含危险词([(_造框(610, 200, 700, 230), 样本)])
            is not None
        ), f"建造菜单应拦截：{样本}"

    # 确认普通英文词（more/before/compass/Freeze Spell/coffee/buffered）和正常升级卡片不被误杀
    for 安全样本 in (
        "more info",
        "before battle",
        "compass",
        "Freeze Spell",
        "coffee",
        "buffered",
        "金币 500000",
    ):
        assert 匹配商店付费危险词(安全样本) is None
        assert 匹配领奖页危险词(安全样本) is None
        assert not 日常公共.含危险词(安全样本)

    # 商店/升级页仍严格拦截裸矿石付费页，但领奖页专用词表剔除裸矿石、仅保留矿石礼包
    assert 匹配商店付费危险词("Shiny Ore") is not None
    assert "矿石" not in 任务上下文.宝箱领奖危险词
    assert "矿石" not in 任务上下文.星级奖励危险词
    assert "矿石" not in 奖励宝箱.危险文字
    assert "矿石礼包" in 任务上下文.宝箱领奖危险词
    assert "矿石礼包" in 任务上下文.星级奖励危险词
    assert "矿石礼包" in 奖励宝箱.危险文字

    正常升级 = 定位安全升级按钮(
        [
            (_造框(360, 460, 440, 500), "升级"),
            (_造框(350, 420, 450, 450), "金币 500000"),
        ],
        按钮区域=(300, 440, 500, 520),
        费用区域=(300, 380, 500, 460),
        按钮标签={"升级"},
    )
    assert 正常升级 == (400, 480)

    # 5) 确认星级奖励/宝箱领奖危险词与领奖页专用词表合并，部落竞赛.json 禁点关键词已补齐
    assert set(领奖页商店危险词_规范).issubset(set(任务上下文.星级奖励危险词))
    assert set(领奖页商店危险词_规范).issubset(set(任务上下文.宝箱领奖危险词))
    竞赛配置 = json.loads(
        (仓库根 / "资源" / "活动" / "部落竞赛.json").read_text(encoding="utf-8")
    )
    禁点词 = set(竞赛配置["OCR"]["禁点关键词"])
    for 必含 in ("免费", "free", "通行证", "礼包", "特惠", "兑换", "充值"):
        assert 必含 in 禁点词


def test_reward_screens_allow_ore_rewards_and_block_ore_packs():
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    普通矿石奖励 = ("閃耀礦石 x500", "闪耀矿石 x500", "Shiny Ore", "Glowy Ore", "Starry Ore")

    for 奖励文案 in 普通矿石奖励:
        ocr宝箱 = [
            (_造框(360, 495, 440, 535), "繼續"),
            (_造框(280, 220, 520, 260), 奖励文案),
        ]
        通过, _原因 = 任务上下文._校验宝箱领奖页OCR(图, ocr宝箱, (400, 515))
        assert 通过, f"宝箱领奖页应放行普通矿石奖励：{奖励文案}"
        assert 奖励宝箱.定位继续按钮(ocr宝箱) == (400, 515), f"奖励宝箱应放行：{奖励文案}"

    # 战斗星级奖励弹窗含「閃耀礦石 x500」时应正常放行「確定」
    ctx = _造轻量上下文(页面名="战斗星级奖励", 可信度=0.96)
    ctx._刷新部落竞赛复核截图 = lambda: 图
    点击记录 = []
    ctx.点击已确认安全按钮 = lambda x, y, **k: (点击记录.append((x, y)), True)[1]
    ctx._存在中央宝石危险模板 = lambda _图: (False, "")
    ctx.清除战斗结算保护状态 = lambda: None
    识别次数 = {"n": 0}

    class _假识别器:
        def 识别(self, _图, 战斗中=False):
            识别次数["n"] += 1
            if 识别次数["n"] == 1:
                return SimpleNamespace(页面="战斗星级奖励", 可信度=0.96, 世界="主世界")
            return SimpleNamespace(页面="主世界主页", 可信度=0.95, 世界="主世界")

        def 定位战斗星级奖励确定按钮(self, _图):
            return (400, 480)

    ctx._获取点击页面识别器 = lambda: _假识别器()
    ctx.获取OCR引擎 = lambda: (
        lambda _图, **_k: (
            [
                (_造框(280, 120, 520, 160), "勝利之星獎勵"),
                (_造框(280, 240, 520, 280), "閃耀礦石 x500"),
                (_造框(360, 460, 440, 500), "確定"),
            ],
            None,
        )
    )
    assert ctx.安全待命确认战斗星级奖励() is True
    assert 点击记录 == [(400, 480)]

    # 矿石礼包 / Ore Pack 在宝箱领奖页和星级奖励页仍必须被拦截
    for 礼包文案 in ("矿石礼包", "礦石禮包", "Ore Pack", "Shiny Ore Bundle"):
        ocr礼包 = [
            (_造框(360, 495, 440, 535), "继续"),
            (_造框(280, 220, 520, 260), 礼包文案),
        ]
        通过, _原因 = 任务上下文._校验宝箱领奖页OCR(图, ocr礼包, (400, 515))
        assert not 通过, f"宝箱领奖页应拦截矿石礼包：{礼包文案}"
        assert 奖励宝箱.定位继续按钮(ocr礼包) is None, f"奖励宝箱应拦截矿石礼包：{礼包文案}"


def test_home_click_blocks_store_free_badge_zone():
    ctx = _造轻量上下文(页面名="主世界主页", 可信度=0.95)
    ctx.检查宝石商店危险页面 = lambda *a, **k: False

    结果 = ctx.点击(760, 300, 延时=0, 是否精确点击=True)
    assert 结果 is False
    assert ctx.鼠标.点击次数 == 0
    assert any("[安全拦截]" in 条 for 条 in ctx.日志)


def test_store_zone_aspect_ratios_cover_16_9_and_preserve_700_on_4_3_and_5_4():
    from 任务流程.世界跳转.新版界面坐标 import 计算主世界商店入口禁区

    try:
        # 16:9（如 1920×1080 / 1280×720）：禁区左缘 <= 725，稳妥覆盖实机商店按钮 x727–787, y261–341
        for 分辨率 in ((1920, 1080), (1280, 720)):
            画面几何.记录设备尺寸(*分辨率)
            x1, y1, x2, y2 = 计算主世界商店入口禁区()
            assert x1 <= 725, f"{分辨率} 禁区左缘应 <= 725，实际 {x1}"
            assert y1 <= 261 and y2 >= 341 and x2 == 800

            ctx = _造轻量上下文(页面名="主世界主页", 可信度=0.95)
            ctx.检查宝石商店危险页面 = lambda *a, **k: False

            assert ctx.点击(727, 300, 延时=0, 是否精确点击=True) is False, f"{分辨率} 应拦截 (727, 300)"
            assert ctx.点击(760, 300, 延时=0, 是否精确点击=True) is False, f"{分辨率} 应拦截 (760, 300)"
            assert ctx.点击(750, 260, 延时=0, 是否精确点击=True) is False, f"{分辨率} 应拦截 FREE 红点"
            assert ctx.点击(700, 300, 延时=0, 是否精确点击=True) is True, f"{分辨率} 不应误拦 (700, 300)"

        # 4:3（800×600 / 1024×768）与 5:4（1280×1024）：左缘 > 700，放行 (700, 300) 且拦截右侧商店入口
        for 分辨率 in ((800, 600), (1024, 768), (1280, 1024)):
            画面几何.记录设备尺寸(*分辨率)
            x1, y1, x2, y2 = 计算主世界商店入口禁区()
            assert x1 > 700, f"{分辨率} 禁区左缘应 > 700，实际 {x1}"
            assert y1 <= 261 and y2 >= 341 and x2 == 800

            ctx = _造轻量上下文(页面名="主世界主页", 可信度=0.95)
            ctx.检查宝石商店危险页面 = lambda *a, **k: False

            assert ctx.点击(700, 300, 延时=0, 是否精确点击=True) is True, f"{分辨率} 不应误拦 (700, 300)"
            assert ctx.点击(760, 300, 延时=0, 是否精确点击=True) is False, f"{分辨率} 应拦截商店入口"
            assert ctx.点击(750, 260, 延时=0, 是否精确点击=True) is False, f"{分辨率} 应拦截 FREE 红点"

        # 同一 4:3 宽高比下 800×600 与 1024×768 语义一致
        assert 计算主世界商店入口禁区((800, 600)) == 计算主世界商店入口禁区((1024, 768))
    finally:
        画面几何.清除设备尺寸()


def test_store_page_without_gem_icon_still_intercepted():
    for 页面名 in ("多按钮弹窗", "活动弹窗"):
        ctx = _造轻量上下文(页面名=页面名, 可信度=0.90)
        ctx._获取点击识别截图 = lambda 强制=False: np.zeros((600, 800, 3), dtype=np.uint8)
        ctx.识别点击画面 = lambda 强制=False, _页=页面名: SimpleNamespace(
            页面=_页, 可信度=0.90, 世界=""
        )
        # 宝石模板全部未命中
        ctx.获取模板识别器 = lambda: SimpleNamespace(_安全加载模板=lambda _名: None)
        # 页面 OCR 命中无宝石图标的商店/礼包/Craft Pass/声望商店特征
        ctx.获取OCR引擎 = lambda: (
            lambda _图, **_k: (
                [
                    (_造框(260, 120, 480, 160), "Craft Pass $9.99"),
                    (_造框(280, 220, 440, 260), "FREE 排位声望商店"),
                ],
                None,
            )
        )
        esc次数 = []

        def _假ESC():
            esc次数.append(1)
            return True

        ctx._宝石保护发送ESC并确认主页面 = _假ESC

        结果 = ctx.点击(400, 300, 延时=0, 是否精确点击=True)
        assert 结果 is False, f"{页面名} 应拦截无宝石商店页"
        assert ctx.鼠标.点击次数 == 0
        assert len(esc次数) == 1
        assert any("[安全拦截]" in 条 and "无宝石图标商店/礼包危险页面" in 条 for 条 in ctx.日志)


def test_gemless_fallback_skips_unknown_and_confirmed_task_panels_and_throttles():
    # 1) 未知页面（如研究面板/战宠小屋/活动列表）绝不触发无宝石兜底与 ESC
    for 场景, 页面名, 标志, ocr文本 in (
        ("研究面板FreezeSpell", "未知", {"_研究面板已确认": True}, "Freeze Spell"),
        ("战宠面板未知页", "未知", {"_战宠流程中": True}, "宠物小屋"),
        ("部落竞赛已确认面板含活动商店", "活动弹窗", {"_部落竞赛面板已确认": True}, "活动商店 部落竞赛"),
        ("部落竞赛流程中含活动商店", "多按钮弹窗", {"_部落竞赛流程中": True}, "活动商店"),
        ("普通未知页不跑兜底OCR", "未知", {}, "Craft Pass $9.99"),
    ):
        ctx = _造轻量上下文(页面名=页面名, 可信度=0.80)
        for 键, 值 in 标志.items():
            setattr(ctx, 键, 值)
        ctx._获取点击识别截图 = lambda 强制=False: np.zeros((600, 800, 3), dtype=np.uint8)
        ctx.识别点击画面 = lambda 强制=False, _页=页面名: SimpleNamespace(
            页面=_页, 可信度=0.80, 世界=""
        )
        ctx.获取模板识别器 = lambda: SimpleNamespace(_安全加载模板=lambda _名: None)
        ocr调用 = []
        ctx.获取OCR引擎 = lambda: (
            lambda _图, **_k: (
                ocr调用.append(1),
                ([(_造框(260, 120, 480, 160), ocr文本)], None),
            )[1]
        )
        esc次数 = []
        ctx._宝石保护发送ESC并确认主页面 = lambda: (esc次数.append(1), True)[1]

        assert ctx.检查宝石商店危险页面(强制=True) is False, f"{场景} 不应触发拦截"
        assert esc次数 == [], f"{场景} 不应发送 ESC"
        assert ocr调用 == [], f"{场景} 不应触发整帧兜底 OCR"

    # 2) 多按钮弹窗里仅出现 Freeze Spell / coffee / buffered 或右侧常驻 FREE/商店 HUD 时不误杀
    ctx词边界 = _造轻量上下文(页面名="多按钮弹窗", 可信度=0.90)
    ctx词边界._获取点击识别截图 = lambda 强制=False: np.zeros((600, 800, 3), dtype=np.uint8)
    ctx词边界.识别点击画面 = lambda 强制=False: SimpleNamespace(
        页面="多按钮弹窗", 可信度=0.90, 世界=""
    )
    ctx词边界.获取模板识别器 = lambda: SimpleNamespace(_安全加载模板=lambda _名: None)
    ocr计数 = []
    ctx词边界.获取OCR引擎 = lambda: (
        lambda _图, **_k: (
            ocr计数.append(1),
            (
                [
                    (_造框(260, 120, 480, 160), "Freeze Spell coffee buffered"),
                    (_造框(735, 250, 790, 280), "FREE"),
                    (_造框(735, 305, 785, 335), "商店"),
                ],
                None,
            ),
        )[1]
    )
    assert ctx词边界.检查宝石商店危险页面(强制=True) is False
    assert len(ocr计数) == 1

    # 3) 节流生效：短时间内连续调用 _检测无宝石商店危险页 不重复跑整帧 OCR
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    assert ctx词边界._检测无宝石商店危险页(图) == (False, "")
    assert ctx词边界._检测无宝石商店危险页(图) == (False, "")
    assert len(ocr计数) == 1
    # 超过节流窗口后恢复执行 OCR
    ctx词边界._无宝石商店OCR上次时间 -= 5.0
    assert ctx词边界._检测无宝石商店危险页(图) == (False, "")
    assert len(ocr计数) == 2


def test_normal_build_menu_and_home_clicks_not_regressed():
    ctx = _造轻量上下文(页面名="主世界主页", 可信度=0.95)
    ctx.检查宝石商店危险页面 = lambda *a, **k: False

    # 正常主世界点击：采集器、战斗入口、建造菜单入口均放行
    assert ctx.点击(400, 300, 延时=0, 是否精确点击=True) is True
    assert ctx.点击(62, 546, 延时=0, 是否精确点击=True) is True
    assert ctx.点击(746, 538, 延时=0, 是否精确点击=True) is True
    # 明确授权的菜单内点击放行
    assert ctx.点击(750, 300, 延时=0, 是否精确点击=True, 允许菜单内点击=True) is True
    assert ctx.鼠标.点击次数 == 4

    # 建造菜单右侧常驻“商店”HUD 仍被正确排除，不误杀正常建造菜单
    ocr建造 = [
        (_造框(610, 120, 700, 150), "建筑和英雄"),
        (_造框(610, 180, 700, 210), "城墙 x12"),
        (_造框(735, 305, 785, 335), "商店"),
    ]
    assert 建造菜单公共Mixin._公共_包含危险词(ocr建造, 排除右侧商店HUD=True) is None


def test_research_upgrade_clears_panel_and_flow_flags_on_generic_exception(monkeypatch):
    import 任务流程.兵种或法术升级 as 研究模块
    from 任务流程.兵种或法术升级.打开要升级的兵种或法术 import 打开要升级的兵种或法术任务

    ctx = _造轻量上下文(页面名="主世界主页", 可信度=0.95)
    ctx.机器人标志 = "bot_test"
    设置 = SimpleNamespace(欲升级的兵种或法术="雷龙", 研究升级检查间隔=1.0)
    ctx.数据库 = SimpleNamespace(
        获取机器人设置=lambda _id: 设置,
        获取最新完整状态=lambda _id: SimpleNamespace(状态数据={}),
        更新状态=lambda *_a, **_k: None,
    )

    class _假打开研究面板:
        def __init__(self, 上下文):
            self.上下文 = 上下文

        def 执行(self):
            assert getattr(self.上下文, "_研究流程中", False) is True
            setattr(self.上下文, "_研究面板已确认", True)
            return True

    monkeypatch.setattr(研究模块, "打开研究面板任务", _假打开研究面板)
    monkeypatch.setattr(
        打开要升级的兵种或法术任务,
        "执行OCR识别",
        lambda self, *_a, **_k: (_ for _ in ()).throw(RuntimeError("模拟通用异常")),
    )
    monkeypatch.setattr(打开要升级的兵种或法术任务, "异常处理", lambda self, _e: None)

    研究模块.兵种或法术升级任务(ctx).执行()

    assert getattr(ctx, "_研究面板已确认", None) is False
    assert getattr(ctx, "_研究流程中", None) is False
    assert ctx._当前处于已确认任务面板豁免() is False


def test_pet_upgrade_exempts_during_flow_clears_on_exit_and_ignores_dead_flag(monkeypatch):
    import 任务流程.战宠升级 as 战宠模块

    ctx = _造轻量上下文(页面名="主世界主页", 可信度=0.95)
    ctx.机器人标志 = "bot_test"
    设置 = SimpleNamespace(欲升级的战宠="独角", 战宠升级检查间隔=1.0)
    ctx.数据库 = SimpleNamespace(
        获取机器人设置=lambda _id: 设置,
        获取最新完整状态=lambda _id: SimpleNamespace(状态数据={}),
        更新状态=lambda *_a, **_k: None,
    )

    流程内状态 = {}

    class _假寻找战宠小屋:
        def __init__(self, 上下文):
            self.上下文 = 上下文

        def 执行(self):
            流程内状态["流程中"] = getattr(self.上下文, "_战宠流程中", False)
            流程内状态["豁免"] = self.上下文._当前处于已确认任务面板豁免()
            raise RuntimeError("模拟战宠流程异常")

    monkeypatch.setattr(战宠模块, "寻找战宠小屋任务", _假寻找战宠小屋)

    try:
        战宠模块.战宠升级任务(ctx).执行()
    except RuntimeError:
        pass

    assert 流程内状态 == {"流程中": True, "豁免": True}
    assert getattr(ctx, "_战宠流程中", None) is False
    assert ctx._当前处于已确认任务面板豁免() is False

    # 已删除未使用的 _战宠面板已确认 死状态，单独置位不会误豁免
    setattr(ctx, "_战宠面板已确认", True)
    assert ctx._当前处于已确认任务面板豁免() is False

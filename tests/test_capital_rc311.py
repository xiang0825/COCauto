"""rc311：24h 托管都城全闭环（突袭+自动捐金币）、实机踩坑回归与部落战 W1/W2 补齐测试。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 应用 import 任务计划
from 数据库.任务数据库 import 任务数据库
from 线程.自动化机器人 import 自动化机器人
from 任务流程.日常 import 都城捐金币 as 捐, 都城突袭 as 突袭, 部落战 as 战, 日常公共
from test_daily_capital_raid import 构造, 点

根 = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "场景",
    ["正常", "外层已启用", "关闭", "未校准", "今日已捐", "冷却", "停机"],
)
def test_托管自动捐都城金币全场景(场景, monkeypatch, tmp_path):
    t, c, _g = 构造()
    c.设置.是否开启账号托管 = True
    c.设置.满仓自动顺手刷墙 = False
    c.设置.托管参加已开启突袭 = False
    c.设置.托管自动捐都城金币 = 场景 != "关闭"
    c._托管巡检根目录 = tmp_path
    c._启用任务键集合 = {
        "account_hosting",
        "event",
        "main_star_bonus",
        "ranked_battle",
        "main_resource",
        "night_star_bonus",
        "night_resource",
    }
    if 场景 == "外层已启用":
        c._启用任务键集合.add("capital_donate")
    if 场景 == "停机":
        c.停止事件.is_set = lambda: True

    参数 = dict(捐.读取参数())
    if 场景 == "未校准":
        参数["calibrated"] = False
    if 场景 in ("今日已捐", "冷却"):
        记录 = 日常公共.今日记录(c.数据库, "capital_donate")
        记录["今日捐献次数"] = 1 if 场景 == "今日已捐" else 0
        记录["下次检查时间"] = 10**10 if 场景 == "冷却" else 0
        日常公共.写入任务记录(c.数据库, "capital_donate", 记录)
    捐实例 = 捐.都城捐金币任务(c, 参数)
    执行桩 = Mock(return_value=True)
    捐实例._流程 = 执行桩
    monkeypatch.setattr(捐, "都城捐金币任务", lambda ctx: 捐实例)
    from 模块 import 停摆检查, 托管巡检日志

    monkeypatch.setattr(停摆检查, "查一遍", Mock())
    monkeypatch.setattr(托管巡检日志, "记录巡检事件", Mock())
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库, 机.停止事件 = c.数据库, c.停止事件
    机._执行托管前置内政 = Mock(return_value=True)
    机._日常任务前确认主世界 = Mock(return_value=True)
    assert 机._执行账号托管任务(c, None, 1)
    c.请求任务计划等待.assert_not_called()
    assert 执行桩.call_count == (1 if 场景 == "正常" else 0)


def test_都城突袭3倍放大复读解决单字误读d为0():
    t, c, g = 构造()
    t.参数["新版突袭地图"] = True
    # 放入奖励脉冲金剑 + 红橙角标底色
    g.图[448:477, 723:769] = (45, 76, 198)
    g.图[448:477, 747:769] = 日常公共.读取图片("日常/都城模板/免费次数_奖励剑.png")
    t.OCR = lambda 图, 区: {
        (300, 0, 510, 82): [("突袭进攻中", (400, 42))],
        (695, 480, 800, 600): [("突袭信息", (746, 555))],
        (695, 426, 800, 600): [("d", (740, 463)), ("突袭信息", (746, 555))],
    }.get(tuple(区), [])
    c.获取OCR引擎 = lambda: (lambda _img: ([([], "0", 0.72)], None))
    assert t._读剩余次数(g.图) == 0
    assert not 点(c)


def test_立即进攻后容忍地图过渡帧再进入战斗(monkeypatch):
    t, c, g = 构造()
    t.参数["新版突袭地图"] = True
    monkeypatch.setattr(t, "_立即进攻点", lambda 图: (661, 346))
    monkeypatch.setattr(t, "_资格受限", lambda 图: False)
    状态序列 = ["地图", "地图", "地图", "云层", "战斗"]
    索引 = [0]

    def 下一个():
        当前 = 状态序列[min(索引[0], len(状态序列) - 1)]
        索引[0] += 1
        return 当前

    当前帧态 = ["地图"]
    t.截图 = lambda: (当前帧态.__setitem__(0, 下一个()) or g.图)
    monkeypatch.setattr(t, "_战斗页在", lambda 图: 当前帧态[0] == "战斗")
    monkeypatch.setattr(t, "_突袭页在", lambda 图: 当前帧态[0] == "地图")
    assert t._确认出击() == "完成"
    assert 点(c) == [(661, 346)]


def test_战区OCR别名归一化与智能兵栏色带识别():
    for 错字, 标准 in (
        ("飞龙悬座", "飞龙悬崖"),
        ("龙悬座", "飞龙悬崖"),
        ("野童人兵营", "野蛮人兵营"),
        ("气球环雅", "气球环礁"),
        ("建筑工", "建筑工人工坊"),
        ("都城之顶", "都城之巅"),
    ):
        assert 突袭.规范战区名(错字) == 标准

    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    # 格1 蓝兵、格2 紫法术、格3 灰用完
    图[496:512, 93 - 22 : 93 + 22] = (210, 150, 70)
    图[496:512, 156 - 22 : 156 + 22] = (205, 80, 145)
    图[496:512, 219 - 22 : 219 + 22] = (120, 120, 120)
    兵格, 法术格 = 突袭.扫描都城兵栏(图)
    assert 兵格 == [(93, 540)]
    assert 法术格 == [(156, 540)]
    assert 突袭.槽位仍有余量(图, (93, 540), 是法术=False) is True
    assert 突袭.槽位仍有余量(图, (156, 540), 是法术=True) is True
    assert 突袭.槽位仍有余量(图, (219, 540), 是法术=False) is False


def test_都城捐金币通过升级列表优先选升级中并认清零():
    t_raid, c, g = 构造()
    参数 = dict(捐.读取参数())
    图 = g.图
    # 放入余额图标与捐献按钮都城金币图标（按模板原尺寸贴入）
    余额图 = 日常公共.读取图片("日常/都城模板/余额图标.png")
    图[18 : 18 + 余额图.shape[0], 750 : 750 + 余额图.shape[1]] = 余额图
    金币图 = 日常公共.读取图片("日常/都城模板/都城金币.png")
    图[520 : 520 + 金币图.shape[0], 623 : 623 + 金币图.shape[1]] = 金币图
    任务 = 捐.都城捐金币任务(c, 参数)
    已点贡献 = [False]

    def 假点击(x, y, 说明="", **_k):
        if 说明 == "确认捐献":
            已点贡献[0] = True
        c.点击(x, y)
        return True

    任务.点击 = 假点击
    任务.点击前护栏 = lambda *a, **kw: True
    任务.截图 = lambda: 图
    任务.OCR = lambda _图, 区: {
        (100, 100, 710, 520): [("法师山谷", (384, 386))],
        (200, 0, 600, 80): [("法师山谷", (422, 36))],
        (280, 90, 520, 470): [("升级中：", (319, 105)), ("弹跳法术工厂", (332, 138)), ("其他升级：", (325, 201))],
        tuple(参数["捐献按钮区域"]): [("升级", (445, 547))],
        tuple(参数["捐献弹窗确认区域"]): [("确定升至5级吗？", (396, 38))],
        tuple(参数["确认捐献按钮区域"]): [("贡献", (586, 524))],
        tuple(参数["都城金币余额区域"]): [] if 已点贡献[0] else [("19065", (730, 34))],
    }.get(tuple(区), [])
    assert 任务._捐献(19065) is True
    assert 任务.已捐献 is True
    assert (422, 36) in 点(c) and (332, 138) in 点(c) and (586, 524) in 点(c)


def test_部落战独立开关_详情窗解析与同场提醒去重(tmp_path, monkeypatch):
    # 1. 真实夹具 对战详细信息窗.jpg OCR 解析
    from 任务流程.日常.战斗糕点 import _读文字
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    详图 = cv2.imdecode(
        np.fromfile(根 / "tests" / "fixtures" / "rc300" / "对战详细信息窗.jpg", np.uint8), 1
    )
    引擎 = RapidOCR()
    假ctx = NS(获取OCR引擎=lambda: 引擎, op=NS(_原始截图缓存=None))
    解析 = 战.解析对战详细信息窗(_读文字(假ctx, 详图, (0, 0, 800, 600)))
    assert 解析 is not None and 680 <= 解析["关闭点"][0] <= 720

    # 2. 独立开关优先于「是否每天读活动列表」，且同场同次数不重复强提醒
    库 = 任务数据库(文件路径=str(tmp_path / "war.db"))
    现在 = time.time()
    日常公共.写入任务记录(库, 战.状态键, {"状态": "战斗日", "截止": 现在 + 40000, "时间": 现在})
    ctx = NS(
        数据库=库,
        设置=NS(是否每天读活动列表=False, 是否自动查看部落战状态=True),
        点击已确认安全按钮=Mock(return_value=True),
        脚本延时=Mock(),
        置脚本状态=Mock(),
    )
    图 = cv2.imdecode(
        np.fromfile(根 / "tests" / "fixtures" / "rc300" / "敌方地图_准备日_观战.jpg", np.uint8), 1
    )
    monkeypatch.setattr(战, "_截图", lambda c: 图)
    monkeypatch.setattr("任务流程.日常.面板工具.截图", lambda c: 图)
    monkeypatch.setattr("任务流程.日常.面板工具.是主世界主页", lambda *a: True)
    monkeypatch.setattr(战, "_是主世界主页", lambda *a: True)
    monkeypatch.setattr("任务流程.日常.面板工具.关到主页", Mock(return_value=True))
    monkeypatch.setattr(
        战, "_读文字", lambda *a: [("战斗日", (400, 80)), ("10小时", (400, 100)), ("我的剩余进攻次数：2/2", (400, 120))]
    )
    assert 战.看地图(ctx, 现在=现在) is not None
    assert "请手动进攻" in ctx.置脚本状态.call_args.args[0]
    assert 日常公共.读取任务记录(库, 战.状态键)["本次新提醒"] is True

    # 同一场次、同一剩余次数再次复查 → 去重不再重复刷「请手动进攻」
    记录 = 日常公共.读取任务记录(库, 战.记录键)
    记录["下次检查时间"] = 0
    日常公共.写入任务记录(库, 战.记录键, 记录)
    assert 战.看地图(ctx, 现在=现在 + 1800) is not None
    assert "本场已提醒过" in ctx.置脚本状态.call_args.args[0]
    assert 日常公共.读取任务记录(库, 战.状态键)["本次新提醒"] is False

    # 独立开关关闭时不再进入地图
    ctx.设置.是否自动查看部落战状态 = False
    记录 = 日常公共.读取任务记录(库, 战.记录键)
    记录["下次检查时间"] = 0
    日常公共.写入任务记录(库, 战.记录键, 记录)
    assert 战.看地图(ctx, 现在=现在 + 3600) is None


def test_夜世界建筑确认窗左侧两行升级时间可匹配菜单工期():
    from 模块 import 名称识别

    def 框(cx, cy):
        return [[cx - 20, cy - 8], [cx + 20, cy - 8], [cx + 20, cy + 8], [cx - 20, cy + 8]]

    菜单 = [
        (框(630, 114), "金矿", 0.99),
        (框(768, 111), "10分钟0秒", 0.95),
        (框(768, 125), "5000", 0.99),
    ]
    窗 = [
        (框(379, 44), "确定升至2级吗？", 0.99),
        (框(182, 250), "升级时间", 0.99),
        (框(181, 274), "10分钟", 0.99),
        (框(399, 524), "5 000", 0.99),
    ]
    assert 名称识别.标题没写名字(窗) is True
    assert 名称识别.菜单行价格工期(菜单, 114) == (5000, 600)
    assert 名称识别.窗内价格工期(窗) == (5000, 600)
    # 星空实验室「1天」细窄数字 1 被 OCR 吞成「天」时仍能识别为 1 天（86400 秒）
    星空窗 = [
        (框(378, 44), "确定升至6级吗？", 0.98),
        (框(181, 250), "升级时间", 1.0),
        (框(180, 274), "天", 0.58),
        (框(383, 524), "1000 000", 0.99),
    ]
    assert 名称识别.窗内价格工期(星空窗) == (1000000, 86400)


def test_夜世界关闭升级详情露出建造菜单慢帧也能完成双帧确认(monkeypatch):
    from 任务流程.基础任务框架 import 任务上下文

    ctx = 任务上下文.__new__(任务上下文)
    ctx._待命恢复世界 = "夜世界"
    ctx.置脚本状态 = Mock()
    ctx._检测升级详情弹窗关闭点 = Mock(side_effect=[(670, 40), None, None, None])
    ctx._当前画面是英雄升级详情 = Mock(return_value=False)
    ctx.获取OCR引擎 = Mock(return_value=Mock(return_value=([], None)))
    ctx._OCR确认升级详情页 = Mock(return_value=True)
    ctx.点击已确认安全按钮 = Mock(return_value=True)
    空图 = np.zeros((600, 800, 3), dtype=np.uint8)
    ctx.op = NS(获取屏幕图像cv=Mock(return_value=空图))
    时钟 = [100.0]

    def 慢识别(*_a, **_k):
        时钟[0] += 2.2
        顺序 = 慢识别.次
        慢识别.次 += 1
        页 = ("建造菜单展开", "夜世界主页", "夜世界主页")[min(顺序, 2)]
        return NS(页面=页, 世界="夜世界" if "夜世界" in 页 else "未知", 可信度=0.74, 摘要=lambda: 页)

    慢识别.次 = 0
    ctx._获取点击页面识别器 = lambda: NS(识别=慢识别)
    monkeypatch.setattr("time.monotonic", lambda: 时钟[0])
    ctx.脚本延时 = lambda ms: 时钟.__setitem__(0, 时钟[0] + ms / 1000.0)
    from 任务流程 import 建造菜单公共

    monkeypatch.setattr(建造菜单公共.建造菜单助手, "_公共_关闭建造菜单", lambda *a, **k: True)
    assert ctx.关闭升级详情弹窗(空图) is True
    assert ctx.页面恢复失败 is False


def test_夜世界菜单跳过带新角标的未建建筑():
    from 任务流程.夜世界.夜世界发育 import 解析建造菜单优先目标

    def 框(cx, cy):
        return [[cx - 20, cy - 8], [cx + 20, cy - 8], [cx + 20, cy + 8], [cx - 20, cy + 8]]

    菜单 = [
        (框(694, 86), "建议升级", 0.99),
        (框(636, 159), "熔岩火炮", 0.99),
        (框(633, 175), "新", 0.99),
        (框(630, 214), "金矿", 0.99),
    ]
    assert 解析建造菜单优先目标(菜单, [], 允许兜底=True) == ("金矿", (630, 214))

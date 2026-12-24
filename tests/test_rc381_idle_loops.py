"""rc381：12/24 早上查出来的三处白等。

1. 主号两边都满、工人全忙：学习试打每 50 秒进一次夜世界又被「满仓不打」挡回来，一百分钟 112 轮一场没打。
2. 副号空出一个工人、仓库全满，主号也没事做，四个小时没换过去（最后一个工人算成「留着刷墙」，当成没活）。
3. 镜头停在近景：翻满 10 个对手才停手再等四分钟；还有一场 23 个单位一个都放不下。
"""
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock, patch

import numpy as np
import pytest

from 应用.多账号概览 import 账号卡
from 应用.总览数据 import 升级项, 资源格
from 数据库.任务数据库 import 任务数据库, 玩家设置
from 模块 import 大脑, 换号参谋 as 参
from 线程.自动化机器人 import 自动化机器人

时 = 3600.0
现在 = 1_800_000_000.0


# ------------------------------------------------------------ 1. 学习试打
def _夜机(覆盖):
    机 = 自动化机器人.__new__(自动化机器人)
    机.停止事件 = threading.Event()
    机.数据库 = MagicMock()
    机.数据库.获取设置.return_value = 玩家设置(
        是否刷夜世界=True, 资源打满后动作="继续下一项", 夜世界满仓自动刷墙=True, 夜世界满仓防空跑=True)
    机.数据库.获取最新完整状态.return_value = NS(状态数据={"夜世界资源": {"金币": 6_500_000, "圣水": 6_500_000, "识别成功": True}})
    机.数据库.获取近期夜世界资源峰值.return_value = {"金币": 6_500_000, "圣水": 6_500_000}
    机._满仓动作覆盖 = 覆盖
    return 机


def _打夜世界(机):
    ctx = NS(数据库=机.数据库, 设置=机.设置, 置脚本状态=Mock(), 脚本延时=Mock(), 页面恢复失败=False, 停止事件=机.停止事件,
             刷墙安全中止=False)
    打了 = []

    def 打(_上下文):
        def 执行():
            打了.append(1)
            if len(打了) > 20:
                机.停止事件.set()
            return True
        return NS(执行=执行)

    成 = lambda *a, **k: NS(执行=lambda: True, _本轮未发现可收集圣水车=False)
    没工人 = lambda *a, **k: NS(执行=lambda: False, 已升级块数=0, 无可用建筑大师=True)
    with patch("线程.自动化机器人.到夜世界任务", 成), patch("线程.自动化机器人.收集资源任务", 成), \
         patch("线程.自动化机器人.更新夜世界资源状态任务", 成), patch("线程.自动化机器人.收集圣水车任务", 成), \
         patch("线程.自动化机器人.升级夜世界城墙任务", 没工人), patch("线程.自动化机器人.夜世界打鱼任务", 打), \
         patch.object(机, "_断线时恢复游戏连接", return_value=True), patch.object(机, "_有人点了换号", return_value=False), \
         patch.object(机, "_执行夜世界内政与发育", return_value=False):
        assert 机._执行夜世界刷资源计划(ctx, NS(执行=lambda: True))
    return len(打了)


def test_夜世界满着_学习试打真的打_打够一批就回():
    assert _打夜世界(_夜机("继续打鱼")) == 自动化机器人.托管夜世界单批最大场次


def test_夜世界满着_平时照旧不白打():
    assert _打夜世界(_夜机(None)) == 0


@pytest.fixture
def 托管(tmp_path, monkeypatch):
    from 模块.学习 import 配兵探索

    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    设置 = 库.获取设置()
    设置.满仓自动顺手刷墙, 设置.是否刷夜世界, 设置.是否刷主世界, 设置.是否夜世界星星奖励 = False, True, True, False
    设置.是否部落竞赛接任务, 设置.自动试打法, 设置.是否自适应调整配兵, 设置.黑油储存上限 = False, True, True, 260_000
    库.保存设置(设置)
    库.更新状态("家乡资源", {"识别成功": True, "可信": True, "位数已校验": True, "金币": 22_500_000, "圣水": 22_500_000,
                        "黑油": 260_000, "储罐参考上限": {"金币": 22_500_000, "圣水": 22_500_000}})
    monkeypatch.setattr(配兵探索, "检查待学习探索", lambda *a: {"需要学习": True, "任务键": "night_resource", "摘要": "3/15"})
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库, 机.停止事件 = 库, threading.Event()
    机._执行托管前置内政 = lambda *a: True
    机._空档打仗攒符石 = Mock(return_value=True)
    机.去过, 机.打得成 = [], False

    def 执行(键, c, d):
        机.去过.append(键)
        if 机.打得成:
            今 = time.strftime("%Y-%m-%d")
            旧 = ((库.获取最新完整状态().状态数据.get("今日统计") or {}).get("按日") or {}).get(今, {}).get("夜世界", {}).get("场次", 0)
            库.更新状态("今日统计", {"按日": {今: {"夜世界": {"场次": 旧 + 1}}}})
        return True, False

    机._执行任务计划项 = 执行
    歇着 = time.monotonic() + 1500
    机.ctx = NS(数据库=库, 设置=设置, _托管巡检根目录=tmp_path, 置脚本状态=Mock(), 页面恢复失败=False,
              _启用任务键集合={"account_hosting"}, _外层任务下次检查时间={"main_resource": 歇着, "night_resource": 歇着})
    return 机


def _跑(机, 几轮):
    机.去过.clear()
    for 轮 in range(几轮):
        机._执行账号托管任务(机.ctx, None, 轮 + 1)
    return 机.去过.count("night_resource")


def test_学习试打一场没打成_歇半小时先做别的(托管):
    assert _跑(托管, 5) == 1                                  # 以前是 5 次，每次白跑 50 秒
    assert 托管._空档打仗攒符石.call_count == 5                  # 没打成的那一轮起就去做别的
    assert any("一件没干成" in str(调.args[0]) for 调 in 托管.ctx.置脚本状态.call_args_list)
    from 模块 import 空跑看守

    新机 = 自动化机器人.__new__(自动化机器人)                  # 重开程序也记得
    新机.数据库, 新机.停止事件 = 托管.数据库, threading.Event()
    assert 新机._白跑歇着("学习试打") and "满仓时试新打法" in 空跑看守.歇着的话(托管.数据库)
    空跑看守.不用歇了(托管.数据库, ("学习试打",))
    assert _跑(托管, 1) == 1


def test_学习试打打成了_接着试(托管):
    托管.打得成 = True
    assert _跑(托管, 3) == 3
    托管._空档打仗攒符石.assert_not_called()


# ------------------------------------------------------------ 1b. 主号满仓没活：接着练打法，不空转也不去副号攒钱
def _没得学(托管, monkeypatch, 槽们):
    from 模块 import 多账号隔离
    from 模块.学习 import 配兵探索

    monkeypatch.setattr(配兵探索, "检查待学习探索", lambda *a: {"需要学习": False})
    monkeypatch.setattr(多账号隔离, "列出全部账号槽", lambda: 槽们)
    托管._空档打仗攒符石 = Mock(return_value=False)
    托管.覆盖 = []
    原 = 托管._执行任务计划项
    托管._执行任务计划项 = lambda 键, c, d: 托管.覆盖.append((键, 托管._满仓动作())) or 原(键, c, d)


主在, 副在 = [{"槽键": "a", "主号": True, "当前": True}], [{"槽键": "a", "主号": True, "当前": False}, {"槽键": "b", "当前": True}]


def test_主号满仓没活_接着打几场练打法(托管, monkeypatch):
    _没得学(托管, monkeypatch, 主在)
    托管.打得成 = True
    _跑(托管, 2)
    assert 托管.去过 == ["main_resource"] * 2 and 托管.覆盖[0] == ("main_resource", "继续打鱼")
    assert 托管._满仓动作覆盖 is None and any("空档练打法" in str(调.args[0]) for 调 in 托管.ctx.置脚本状态.call_args_list)


def test_练打法一场没打成_歇着不每轮白跑(托管, monkeypatch):
    _没得学(托管, monkeypatch, 主在)
    _跑(托管, 5)
    assert 托管.去过 == ["main_resource"]


def _改设置(托管, **改):
    设置 = 托管.数据库.获取设置()
    for 名, 值 in 改.items():
        setattr(设置, 名, 值)
    托管.数据库.保存设置(设置)


def test_这些时候不练打法(托管, monkeypatch):
    _没得学(托管, monkeypatch, 副在)
    _改设置(托管, 轮流托管多个账号=True)
    _跑(托管, 2)
    assert 托管.去过 == []                                       # 副号活派完就回主号
    _没得学(托管, monkeypatch, 主在)
    _改设置(托管, 自动试打法=False)
    _跑(托管, 2)
    assert 托管.去过 == []
    _改设置(托管, 自动试打法=True)
    托管._这个号要收尾 = lambda: True                              # 部落战、竞赛最后半小时：随时要去看
    _跑(托管, 2)
    assert 托管.去过 == []
    托管._这个号要收尾 = lambda: False
    _跑(托管, 1)
    assert 托管.去过 == ["main_resource"]


def test_不是满仓才没打的_不绕过去硬打(托管, monkeypatch):
    _没得学(托管, monkeypatch, 主在)
    托管.ctx._外层任务下次检查时间["main_resource"] = 0.0
    assert not 托管._空档练打法(托管.ctx, None) and 托管.去过 == []


# ------------------------------------------------------------ 2. 换号
def _卡(当前, 主号, 闲, 满, 看=0.0, 下个=3 * 时):
    return 账号卡("a" if 主号 else "b", "", "", 19 if 主号 else 16, 当前, "新手号", True, 现在 - 看, 0.0, (闲, 5), 0,
               [资源格("主世界", "金币", int(100 * 满), 100), 资源格("主世界", "圣水", int(100 * 满), 100)],
               [升级项("金矿", "主世界", "建筑", 现在 + 下个, 现在 - 时), 升级项("飞龙", "主世界", "实验室", 现在 + 9 * 时, 现在 - 时)], 主号)


def test_仓库满了_留着刷墙的工人也算有活():
    势 = lambda **改: 参.局势(_卡(**{"当前": False, "主号": False, "闲": 1, "满": 0.95, "看": 时, **改}), 现在, True)
    assert 势()["闲工人"] == 1 and 参._有活没派(势())
    assert 势(看=600)["闲工人"] == 0                             # 刚离开：别来回跑
    assert 势(满=0.5)["闲工人"] == 0                             # 钱没满：照旧留着
    assert 势(闲=0)["闲工人"] == 0
    assert 势(当前=True)["闲工人"] == 0                          # 人就在这边：每轮自己会去刷
    assert 势(闲=3)["闲工人"] == 3 and 势(闲=3, 满=0.5)["闲工人"] == 2


def test_主号满着没事做_副号该刷墙就换过去():
    """12/24 06:54：主号工人都忙、仓库满；副号空出一个工人、金币圣水全满，却判成「没事做」留在主号。"""
    主 = 参.局势(_卡(True, True, 0, 1.0), 现在, True)
    副 = 参.局势(_卡(False, False, 1, 1.0, 看=时), 现在, True)
    assert 大脑.能去([主, 副]) == {0, 1} and 大脑._号贴(副) == "有活没派" and 大脑._号贴(主) == "没事做"
    assert 参.规则挑([主, 副])["去"] == 1
    有活主 = 参.局势(_卡(True, True, 2, 1.0), 现在, True)
    assert 参.规则挑([有活主, 副])["去"] == 0                     # 主号有活照旧先做主号


# ------------------------------------------------------------ 3. 镜头停在近景
@pytest.fixture
def 搜索(monkeypatch):
    from 任务流程.主世界打鱼 import 等待战斗结束并回营 as 回营模
    from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务

    任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
    任务.上下文 = NS(_拿星模式=True, 置脚本状态=Mock(), 设置=NS(是否采集进攻界面图像=False),
                 op=NS(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)))
    任务.等待下一个按钮出现 = lambda c: True
    任务.识别当前资源 = lambda c, i: {"金币": 1, "圣水": 1, "黑油": 1}
    任务.已出现图片 = lambda *a, **k: (False, (0, 0))
    任务.点击下一个按钮 = Mock(return_value=True)
    任务._读取搜索限制配置 = lambda c: (60, 600.0, 10)
    任务._拿星太难打 = lambda *a: ""
    任务._一个资源建筑都认不出 = lambda 图: True
    任务.等待搜索失效后自然回营 = Mock(return_value=True)
    任务.结束 = Mock(return_value=True)
    monkeypatch.setattr(回营模, "等待战斗结束并回营任务", lambda c: NS(点击放弃战斗按钮=任务.结束))
    return 任务


def test_连着三个认不出_回村拉远(搜索):
    ctx = 搜索.上下文
    assert [搜索.执行单次搜索(ctx, 次, 0) for 次 in (1, 2)] == [False, False] and not 搜索.结束.called
    assert 搜索.执行单次搜索(ctx, 3, 0) is True
    assert ctx._搜索阶段自然回营 and ctx._进攻前先拉远 and 搜索.结束.call_count == 1


def test_半小时内最多回两次_再不行照旧停手(搜索):
    ctx = 搜索.上下文
    for _ in range(2):
        搜索._连续YOLO失败次数 = 2
        assert 搜索.执行单次搜索(ctx, 1, 0) is True
    搜索._连续YOLO失败次数 = 2
    assert [搜索.执行单次搜索(ctx, 次, 0) for 次 in range(3, 11)] == [False] * 8
    assert 搜索.结束.call_count == 2 and "镜头可能歪了" in 搜索._搜索熔断原因


def test_中间认出一个就重新数(搜索):
    搜索.执行单次搜索(搜索.上下文, 1, 0), 搜索.执行单次搜索(搜索.上下文, 2, 0)
    搜索._一个资源建筑都认不出 = lambda 图: False
    搜索.执行单次搜索(搜索.上下文, 3, 0)
    assert 搜索._连续YOLO失败次数 == 0 and not 搜索.结束.called


def test_进攻前先真捏一次_不信村里的判断():
    from 任务流程.基础任务框架 import 任务上下文

    ctx = 任务上下文.__new__(任务上下文)
    捏 = Mock(return_value=True)
    ctx.__dict__.update(停止事件=None, 设备=NS(游戏内拉远视距=捏), 置脚本状态=Mock(), 脚本延时=Mock(),
                        _视距自检确认主世界主页=lambda: True, _视距自检取新帧=lambda: None,
                        _视距自检已达最远=lambda 图, *a: (True, ""), _进攻前先拉远=True)
    assert ctx.确保主页最远视距() is True and 捏.call_count == 1
    assert ctx.确保主页最远视距() is True and 捏.call_count == 1      # 只捏这一次


def test_一个兵都放不下_拉远了再放一次():
    from 任务流程.主世界打鱼.进攻 import 进攻任务
    from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标

    任务 = 进攻任务.__new__(进攻任务)
    图 = np.full((600, 800, 3), (40, 140, 60), dtype=np.uint8)
    近 = {"是": True}
    捏 = Mock(side_effect=lambda **k: 近.update(是=False) or True)

    def 境():
        return NS(op=NS(获取屏幕图像cv=lambda *a, **k: 图 if not a else 图[a[1]:a[3], a[0]:a[2]]), 设备=NS(游戏内拉远视距=捏),
                  设置=玩家设置(是否启用高速下兵=False, 下兵间隔毫秒=5, 是否自动配兵=False, 是否自动配置军队=False),
                  停止事件=NS(is_set=lambda: False), 本场进攻方向=["左下"], 点击=lambda *a, **k: True, 脚本延时=lambda _=0: None,
                  当前兵栏清单=[{"槽位": 1, "名称": "兵种_飞龙", "类别": "兵种", "数量": 1, "区域": (56, 493, 112, 594)}],
                  置脚本状态=Mock(), 保活心跳=lambda *a, **k: None, 识别点击画面=lambda **k: NS(页面="战斗中", 可信度=0.95))

    def 下(ctx):
        空 = {"战中画面检查": None, "处理待放英雄技能": None, "战斗是否仍在进行": True, "是否为灰色图片": False, "刷新选中兵种后的下兵边界": None,
             "复核兵栏槽位选择": True, "生成可下兵候选点": [], "生成外扩下兵候选点": [], "_重新选中丢失的卡片": False,
             "读取兵栏槽位图像": np.zeros((20, 20, 3), np.uint8)}
        桩 = [patch.object(任务, 名, return_value=值) for 名, 值 in 空.items()]
        桩.append(patch.object(任务, "判断下兵反馈", side_effect=lambda *a: not 近["是"]))
        for 个 in 桩:
            个.start()
        try:
            return 任务.执行下兵流程(ctx, [{"中心坐标": 坐标(394, 476), "靠近边缘": True}], 图)
        finally:
            for 个 in 桩:
                个.stop()

    ctx = 境()
    assert len(下(ctx)) == 1 and 捏.call_count == 1 and ctx._进攻前先拉远      # 下一场进攻前也先拉远
    近["是"], 捏.side_effect = True, lambda **k: True                         # 拉远也没用：只拉一次，照旧停手
    捏.reset_mock()
    assert not 下(境()) and 捏.call_count == 1

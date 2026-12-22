"""空军阵容英雄殿后、技能按血量释放；圣水车没确认但仍在夜世界主页时继续打。"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 进攻_英雄技能
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标
from 线程.自动化机器人 import 自动化机器人

样本目录 = Path(__file__).parent / "fixtures"
英雄5 = {"槽位": 5, "类别": "英雄", "名称": "英雄_飞盾战神", "数量": 1, "区域": (314, 493, 370, 594)}
英雄6 = {"槽位": 6, "类别": "英雄", "名称": "英雄_飞龙公爵", "数量": 1, "区域": (375, 493, 431, 594)}


def _画面(名称):
    图 = np.zeros((600, 800, 3), np.uint8)
    图[425:] = cv2.imread(str(样本目录 / f"{名称}.png"))
    return 图


def test_读英雄血条():
    满 = _画面("main_hero_hp_full_rc199")
    assert 进攻任务._英雄剩余血量(满, 英雄5["区域"]) > 0.95
    assert 0.8 < 进攻任务._英雄剩余血量(满, 英雄6["区域"]) < 0.95
    低 = _画面("main_hero_hp_low_rc199")
    assert 进攻任务._英雄剩余血量(低, 英雄5["区域"]) == pytest.approx(0.76, abs=0.05)
    assert 进攻任务._英雄剩余血量(低, 英雄6["区域"]) < 0.3


def _下兵(策略, *, 弓箭手数=1, 英雄=("英雄_飞盾战神", "英雄_飞龙公爵")):
    任务 = 进攻任务.__new__(进攻任务)
    顺序, 立即放技能 = [], []
    单位 = lambda 槽, 类, 名, 数=1: {"槽位": 槽, "类别": 类, "名称": 名, "数量": 数, "区域": (0, 493, 56, 594)}
    上下文 = SimpleNamespace(
        设置=SimpleNamespace(是否自动配兵=False, 下兵间隔毫秒=5), 本场进攻策略=策略,
        当前兵栏清单=[
            单位(1, "兵种", "兵种_雷龙"), 单位(2, "兵种", "兵种_飞龙"), 单位(3, "兵种", "兵种_弓箭手", 弓箭手数),
            单位(4, "攻城器械", "未匹配攻城器械模板"), 单位(5, "英雄", 英雄[0]),
            单位(6, "英雄", 英雄[1]), 单位(7, "药水", "法术_闪电法术"),
        ],
        点击=lambda *_a, **_k: True, 置脚本状态=lambda *_a, **_k: None, 脚本延时=lambda _毫秒: None,
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: np.full((30, 30, 3), (0, 80, 200), np.uint8)),
    )
    for 名 in ("准备可下兵区域", "记录可下兵点标记", "刷新选中兵种后的下兵边界"):
        setattr(任务, 名, lambda *_a, **_k: None)
    任务.生成可下兵候选点 = 任务.生成外扩下兵候选点 = lambda *_a: [(100, 100)]
    任务.复核兵栏槽位选择 = 任务.战斗是否仍在进行 = lambda *_a: True
    任务.是否为灰色图片 = lambda _图: False
    任务.取高速下兵批次 = lambda *_a: 1
    任务.处理待放英雄技能 = lambda *_a: False
    任务.尝试下兵至可用位置 = lambda _c, 项, *_a, **_k: (顺序.append(项["槽位"]) or True, (100, 100))
    任务.尝试释放英雄技能 = lambda _c, 项: 立即放技能.append(项["槽位"]) or True
    任务.执行下兵流程(上下文, [{"中心坐标": 坐标(100, 100)}])
    return 顺序, 立即放技能, 上下文


def test_空军阵容英雄最后下且技能先登记():
    顺序, 立即, 上下文 = _下兵("空军单侧集中推进")
    assert 顺序 == [1, 2, 4, 3, 5, 6]
    assert 立即 == []
    assert set(上下文._待放英雄技能) == {5, 6}


def test_压暗判断():
    assert 进攻任务._战斗画面被压暗(_画面("main_hero_hp_dimmed_rc199"))
    assert not 进攻任务._战斗画面被压暗(_画面("main_hero_hp_full_rc199"))


def test_其他策略以龙为主时英雄也殿后并记进档案():
    """rc316：稳健三星带龙时脆皮英雄先下 11 秒就倒，改成跟在龙后面。"""
    顺序, 立即, 上下文 = _下兵("集中资源")
    assert 顺序 == [1, 2, 4, 3, 5, 6]
    assert 立即 == []
    assert 上下文.本场下兵顺序 == "王殿后"


def test_地面兵为主时带一条龙英雄照旧先下():
    顺序, 立即, 上下文 = _下兵("集中资源", 弓箭手数=40)
    assert list(dict.fromkeys(顺序)) == [5, 6, 4, 1, 2, 3]
    assert 立即 == [5, 6]
    assert 上下文.本场下兵顺序 == ""


@pytest.fixture
def 技能场景(monkeypatch):
    时钟 = [100.0]
    monkeypatch.setattr(进攻_英雄技能.time, "monotonic", lambda: 时钟[0])
    任务 = 进攻任务.__new__(进攻任务)
    画面 = ["main_hero_hp_full_rc199"]
    上下文 = SimpleNamespace(
        _本场延后英雄技能=True, _待放英雄技能={}, 置脚本状态=lambda *_a, **_k: None,
        脚本延时=lambda 毫秒: 时钟.__setitem__(0, 时钟[0] + 毫秒 / 1000),
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: _画面(画面[0])),
    )
    任务._已停止 = lambda *_a: False
    任务._保活心跳 = lambda *_a, **_k: None
    任务.战斗是否仍在进行 = lambda *_a: True
    任务.尝试释放英雄技能 = Mock(return_value=True)
    任务.登记或释放英雄技能(上下文, 英雄6)
    return 任务, 上下文, 时钟, 画面


def test_掉血连续两帧才放技能(技能场景):
    任务, 上下文, 时钟, 画面 = 技能场景
    时钟[0] += 3
    assert 任务.处理待放英雄技能(上下文)
    # rc297：读到一帧偏低就当场再看一帧；第二帧正常（动画误读）就不放。
    帧 = iter(["main_hero_hp_low_rc199", "main_hero_hp_full_rc199"])
    上下文.op.获取屏幕图像cv = lambda *_a, **_k: _画面(next(帧, "main_hero_hp_full_rc199"))
    任务._先选掉战斗奖励弹窗 = lambda *_a, **_k: False
    任务.处理待放英雄技能(上下文)
    任务.尝试释放英雄技能.assert_not_called()
    # 两帧都低：同一轮就放，不等下一轮。
    上下文.op.获取屏幕图像cv = lambda *_a, **_k: _画面("main_hero_hp_low_rc199")
    assert not 任务.处理待放英雄技能(上下文)
    任务.尝试释放英雄技能.assert_called_once()


@pytest.mark.parametrize("名称", ["飞龙公爵", "大守护者", "弓箭女皇"])
def test_各英雄满血按学习参数等待(技能场景, 名称):
    from 模块.学习 import 技能学习
    任务, 上下文, 时钟, _ = 技能场景
    上下文._待放英雄技能.clear()
    上下文._主世界技能学习策略 = "知识库均衡"
    任务.登记或释放英雄技能(上下文, dict(英雄6, 名称="英雄_" + 名称))
    秒 = 技能学习.计算主世界英雄技能参数(名称, "知识库均衡")["最长秒"]
    任务.等待并释放延后英雄技能(上下文)
    任务.尝试释放英雄技能.assert_called_once()
    assert 秒 <= 时钟[0] - 100 < 秒 + 1


def test_一直满血则到时限也会放(技能场景):
    任务, 上下文, 时钟, _ = 技能场景
    任务.等待并释放延后英雄技能(上下文)
    任务.尝试释放英雄技能.assert_called_once()
    # 飞龙公爵的知识库策略覆盖了默认等待上限。
    assert 14 <= 时钟[0] - 100 < 15


def test_策略不可用时保留25秒兜底(技能场景, monkeypatch):
    from 模块.学习 import 技能学习
    任务, 上下文, 时钟, _ = 技能场景
    上下文._待放英雄技能.clear()
    monkeypatch.setattr(技能学习, "计算主世界英雄技能参数", Mock(side_effect=ValueError))
    任务.登记或释放英雄技能(上下文, 英雄6)
    任务.等待并释放延后英雄技能(上下文)
    任务.尝试释放英雄技能.assert_called_once()
    assert 25 <= 时钟[0] - 100 < 27


def test_守技能时遇到奖励弹窗选完继续守到放技能(技能场景):
    任务, 上下文, 时钟, _ = 技能场景
    页面 = iter(["战斗过渡", "战斗奖励选择"])
    战斗中 = iter([False, False])
    任务.战斗是否仍在进行 = lambda *_a: next(战斗中, True)
    上下文.识别点击画面 = lambda: SimpleNamespace(页面=next(页面, "战斗中"))
    上下文.尝试选择战斗奖励 = Mock(return_value=True)
    任务.等待并释放延后英雄技能(上下文)
    上下文.尝试选择战斗奖励.assert_called_once()
    任务.尝试释放英雄技能.assert_called_once()


def test_奖励弹窗压暗画面时不误读没血_先选奖励(技能场景):
    任务, 上下文, 时钟, 画面 = 技能场景
    时钟[0] += 3
    画面[0] = "main_hero_hp_dimmed_rc199"
    上下文.识别点击画面 = lambda: SimpleNamespace(页面="战斗奖励选择")
    上下文.尝试选择战斗奖励 = Mock(return_value=True)
    for _ in range(3):
        assert 任务.处理待放英雄技能(上下文)
    任务.尝试释放英雄技能.assert_not_called()
    assert 上下文.尝试选择战斗奖励.called


def test_弹窗淡入时页面仍报战斗中_按压暗不采信血量(技能场景):
    任务, 上下文, 时钟, 画面 = 技能场景
    时钟[0] += 3
    画面[0] = "main_hero_hp_dimmed_rc199"
    上下文.识别点击画面 = lambda: SimpleNamespace(页面="战斗中")
    for _ in range(3):
        assert 任务.处理待放英雄技能(上下文)
    任务.尝试释放英雄技能.assert_not_called()


@pytest.mark.parametrize("已有,上限,满", [
    (1000, 1000, True), (1000, 0, True), (1000, 100, True), (893, 1000, False), (0, 1000, False), (0, 0, False),
])
def test_材料上限漏读末尾零也算已满(已有, 上限, 满):
    from 模块.战斗奖励选择 import 奖励卡片
    assert 奖励卡片(序号=0, 中心X=242, 已有=已有, 上限=上限).材料已满 is 满


def test_弹窗期间先选奖励再问战斗是否仍在进行(技能场景):
    任务, 上下文, 时钟, 画面 = 技能场景
    步骤 = []
    画面[0] = "main_hero_hp_dimmed_rc199"

    def 选择():
        步骤.append("选奖励")
        画面[0] = "main_hero_hp_full_rc199"
        return True

    上下文.尝试选择战斗奖励 = 选择
    任务.战斗是否仍在进行 = lambda *_a: 步骤.append("问战斗") or True
    任务.等待并释放延后英雄技能(上下文)
    assert 步骤[0] == "选奖励" and 步骤.count("选奖励") == 1
    任务.尝试释放英雄技能.assert_called_once()


def test_守技能时战斗已结算立即返回(技能场景):
    任务, 上下文, 时钟, _ = 技能场景
    任务.战斗是否仍在进行 = lambda *_a: False
    上下文.识别点击画面 = lambda: SimpleNamespace(页面="战斗结算")
    任务.等待并释放延后英雄技能(上下文)
    任务.尝试释放英雄技能.assert_not_called()
    assert 时钟[0] == 100.0


@pytest.mark.parametrize("页面,期望", [
    (["主世界主页", "夜世界主页", "夜世界主页", "夜世界主页"], True),
    (["夜世界主页", "未知", "夜世界主页", "未知", "夜世界主页", "未知"], False),
    (["主世界主页"] * 6, False),
])
def test_连续三帧夜世界主页才算确认(页面, 期望):
    序列 = iter(页面)

    def 识别(*_a, **_k):
        页 = next(序列)
        return SimpleNamespace(页面=页, 世界=页[:3] if 页 != "未知" else "未知", 可信度=0.9)

    上下文 = SimpleNamespace(
        脚本延时=lambda _毫秒: None, op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: None),
        _获取点击页面识别器=lambda: SimpleNamespace(识别=识别),
    )
    assert 自动化机器人._连续确认夜世界主页(上下文) is 期望


def test_补放闪电期间也会检查英雄技能(技能场景):
    任务, 上下文, 时钟, _ = 技能场景
    时钟[0] += 26
    上下文.当前兵栏清单 = [{"名称": "法术_闪电法术", "类别": "药水", "数量已确认": True,
                    "数量": 2, "区域": (442, 493, 498, 594)}]
    上下文.点击 = lambda *_a, **_k: True
    读数 = iter([2, 1, 0])
    任务.读取槽位显示兵量 = lambda *_a, **_k: next(读数)
    assert 任务.执行已识别闪电法术(上下文)
    任务.尝试释放英雄技能.assert_called_once()


雷龙1 = {"槽位": 1, "类别": "兵种", "名称": "兵种_雷龙", "数量": 11, "区域": (58, 493, 114, 594)}
攻城4 = {"槽位": 4, "类别": "攻城器械", "名称": "未匹配攻城器械模板", "数量": 1, "区域": (251, 493, 307, 594)}


def test_落点避开兵栏卡片上沿():
    上下文 = SimpleNamespace(当前兵栏清单=[雷龙1, 攻城4, 英雄5, 英雄6])
    碰到 = 进攻任务._落点会碰到兵栏卡片
    for 点 in ((290, 479), (291, 480), (300, 487), (330, 470)):  # 今天几次漏放的落点
        assert 碰到(上下文, *点)
    assert 碰到(上下文, 80, 485) and not 碰到(上下文, 80, 478)
    assert not 碰到(上下文, 282, 460)
    assert not 碰到(上下文, 600, 488)  # 右侧没有卡片
    assert not 碰到(SimpleNamespace(), 290, 479)


def _场景(画面, **额外):
    点击 = []
    上下文 = SimpleNamespace(
        点击=lambda x, y, **_k: 点击.append((x, y)), 置脚本状态=lambda *_a, **_k: None,
        脚本延时=lambda _毫秒: None,
        op=SimpleNamespace(获取屏幕图像cv=lambda 左, 上, 右, 下, **_k: _画面(画面)[上:下, 左:右]), **额外,
    )
    return 进攻任务.__new__(进攻任务), 上下文, 点击


def test_选中丢失时重选雷龙_原落点不拉黑():
    任务, 上下文, 点击 = _场景("main_selection_lost_rc199")
    任务.战斗是否仍在进行 = lambda *_a: True
    任务.下兵点是否位于可下兵区域 = lambda *_a, **_k: True
    任务.读取槽位显示兵量 = lambda *_a, **_k: 5
    任务.判断下兵反馈 = lambda *_a: (86, 543) in 点击  # 重选之后才放得出去
    结果 = 任务.尝试下兵至可用位置(上下文, 雷龙1, 坐标(306, 401), [(241, 440), (221, 423)], 5)
    assert 结果 == (True, (241, 440))
    assert 点击 == [(241, 440), (86, 543), (241, 440)]
    assert not 上下文._本场全局被拒绝下兵点


def test_已在场的英雄和用完的兵绝不重选():
    战前 = np.zeros((600, 800, 3), np.uint8)
    战前[480:] = cv2.imread(str(样本目录 / "home_tray_before_deploy_rc197.png"))
    任务, 上下文, 点击 = _场景("main_hero_hp_full_rc199", _战斗开始兵栏画面=战前)
    assert not 任务._重新选中丢失的卡片(上下文, 英雄5)
    assert not 任务._重新选中丢失的卡片(上下文, 攻城4)
    assert not 任务._重新选中丢失的卡片(上下文, 雷龙1)
    assert 点击 == []


def _七张卡():
    return [
        {"槽位": 序, "类别": 类, "名称": 名, "数量": 量, "数量已确认": True, "区域": (左, 493, 左 + 56, 594)}
        for 序, (类, 名, 量, 左) in enumerate([
            ("兵种", "兵种_雷龙", 11, 58), ("兵种", "兵种_飞龙", 1, 119), ("兵种", "兵种_弓箭手", 2, 179),
            ("攻城器械", "未匹配攻城器械模板", 1, 251), ("英雄", "英雄_飞盾战神", 1, 314),
            ("英雄", "英雄_飞龙公爵", 1, 375), ("药水", "法术_闪电法术", 11, 442),
        ], 1)
    ]


@pytest.mark.parametrize("战前,现在,移动的槽位,多出兵", [
    ("main_tray_shift_before_rc199", "main_tray_shift_troop_after_rc199", {1, 2, 3, 4, 5, 6, 7}, True),
    ("main_tray_shift_spell_before_rc199", "main_tray_shift_spell_after_rc199", {7}, False),
    ("main_tray_shift_before_rc199", "main_tray_shift_before_rc199", set(), False),
])
def test_奖励卡插入兵栏后更新各卡位置(战前, 现在, 移动的槽位, 多出兵):
    任务, 上下文, _ = _场景(现在, 当前兵栏清单=_七张卡(), _战斗开始兵栏画面=_画面(战前))
    任务.读取槽位显示兵量 = lambda *_a, **_k: 2
    原位 = {项["槽位"]: 项["区域"][0] for 项 in 上下文.当前兵栏清单}
    assert 任务.同步兵栏位置(上下文) is bool(移动的槽位)
    现位 = {项["槽位"]: 项["区域"][0] for 项 in 上下文.当前兵栏清单 if 项["槽位"] < 100}
    assert {槽 for 槽 in 原位 if 现位[槽] != 原位[槽]} == 移动的槽位
    assert any(项["名称"] == "奖励兵" for 项 in 上下文.当前兵栏清单) is 多出兵
    # 再核对一次不会重复右移
    assert not 任务.同步兵栏位置(上下文)


def test_兵栏右移后仍能认出没放的英雄():
    任务, 上下文, _ = _场景("main_tray_hero_left_after_rc199", 当前兵栏清单=_七张卡(),
                     _战斗开始兵栏画面=_画面("main_tray_hero_left_before_rc199"))
    任务.读取槽位显示兵量 = lambda *_a, **_k: 3
    assert 任务.同步兵栏位置(上下文)
    单次 = {项["名称"]: 任务.单次单位仍未部署(上下文, 项) for 项 in 上下文.当前兵栏清单 if 项["类别"] in {"英雄", "攻城器械"}}
    assert 单次 == {"未匹配攻城器械模板": False, "英雄_飞盾战神": False, "英雄_飞龙公爵": True}


def test_弹窗压暗时不能算英雄已放出():
    任务, 上下文, 点击 = _场景("main_hero_hp_dimmed_rc199")
    任务.战斗是否仍在进行 = lambda *_a: True
    任务.下兵点是否位于可下兵区域 = lambda *_a, **_k: True
    任务.判断下兵反馈 = lambda *_a: True  # 压暗让卡面像素全变
    任务._重新选中丢失的卡片 = lambda *_a: False
    assert 任务.尝试下兵至可用位置(上下文, 英雄6, 坐标(300, 100), [(311, 63)], 5) == (False, None)
    assert not getattr(上下文, "_本场已部署槽位", None)


def test_弹窗关闭由暗变亮不能算英雄已放出():
    任务, 上下文, _ = _场景("main_tray_hero_left_before_rc199", 当前兵栏清单=_七张卡(),
                     _战斗开始兵栏画面=_画面("main_tray_hero_left_before_rc199"))
    任务.战斗是否仍在进行 = lambda *_a: True
    任务.下兵点是否位于可下兵区域 = lambda *_a, **_k: True
    任务.判断下兵反馈 = lambda *_a: True
    任务._重新选中丢失的卡片 = lambda *_a: False
    assert 任务.尝试下兵至可用位置(上下文, dict(英雄5), 坐标(300, 100), [(328, 51)], 5) == (False, None)


def _闪电场景(拒绝次数):
    任务 = 进攻任务.__new__(进攻任务)
    剩 = [3]
    状态 = {"弹窗": False, "拒绝": 拒绝次数, "处理": 0}

    def 点击(x, y, **_k):
        if 状态["拒绝"]:
            状态["拒绝"] -= 1
            return False
        if y < 490:
            剩[0] = max(0, 剩[0] - 1)
        return True

    上下文 = SimpleNamespace(
        点击=点击, 置脚本状态=lambda *_a, **_k: None, 脚本延时=lambda _毫秒: None, 本场进攻方向=["左上"],
        当前兵栏清单=[{"槽位": 7, "名称": "法术_闪电法术", "类别": "药水", "数量已确认": True, "数量": 11,
                    "区域": (442, 493, 498, 594)}],
        op=SimpleNamespace(获取屏幕图像cv=lambda 左, 上, 右, 下, **_k: np.zeros((下 - 上, 右 - 左, 3), np.uint8)),
        _战斗开始兵栏画面=np.zeros((600, 800, 3), np.uint8),
    )
    任务._已停止 = lambda *_a: False
    任务._保活心跳 = lambda *_a, **_k: None
    任务.战斗是否仍在进行 = lambda *_a: True
    任务.读取槽位显示兵量 = lambda *_a, **_k: 剩[0]
    任务.战中画面检查 = lambda *_a: 状态.__setitem__("处理", 状态["处理"] + 1)
    return 任务, 上下文, 剩, 状态


def test_闪电点击被弹窗拒绝后处理弹窗继续放完():
    任务, 上下文, 剩, 状态 = _闪电场景(0)
    原点击, 次 = 上下文.点击, [0]

    def 点击(x, y, **_k):
        次[0] += 1
        return False if 次[0] == 2 else 原点击(x, y)  # 第一发落点被拒

    上下文.点击 = 点击
    任务.执行已识别闪电法术(上下文)
    assert 剩[0] == 0 and 状态["处理"] >= 1


def test_收尾时还剩闪电会再放一轮():
    任务, 上下文, 剩, _ = _闪电场景(0)
    任务.补放剩余闪电(上下文)
    assert 剩[0] == 0
    任务.执行已识别闪电法术 = Mock()
    任务.补放剩余闪电(上下文)  # 已经放完就不再动
    任务.执行已识别闪电法术.assert_not_called()


@pytest.mark.parametrize("截图秒,立即放", [(0.15, False), (1.0, True)])
def test_截图慢时英雄技能落地就放(monkeypatch, 截图秒, 立即放):
    时 = [0.0]
    monkeypatch.setattr(进攻_英雄技能.time, "perf_counter", lambda: 时[0])
    任务 = 进攻任务.__new__(进攻任务)

    def 截图(*_a, **_k):
        时[0] += 截图秒
        return _画面("main_hero_hp_full_rc199")

    上下文 = SimpleNamespace(
        _本场延后英雄技能=True, _待放英雄技能={}, 置脚本状态=lambda *_a, **_k: None,
        op=SimpleNamespace(获取屏幕图像cv=截图),
    )
    任务.尝试释放英雄技能 = Mock(return_value=True)
    任务.登记或释放英雄技能(上下文, 英雄6)
    assert 任务.尝试释放英雄技能.called is 立即放
    assert bool(上下文._待放英雄技能) is not 立即放


def test_前置闪电中途弹出奖励窗先选奖励不误点():
    """W4 假战场复现的根因：前置闪电（带最长秒数）每发之间也要做战中画面检查。"""
    任务 = 进攻任务.__new__(进攻任务)
    正常图 = _画面("main_hero_hp_full_rc199")
    压暗图 = _画面("main_hero_hp_dimmed_rc199")
    状态 = {"剩": 8, "奖励弹窗": False, "已选奖励": 0, "奖励期间误点": [], "顺序": []}
    槽位 = {"槽位": 7, "名称": "法术_闪电法术", "类别": "药水", "数量已确认": True, "数量": 8,
          "区域": (442, 493, 498, 594)}

    def 截图(左=0, 上=0, 右=800, 下=600, **_k):
        底 = 压暗图 if 状态["奖励弹窗"] else 正常图
        return 底[上:下, 左:右].copy()

    def 点击(x, y, **_k):
        if y < 480:
            if 状态["奖励弹窗"]:
                状态["奖励期间误点"].append((x, y))
                return False
            状态["剩"] = max(0, 状态["剩"] - 1)
            if 状态["剩"] == 3:
                # 模拟第 5 发落地后立即弹出“选择一项奖励”压暗弹窗。
                状态["奖励弹窗"] = True
        return True

    def 选奖励():
        assert 状态["奖励弹窗"]
        状态["奖励弹窗"] = False
        状态["已选奖励"] += 1
        状态["顺序"].append("选奖励")
        # 同时模拟兵栏插入奖励卡，闪电槽位右移一格。
        槽位["区域"] = (504, 493, 560, 594)
        return True

    上下文 = SimpleNamespace(
        点击=点击, 尝试选择战斗奖励=选奖励, 置脚本状态=lambda *_a, **_k: None,
        脚本延时=lambda _毫秒: None, 本场进攻方向=["左上"], 当前兵栏清单=[槽位],
        op=SimpleNamespace(获取屏幕图像cv=截图),
        _战斗开始兵栏画面=正常图.copy(), _战斗状态缓存时间=999999.0,
    )
    任务._已停止 = lambda *_a: False
    任务._保活心跳 = lambda *_a, **_k: None
    任务.战斗是否仍在进行 = lambda _c: (状态["顺序"].append(("判战", _c._战斗状态缓存时间)), True)[1]
    任务.读取槽位显示兵量 = lambda _c, 区域, **_k: None if 区域 != 槽位["区域"] else 状态["剩"]
    任务.同步兵栏位置 = lambda *_a, **_k: False

    assert 任务.执行已识别闪电法术(上下文, 最长秒数=20.0)
    assert 状态["奖励期间误点"] == [], "奖励窗出现期间绝不能发出普通落点点击"
    assert 状态["已选奖励"] == 1 and 状态["剩"] == 0
    assert 槽位["区域"] == (504, 493, 560, 594)
    # 选完奖励会把战斗状态缓存时间清零，紧接着的判战拿的是清零后的状态。
    选位 = 状态["顺序"].index("选奖励")
    assert 状态["顺序"][选位 + 1] == ("判战", 0.0)


def test_战中画面检查_正常帧只截一次全屏图():
    任务 = 进攻任务.__new__(进攻任务)
    正常图 = _画面("main_hero_hp_full_rc199")
    截图次数 = []

    def 截图(左=0, 上=0, 右=800, 下=600, **_k):
        截图次数.append((左, 上, 右, 下))
        return 正常图[上:下, 左:右].copy()

    传入图 = []
    上下文 = SimpleNamespace(
        尝试选择战斗奖励=Mock(), 置脚本状态=lambda *_a, **_k: None,
        op=SimpleNamespace(获取屏幕图像cv=截图),
        _战斗开始兵栏画面=正常图.copy(),
    )
    任务.同步兵栏位置 = lambda _c, 图像=None: (传入图.append(图像), False)[1]
    任务.战中画面检查(上下文)
    assert len(截图次数) == 1 and len(传入图) == 1 and 传入图[0] is not None
    上下文.尝试选择战斗奖励.assert_not_called()


def test_部落援军带来的闪电另占一格也要放():
    """12/22 实机：自己 x9 在第 7 格，援军 x1 在第 9 格，那一瓶从来没放过。"""
    任务, 上下文, _, _ = _闪电场景(0)
    左们 = {442: 9, 570: 1}
    上下文.当前兵栏清单 = [
        {"槽位": 序, "名称": "法术_闪电法术", "类别": "药水", "数量已确认": True, "数量": 数, "区域": (左, 493, 左 + 56, 594)}
        for 序, (左, 数) in zip((7, 9), list(左们.items()))
    ]
    选中 = [None]

    def 点击(x, y, **_k):
        if y >= 493:
            选中[0] = next(左 for 左 in 左们 if 左 <= x <= 左 + 56)
        else:
            左们[选中[0]] -= 1
        return True

    上下文.点击 = 点击
    任务.读取槽位显示兵量 = lambda _上, 区域, **_k: 左们[区域[0]]
    assert 任务.执行已识别闪电法术(上下文)
    assert 左们 == {442: 0, 570: 0}


def test_前置时间用完_援军那格留到部队落地后再放(monkeypatch):
    任务, 上下文, _, _ = _闪电场景(0)
    上下文.当前兵栏清单 = [
        {"槽位": 序, "名称": "法术_闪电法术", "类别": "药水", "数量已确认": True, "数量": 1, "区域": (左, 493, 左 + 56, 594)}
        for 序, 左 in ((7, 442), (9, 570))
    ]
    放了 = []
    monkeypatch.setattr(任务, "_放一格闪电", lambda _上, 项, _秒: 放了.append(项["槽位"]) or 项.update(闪电放完=True) or True)
    assert 任务.执行已识别闪电法术(上下文, 最长秒数=0.0) is False and 放了 == [7]
    assert 任务.执行已识别闪电法术(上下文) is True and 放了 == [7, 9]

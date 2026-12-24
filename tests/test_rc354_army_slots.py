"""rc354：整套军队存进游戏的 8 格「已保存的配置」，换阵容点「使用」（12/23 两个号实机）。"""
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.军队配置 import 军队格 as 格
from 任务流程.军队配置 import 编辑军队 as 编
from 任务流程.军队配置 import 兵种资料, 阵容预设

图目录 = Path(__file__).parent / "fixtures" / "军队格"


class 全解锁:
    def __contains__(self, 号):
        return 号 is not None


def 图(名):
    return cv2.imdecode(np.fromfile(str(图目录 / f"{名}.jpg"), np.uint8), cv2.IMREAD_COLOR)


@pytest.fixture(scope="module")
def 任务():
    from 模块.检测.OCR识别器 import 安全OCR引擎

    引擎 = 安全OCR引擎()
    return NS(上下文=NS(获取OCR引擎=lambda: 引擎))


def 配置(名):
    方 = 阵容预设.预设映射[名]
    return {"兵种": dict(方.兵种权重), "法术": dict(方.法术个数), **({"攻城": {方.攻城: 1}} if 方.攻城 else {})}


def 计划(名, 营=300, 法=11, 攻=3, 解锁=None):
    方 = 阵容预设.预设映射[名]
    return 格.算计划(配置(名), {"兵种": (0, 营), "法术": (0, 法), "攻城": (0, 攻)}, 方.关键兵种,
                 解锁 or 全解锁(), 编.编辑军队任务._按个数分配)


# ---------------------------------------------------------------- 编号和链接
def test_每种兵法术攻城都查得到编号而且不重复():
    名们 = (*兵种资料.可选兵种名称, *兵种资料.可选法术名称, *兵种资料.攻城列表)
    号们 = [格.编号(名) for 名 in 名们]
    assert None not in 号们 and len(set(号们)) == len(名们)
    assert 格.编号("雷龙") == 4_000_059 and 格.编号("霸天巨人") == 4_000_029 and 格.编号("毒药法术") == 26_000_009


def test_链接就是真机上用过的格式():
    计 = 计划("闪电雷龙空军")
    assert 计 == {"兵种": {"雷龙": 6, "气球兵": 24}, "法术": {"闪电法术": 9, "狂暴法术": 1}, "攻城": {"攻城飞艇": 3}}
    援 = 格.配援兵(计, {"兵": (35, 40), "法术": (1, 2), "攻城": (1, 1)}, 全解锁())
    assert 援 == {"兵": {"雷龙": 1, "气球兵": 2, "攻城飞艇": 1}, "法术": {"狂暴法术": 1}}
    assert 格.拼链接(计, 援) == 格.链接头 + "i1x59-2x5-1x52d1x2u6x59-24x5-3x52s9x0-1x2"


def test_查不到编号就不拼链接():
    assert 格.拼链接({"兵种": {"没有这种兵": 1}, "法术": {}}) is None
    assert 格.拼链接({"兵种": {}}) is None


@pytest.mark.parametrize("名", [方.名称 for 方 in 阵容预设.预设列表 if 方.最高本 > 6])      # 低本没有法术，不走军队格
def test_每套预设都能放满并拼成链接(名):
    计 = 计划(名)
    assert 编.阵容占用(计["兵种"]) == 300 and 编.阵容占用(计["法术"]) == 11
    assert 格.链接样式.fullmatch(格.拼链接(计, 格.配援兵(计, {"兵": (0, 45), "法术": (0, 3), "攻城": (0, 1)}, 全解锁())))


def test_没解锁关键兵或放不满就走老办法():
    少 = {格.编号(名) for 名 in ("气球兵", "闪电法术", "狂暴法术")}
    assert 计划("闪电雷龙空军", 解锁=少) is None
    assert 计划("闪电雷龙空军", 营=7) is None


def test_没解锁攻城机器也照样换():
    有 = {格.编号(名) for 名 in ("雷龙", "气球兵", "闪电法术", "狂暴法术")}
    assert "攻城" not in 计划("闪电雷龙空军", 解锁=有)


def test_援兵跟主力走而且不带没解锁的():
    地 = 计划("根蔓骑士雪怪推进", 营=352)
    assert 地["兵种"] == {"根蔓骑士": 10, "大雪怪": 7, "女巫": 2, "弓箭手": 2}
    assert not 格.是空军(地["兵种"]) and 格.是空军(计划("飞龙气球狂暴")["兵种"])
    援 = 格.配援兵(地, {"兵": (0, 55), "法术": (0, 4), "攻城": (0, 2)}, 全解锁())
    assert 援["兵"] == {"大雪怪": 3, "弓箭手": 1, "攻城战车": 2} and 援["法术"] == {"狂暴法术": 1, "冰冻法术": 2}
    没雪怪 = {格.编号(名) for 名 in ("法师", "弓箭手")}
    assert 格.配援兵(地, {"兵": (0, 10), "法术": None, "攻城": None}, 没雪怪) == {"兵": {"法师": 2, "弓箭手": 2}, "法术": {}}
    assert 格.配援兵(地, {"兵": None}, 全解锁()) is None


# ---------------------------------------------------------------- 认画面（真机截图）
@pytest.mark.parametrize("名,存入,已保存,我的", [
    ("存入窗_有空格", True, False, False), ("存入窗_到底", True, False, False), ("存入窗_开头", True, False, False),
    ("存入窗_满格", True, False, False), ("编辑格_没英雄", False, False, False),
    ("已保存页_刚存好", False, True, False), ("已保存页_满格", False, True, False),
    ("我的军队_守护者地面", False, False, True),
])
def test_分得清三种页(任务, 名, 存入, 已保存, 我的):
    字们 = 格.读字(任务, 图(名), 格.页头)
    assert (格.是存入窗(字们), 格.是已保存页(字们), 格.在我的军队页(字们)) == (存入, 已保存, 我的)


def test_认得出格子和空格子(任务):
    def 号们(名, 按钮):
        原 = 图(名)
        一, 二 = (格.认格子(原, 读(任务, 原), 按钮) for 读 in (格.读格字, 格.读字))
        assert [项["号"] for 项 in 一] == [项["号"] for 项 in 二]
        assert all(abs(甲["点"][0] - 乙["点"][0]) <= 3 and abs(甲["点"][1] - 乙["点"][1]) <= 3 for 甲, 乙 in zip(一, 二))
        return [项["号"] for 项 in 一]

    assert 号们("存入窗_开头", "保存军队") == [1, 2]
    assert 号们("存入窗_到底", "保存军队") == [7, 0]          # 最下面那格是空的
    assert 号们("存入窗_满格", "保存军队") == [7, 8]
    assert 号们("已保存页_满格", "使用") == [7, 8] == 号们("已保存页_满格", "编辑")
    assert 5 in 号们("已保存页_刚存好", "使用")


def test_编辑的是不是那一格(任务):
    字们 = 格.读字(任务, 图("编辑格_没英雄"))
    assert 格.是编辑格页(字们, 7) and not 格.是编辑格页(字们, 8)
    assert not 格.是编辑格页(格.读字(任务, 图("已保存页_满格")), 7)
    assert 格.记英雄卡(图("编辑格_没英雄")) == [None] * 4


def test_名字没认出来的格子不当空格子(任务):
    原 = 图("存入窗_开头")
    字们 = [项 for 项 in 格.读字(任务, 原) if "配置" not in 项[0]]
    assert 格.认格子(原, 字们, "保存军队") == []                       # 里面有兵，不能盖


def test_确认窗只认使用配置那一种(任务):
    点 = 格.使用确认窗(格.读字(任务, 图("使用确认窗")))
    assert 点 and abs(点[0] - 486) < 8 and abs(点[1] - 390) < 8
    assert 格.使用确认窗([("移除法术？", 400, 180), ("确定", 486, 390)]) is None
    assert 格.使用确认窗([("使用该军队配置？", 400, 180), ("花费10宝石", 400, 250), ("确定", 486, 390)]) is None


def test_存到哪一格(任务):
    字们 = 格.读字(任务, 图("已保存页_刚存好"))
    assert 格.存到哪格(字们, 0, {3: "", 4: ""}) == 5
    没提示 = [项 for 项 in 字们 if "保存至" not in 项[0]]
    assert 格.存到哪格(没提示, 0, {3: "", 4: ""}) == 5
    assert 格.存到哪格(没提示, 5, {}) == 5                         # 盖掉旧格子：编号不变
    assert 格.存到哪格(格.读字(任务, 图("存入窗_开头")), 1, {}) == 0


# ---------------------------------------------------------------- 挑哪一格存
def test_挑格子的顺序():
    记 = {"4": {"分": 30, "时间": 2}, "5": {"分": 12, "时间": 9}}
    全 = {1: "军队配置1", 2: "军队配置2", 4: "导入的军队配置4", 5: "导入的军队配置5"}
    assert 格.挑一格(全, True, 记, 4) == 4                  # 同一套原来那格
    assert 格.挑一格(全, True, 记) == 0                     # 有空格先用空格
    assert 格.挑一格(全, False, 记) == 2                    # 再用不是程序存的
    assert 格.挑一格({**全, 8: "导入的军队配置8"}, False, 记) == 8
    assert 格.挑一格({4: 全[4], 5: 全[5]}, False, 记) == 5     # 最后换掉战绩最差的
    assert 格.挑一格({}, False, 记) is None


# ---------------------------------------------------------------- 英雄
def test_空英雄格和同一个英雄():
    地, 飞 = 格.记英雄卡(图("我的军队_守护者地面")), 格.记英雄卡(图("我的军队_守护者飞行"))
    assert all(地) and all(飞) and 格.记英雄卡(图("英雄全空")) == [None] * 4
    # 顺序从 蛮王·公爵·守护者·亡灵王子 变成 蛮王·守护者·亡灵王子·公爵
    像 = [[格.同一个英雄(甲, 乙) for 乙 in 飞] for 甲 in 地]
    assert 像 == [
        [True, False, False, False], [False, False, False, True],
        [False, False, False, False],          # 守护者从地面变飞行，不算一样
        [False, False, True, False],
    ]


def test_守护者地面和飞行分得清():
    assert 格.守护者模式(图("我的军队_守护者地面")) == (2, "地面")
    assert 格.守护者模式(图("我的军队_守护者飞行")) == (1, "飞行")
    assert 格.守护者模式(图("英雄全空")) is None


def _假任务(图们, 日志=None):
    """截图按顺序给，最后一张一直用；记下点了哪里。"""
    点了, 排 = [], list(图们)
    任 = NS(
        _截图=lambda: 排.pop(0) if len(排) > 1 else 排[0], _已请求停止=lambda: False,
        _选择窗偏移=lambda 窗, 标题: 0,
        上下文=NS(点击=lambda x, y, **k: 点了.append((x, y)) or True, 脚本延时=lambda 毫秒: None,
               置脚本状态=lambda 文, *a: (日志 if 日志 is not None else []).append(文)),
    )
    return 任, 点了


def test_升级中的王不算能上场(monkeypatch):
    地 = 图("我的军队_守护者地面")
    monkeypatch.setattr(格.出战英雄, "灰英雄格", lambda 图: [1])
    assert [bool(卡) for 卡 in 格.能上场的卡(地)] == [True, False, True, True]


def test_空军把守护者改成飞行(monkeypatch):
    地, 飞 = 图("我的军队_守护者地面"), 图("我的军队_守护者飞行")
    任, 点了 = _假任务([地, 地, 飞])
    monkeypatch.setattr(格, "_打着绿勾", lambda 图, x: x == 347)
    monkeypatch.setattr(格.出战英雄, "可选英雄", lambda 图, 偏: [(284, 302), (409, 302)])
    monkeypatch.setattr(格, "守护者模式", lambda 图: (2, "地面") if 图 is 地 else (2, "飞行"))
    assert 格.调守护者(任, True) is True
    assert 点了 == [(216, 300), (409, 302), 编.关闭按钮]          # 只点右边挨着的「飞行」
    任, 点了 = _假任务([地])
    assert 格.调守护者(任, False) is False and 点了 == []          # 地面军本来就对，不用动


# ---------------------------------------------------------------- 整个流程
@pytest.fixture
def 台(monkeypatch):
    """假的军队页：记下做了哪几步，记录存在字典里。"""
    步, 存 = [], {}
    from 模块 import 账号档案
    from 模块.学习 import 配兵探索

    monkeypatch.setattr(账号档案, "读取最新", lambda *a: NS(某类=lambda 类, 界="主世界": []))
    monkeypatch.setattr(配兵探索, "生效的超级兵", lambda 库: set())
    monkeypatch.setattr(配兵探索, "候选主世界阵容", lambda 档, 超=(): list(任.候选))
    monkeypatch.setattr(格, "_阵容统计", lambda 库: 任.统计)
    monkeypatch.setattr(格, "_评分", lambda 统计, 名: float(统计.get(名, 0)))
    monkeypatch.setattr(格, "_解锁了", lambda 档, 超=(): 全解锁())
    monkeypatch.setattr(格.日常公共, "读取任务记录", lambda 库, 键: 存.get(键, {}))
    monkeypatch.setattr(格.日常公共, "写入任务记录", lambda 库, 键, 值: 存.__setitem__(键, 值))
    monkeypatch.setattr(格, "能上场的卡", lambda 图: [None] * 4)
    monkeypatch.setattr(格, "_援兵容量", lambda 任: {"兵": (0, 40), "法术": (0, 2), "攻城": (0, 1)})
    monkeypatch.setattr(格, "_换页签", lambda 任, 已保存: 步.append("页签") or True)
    monkeypatch.setattr(格, "_等", lambda 任, 条件, 秒=5: (None, []))
    monkeypatch.setattr(格, "_使用", lambda 任, 号: 步.append(f"使用{号}") or 任.能用)
    monkeypatch.setattr(格, "_打开链接", lambda 任, 链: 步.append("链接") or True)
    monkeypatch.setattr(格, "_存进窗里", lambda 任, 记, 同套=0: 步.append("存") or 同套 or 任.下一格)
    monkeypatch.setattr(格, "_打开编辑", lambda 任, 号: 步.append(f"编辑{号}") or True)
    monkeypatch.setattr(格, "_点", lambda 任, 点, 等=900: 步.append("返回") or True)
    monkeypatch.setattr(格, "_英雄人数", lambda 任: (任.英雄, 4))
    monkeypatch.setattr(格, "灰的王", lambda 任: 任.灰)
    monkeypatch.setattr(格, "补回英雄", lambda 任, 原: 步.append("补英雄") or (4, 4))
    monkeypatch.setattr(格, "调守护者", lambda 任, 空: False)
    monkeypatch.setattr(格, "核对", lambda 任, 计: {"配置": {}, "人口": [300, 300], "分区容量": {}} if 任.对得上 else None)
    monkeypatch.setattr(格, "_回到我的军队", lambda 任: 步.append("收拾") or True)
    任 = NS(
        能用=True, 对得上=True, 英雄=4, 灰=0, 下一格=4, 候选=[], 统计={},
        _截图=lambda: None, _按个数分配=编.编辑军队任务._按个数分配,
        _读取人口=lambda 区: {"兵种": (0, 300), "法术": (0, 11), "攻城": (0, 3)}[区],
        _打开编辑页=lambda: 步.append("开") or True, _退出到主世界=lambda: 步.append("关"), _结束编辑状态=lambda: None,
        上下文=NS(数据库=object(), 设备=NS(打开军队链接=lambda 链: None),
               设置=NS(阵容预设="闪电雷龙空军", 是否自动配置军队=True),
               置脚本状态=lambda *a: None, 脚本延时=lambda 毫秒: None),
    )
    monkeypatch.setattr(编, "编辑军队任务", lambda 上下文: 任)
    return NS(任=任, 步=步, 存=存)


def 换(台):
    方 = 阵容预设.预设映射["闪电雷龙空军"]
    return 格.换上(台.任, 配置("闪电雷龙空军"), 方.关键兵种)


def test_第一次先存好再用_以后只点使用(台):
    assert 换(台)["人口"] == [300, 300]
    assert 台.步 == ["链接", "存", "编辑4", "补英雄", "返回", "使用4"]
    assert 格.读记录(None)["4"]["阵容"] == "闪电雷龙空军"
    台.步.clear()
    assert 换(台) and 台.步 == ["页签", "使用4"]


def test_存的时候有王在升级_用的时候补上空位(台):
    换(台)
    台.步.clear()
    台.任.英雄 = 3
    assert 换(台) and 台.步 == ["页签", "使用4", "补英雄"]


def test_格子里存的王去升级了_换成能上场的(台):
    """12/24 02:42：第 4 格的大守护者在升级，数起来还是 4/4，刚升好的女皇没上场。"""
    换(台)
    台.步.clear()
    台.任.灰, 台.任.上下文._上次补英雄没得换, 台.任.上下文._上次补英雄时间 = 1, True, 9e9
    assert 换(台) and 台.步 == ["页签", "使用4", "补英雄"]
    assert 台.任.上下文._上次补英雄没得换 is False and 台.任.上下文._上次补英雄时间 == 0.0      # 换了一套，补位不用再等两小时


def test_补英雄_灰的换掉_亮的不碰(monkeypatch):
    卡 = lambda 名: {"名": 名}  # noqa: E731
    现 = [卡("守护者"), 卡("蛮王"), 卡("亡灵王子"), 卡("公爵")]
    任, 点了 = _假任务([None])
    换上去 = lambda: any(点 == (347, 302) for 点 in 点了)  # noqa: E731
    monkeypatch.setattr(格, "记英雄卡", lambda 图: [卡("女皇") if 换上去() else 现[0], *现[1:]])
    monkeypatch.setattr(格, "同一个英雄", lambda 甲, 乙: bool(甲 and 乙) and 甲["名"] == 乙["名"])
    monkeypatch.setattr(格.出战英雄, "灰英雄格", lambda 图: [] if 换上去() else [0])
    monkeypatch.setattr(格.出战英雄, "可选英雄", lambda 图, 偏: [] if 换上去() else [(347, 302)])
    monkeypatch.setattr(格, "_英雄人数", lambda 任: (4, 4))
    assert 格.补回英雄(任, [None, 卡("蛮王"), 卡("女皇"), None]) == (4, 2)
    assert 点了 == [(格.出战英雄.英雄卡x[0], 300), (347, 302), 编.关闭按钮]


def test_军营变大以后重新存同一格(台):
    换(台)
    台.步.clear()
    台.任._读取人口 = lambda 区: {"兵种": (0, 320), "法术": (0, 11), "攻城": (0, 3)}[区]
    台.任.下一格 = 9                     # 不该另外找一格
    assert 换(台) and 台.步 == ["链接", "存", "编辑4", "补英雄", "返回", "使用4"]
    assert set(格.读记录(None)) == {"4"}


def test_核对不过的半成品不留记录_退回一个个点(台):
    台.任.对得上 = False
    assert 换(台) is None and 台.步[-1] == "收拾" and "使用4" not in 台.步
    assert 格.读记录(None) == {}
    assert 换(台) is None
    台.步.clear()
    assert 换(台) is None and 台.步 == []          # 两次不成，这次运行不再试


def test_存着的用不了就重新存一次(台):
    换(台)
    台.步.clear()
    台.任.能用 = False
    assert 换(台) is None
    assert 台.步 == ["页签", "使用4", "收拾", "链接", "存", "编辑4", "补英雄", "返回", "使用4", "收拾"]


def test_页面乱了就告诉上层别动(台, monkeypatch):
    台.任.对得上 = False
    monkeypatch.setattr(格, "_回到我的军队", lambda 任: False)
    assert 换(台) == {}


def test_设备打不开链接就走老办法(台):
    台.任.上下文.设备 = NS()
    assert 换(台) is None and 台.步 == []


# ---------------------------------------------------------------- 空闲时存满 8 格
def test_空闲按战绩一套套存_不动现在的军队(台):
    台.任.候选 = ["飞龙气球狂暴", "闪电雷龙空军", "巨人法师地面"]
    台.任.统计 = {"闪电雷龙空军": 38, "飞龙气球狂暴": 20}
    台.存["army_slots"] = {"下次检查时间": 1}
    for 号, 名 in ((4, "闪电雷龙空军"), (5, "飞龙气球狂暴"), (6, "巨人法师地面")):
        台.任.下一格 = 号
        assert 格.空闲存一套(台.任.上下文) is True
        assert 格.读记录(None)[str(号)]["阵容"] == 名
    assert not any(步.startswith("使用") for 步 in 台.步) and 台.步[-1] == "关"
    台.步.clear()
    assert 格.空闲存一套(台.任.上下文) and 台.步 == [] and "都存好了" in 台.存["army_slots"]["上次"]


def test_存不成的隔天再试_先存别的(台):
    台.任.候选, 台.任.统计 = ["飞龙气球狂暴", "闪电雷龙空军"], {"闪电雷龙空军": 38}
    台.任.对得上 = False
    assert 格.空闲存一套(台.任.上下文) is False
    台.任.对得上 = True
    assert 格.空闲存一套(台.任.上下文) and 格.读记录(None)["4"]["阵容"] == "飞龙气球狂暴"


def test_八格满了只换明显更好的(台):
    名们 = [方.名称 for 方 in 阵容预设.预设列表][:9]
    台.存["army_slots"] = {"格": {
        str(序 + 1): {"签名": 编.配置签名(配置(名)), "阵容": 名} for 序, 名 in enumerate(名们[:8])}}
    台.任.统计 = {名: 30 for 名 in 名们[:8]}
    台.任.统计[名们[8]] = 33
    assert 格.该存哪套(None, 名们) == ("", "")
    台.任.统计[名们[8]] = 36
    assert 格.该存哪套(None, 名们)[0] == 名们[8]


def test_同一套只留一格(台):
    格._记一格(None, 4, {"签名": "甲"})
    格._记一格(None, 5, {"签名": "乙"})
    格._记一格(None, 6, {"签名": "乙"})
    assert set(格.读记录(None)) == {"4", "6"}


def test_每日例行里有这一项():
    from 任务流程.日常 import 每日领取
    import inspect

    assert '"army_slots", "军队存格子"' in inspect.getsource(每日领取.顺手做一遍)


# ---------------------------------------------------------------- 核对和设备
def test_核对容量不对或认出来的个数不对都不算():
    计 = {"兵种": {"雷龙": 6, "气球兵": 24}, "法术": {"闪电法术": 11}, "攻城": {"攻城飞艇": 1}}
    容 = {"兵种": (300, 300), "法术": (11, 11), "攻城": (1, 3)}
    任 = NS(上下文=NS(置脚本状态=lambda *a: None), _读取人口=lambda 区: 容[区], _读取分区阵容=lambda 区: (None, "没认全"))
    assert 格.核对(任, 计)["人口"] == [300, 300]
    任._读取分区阵容 = lambda 区: ({"单位": {"雷龙": 10}}, "") if 区 == "兵种" else (None, "")
    assert 格.核对(任, 计) is None
    任._读取分区阵容 = lambda 区: (None, "")
    容["法术"] = (10, 11)
    assert 格.核对(任, 计) is None


def test_设备只肯打开军队分享链接():
    from 模块.ADB设备操作类 import ADB设备操作类, ADB错误

    发 = []
    机 = NS(_验证目标=lambda: None, _验证输入前台=lambda: None, _目标包名="com.supercell.clashofclans",
          执行=lambda 参数, timeout=0: 发.append(参数))
    开 = ADB设备操作类.打开军队链接
    链 = 格.拼链接(计划("飞龙气球狂暴"))
    开(机, 链)
    assert 发 == [["shell", f"am start -a android.intent.action.VIEW -d '{链}' com.supercell.clashofclans"]]
    for 坏 in ("https://example.com", 链 + "'; rm -rf /", 链.replace("CopyArmy", "OpenShop"), ""):
        with pytest.raises(ADB错误):
            开(机, 坏)
    机._目标包名 = "com.tencent.tmgp.supercell.clashofclans"
    with pytest.raises(ADB错误):
        开(机, 链)
    assert len(发) == 1

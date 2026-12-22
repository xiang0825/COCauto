"""rc353：分主号、副号。主号有活一定先做主号；没活可派才去副号，派完就回来。"""
import time

import pytest

from 应用.多账号概览 import 账号卡
from 应用.总览数据 import 升级项, 资源格
from 数据库.任务数据库 import 玩家设置
from 模块 import 多账号隔离 as 隔, 换号参谋 as 参, 轮流换号

时 = 3600.0


@pytest.fixture
def 根(tmp_path, monkeypatch):
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    隔.重置内存状态()
    隔.清断线()
    yield tmp_path
    隔.重置内存状态()
    隔.清断线()


def _势(本, 当前, 主号, 闲=0, 研空=False, 下个=3 * 时, 仓=0.5, 没看=0.0, 没看过=False):
    return {"本": 本, "主号": 主号, "没看过": 没看过, "闲工人": 闲, "工人总数": 5, "下个工人": 下个, "研究空": 研空, "研究还要": 9 * 时,
            "夜世界在忙": 0, "仓": {"金币": 仓, "圣水": 仓}, "多久没看": 没看}


def _在主(副=None, **主的):
    return [_势(19, True, True, **主的), _势(16, False, False, **{"没看": 1.2 * 时, **(副 or {})})]


def _在副(主=None, **副的):
    return [_势(16, True, False, **副的), _势(19, False, True, **{"没看": 时 / 2, **(主 or {})})]


def test_主号有活_不管副号多空都先做主号():
    assert 参.规则挑(_在主({"闲": 5, "研空": True}, 闲=1))["去"] == 0
    选 = 参.规则挑(_在副({"闲": 1}, 闲=4, 研空=True))
    assert 选["去"] == 1 and "主号有 1 个工人闲着" in 选["原因"]


def test_主号没活_副号有活就去_派完就回():
    assert 参.规则挑(_在主({"闲": 1}))["去"] == 1
    assert 参.规则挑(_在主())["去"] == 0                              # 副号也没事：留在主号打资源
    assert 参.规则挑(_在副(闲=1))["去"] == 0                          # 副号还没派完
    选 = 参.规则挑(_在副())
    assert 选["去"] == 1 and "副号没有活可派" in 选["原因"]
    assert 参.规则挑(_在主({"没看": 5 * 时}))["去"] == 1               # 副号太久没看
    assert 参.规则挑(_在主({"仓": 0.2}, 仓=1.0))["去"] == 1           # 主号仓库满了，副号还能装


def test_AI答得跟主号优先反着_不听():
    assert 参.解析({"去哪": "乙", "原因": "副号工人多"}, _在主({"闲": 5}, 闲=1)) is None
    assert 参.解析({"去哪": "甲", "原因": "留下"}, _在主({"闲": 1})) is None
    assert 参.解析({"去哪": "甲", "原因": "留下"}, _在副({"研空": True}, 闲=2)) is None
    assert 参.解析({"去哪": "乙", "原因": "回主号"}, _在副(闲=1))["去"] == 1      # 副号那个工人派不出去，早点回主号也行
    assert 参.解析({"去哪": "甲", "原因": "留下"}, _在主({"没看": 5 * 时}))["去"] == 0


def test_去哪没得选时_原因用算出来的_先做听AI(monkeypatch):
    from 模块 import 灵活参谋

    现在 = time.time()
    忙 = [升级项("飞龙", "主世界", "实验室", 现在 + 9 * 时, 现在)]
    仓 = [资源格("主世界", 名, 5, 10) for 名 in ("金币", "圣水")]
    卡们 = [账号卡("主", "名甲", "", 19, True, "大号", True, 现在, 0.0, (0, 6), 0, 仓, 忙, True),
          账号卡("副", "名乙", "", 16, False, "大号", True, 现在 - 时, 0.0, (0, 5), 0, 仓, 忙)]
    monkeypatch.setattr(灵活参谋, "_问模型", lambda *_: ({"去哪": "甲", "原因": "主号有三个工人闲着", "先做": "夜世界"}, "小模型"))
    建 = 参.想(玩家设置(), 卡们, 时, 现在=现在)
    assert not 建["换"] and 建["先做"] == "夜世界" and 建["来源"] == "主号优先" and 建["原因"] == "主号这边继续做，副号没什么事"
    assert "先去夜世界" in 参.说法(建, "")


def test_不分主副时照旧比谁事多():
    势们 = [{**势, "主号": False} for 势 in _在主({"闲": 2})]
    assert 参.能去哪些(势们) is None and 参.规则挑(势们)["去"] == 1
    assert "主号" not in "".join(参.出题(势们, 时))


def test_题目写明主号副号和规矩():
    系统词, 题 = 参.出题(_在副({"闲": 1}), 时)
    assert "主号最优先" in 系统词 and "甲号（副号，16 本，现在就在这个号" in 题 and "乙号（主号，19 本，另一个号）：【有活没派】" in 题


def test_主号的活_说得出是什么事():
    assert 参.主号的活(_势(19, False, True)) == ""
    assert "工人闲着" in 参.主号的活(_势(19, False, True, 闲=2)) and "实验室" in 参.主号的活(_势(19, False, True, 研空=True))
    assert "空出来" in 参.主号的活(_势(19, False, True, 下个=300)) and "没看" in 参.主号的活(_势(19, False, True, 没看=6 * 时))


# ------------------------------------------------------------ 什么时候动身
def _槽(键, 当前=False, 到=0.0, 主号=False, **其他):
    return {"槽键": 键, "显示名": 键, "标签": "", "大本营": 0, "当前": 当前, "更新时间": 0.0, "到达时间": 到, "角色": "", "轮流": True,
            "让开到": 0.0, "主号": 主号, **其他}


def _换(在主号, 待了, 时机="AI 看情况", 态=None, 主=None, **他):
    现在 = time.time()
    设 = 玩家设置(轮流托管多个账号=True, 换号时机=时机)
    槽们 = [_槽("主", 在主号, 现在 - 待了, True, **(主 or {})), _槽("副", not 在主号, 现在 - 待了)]
    定 = 轮流换号.该换到(槽们, 设, 态 or {}, 现在=现在, **他)
    return 定 and (定[0]["槽键"], 定[1])


def _忙(闲=0):
    return {"工人状态": {"工人总数": 6, "空闲工人": 闲, "实验室空闲": 0, "更新时间": time.time() - 60}}


@pytest.mark.parametrize("时机", ["AI 看情况", "工人和实验室都忙", "仓库也满了", "到时间就换"])
def test_人在副号_主号一有活就回去(时机):
    去, 因 = _换(False, 21 * 60, 时机, 主号有活="有 2 个工人闲着")
    assert 去 == "主" and "主号有 2 个工人闲着" in 因
    assert _换(False, 10 * 60, 时机, 主号有活="有 2 个工人闲着") is None           # 刚到，先把副号的活派了


def test_副号手上有排位_多等半小时_最多待一小时():
    assert _换(False, 40 * 60, 主号有活="实验室空着", 有事="排位还没打完") is None
    assert _换(False, 51 * 60, 主号有活="实验室空着", 有事="排位还没打完")[0] == "主"
    assert _换(False, 50 * 60) is None and _换(False, 61 * 60) == ("主", "副号待够了，回主号")


def test_主号还有活_待满四小时也不急着走():
    assert _换(True, 5 * 时, 态=_忙(闲=2)) is None and _换(True, 8.1 * 时, 态=_忙(闲=2))[0] == "副"
    assert _换(True, 4.1 * 时, 态=_忙())[0] == "副"


def test_主号在别的设备上玩_不硬挤回去():
    assert _换(False, 5 * 时, 主={"让开到": time.time() + 时}, 主号有活="实验室空着") is None


def test_三个号时先回主号():
    现在 = time.time()
    槽们 = [_槽("副1", True), {**_槽("副2"), "更新时间": 1.0}, {**_槽("主", 主号=True), "更新时间": 现在}]
    assert 轮流换号.轮到谁(槽们, 现在)["槽键"] == "主"


# ------------------------------------------------------------ 哪个是主号
def _存(本们, **顶):
    隔.保存索引({"版本": 1, "当前槽键": next(iter(本们)), "槽位表": {键: {"显示名": 键, "大本营": 本} for 键, 本 in 本们.items()}, **顶})


def test_本数最高的默认是主号_选过的算数(根):
    _存({"default": 16, "acc_b": 19})
    主 = lambda: [槽["槽键"] for 槽 in 隔.列出全部账号槽() if 槽["主号"]]
    assert 主() == ["acc_b"]
    assert 隔.设为主号("default") and 主() == ["default"]
    assert not 隔.设为主号("没有这个") and 主() == ["default"]
    _存({"default": 16})
    assert 主() == []                                               # 只有一个号，不分
    _存({"default": 16, "acc_b": 16})
    assert 主() == []                                               # 一样高，没选过就不分
    _存({"default": 16, "acc_b": 19}, 主号="删掉了的")
    assert 主() == ["acc_b"]


def test_账号卡带着主号_局势认得(根):
    from 应用 import 多账号概览

    _存({"default": 16, "acc_b": 19})
    卡们 = 多账号概览.全部账号({}, "大号", time.time())
    assert {卡.大本营: 卡.主号 for 卡 in 卡们} == {16: False, 19: True}
    现在 = time.time()
    卡 = 账号卡("acc_b", "名", "", 19, False, "大号", True, 现在, 0.0, (1, 6), None, [资源格("主世界", "金币", 5, 10)],
              [升级项("飞龙", "主世界", "实验室", 现在 + 时, 现在)], True)
    assert 参.主号的活(参.局势(卡, 现在)) == "有 1 个工人闲着"


def test_主循环_人在副号时看得到主号空了工人(根, monkeypatch):
    from types import SimpleNamespace as NS

    from 应用 import 多账号概览
    from 线程.自动化机器人 import 自动化机器人

    现在 = time.time()
    _存({"default": 16, "acc_b": 19})
    隔.补到达时间(现在 - 时)
    主卡 = 账号卡("acc_b", "名", "", 19, False, "大号", True, 现在, 0.0, (2, 6), None, [],
               [升级项("飞龙", "主世界", "实验室", 现在 + 时, 现在)], True)
    monkeypatch.setattr(多账号概览, "全部账号", lambda *_: [主卡])
    机 = 自动化机器人.__new__(自动化机器人)
    monkeypatch.setattr(自动化机器人, "设置", 玩家设置(轮流托管多个账号=True, 留一个工人刷墙=False))
    机.数据库 = NS(获取最新完整状态=lambda *_: NS(状态数据={}))
    monkeypatch.setattr(自动化机器人, "_换号前手上的事", lambda *_: "")
    目标, 因 = 机._要换去()
    assert 目标["槽键"] == "acc_b" and "主号有 2 个工人闲着" in 因


def test_设置页选主号_总览写明主副(根):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from 应用 import 多账号概览
    from 界面 import 账号卡片

    _存({"default": 16, "acc_b": 19})
    表 = 账号卡片.账号权限表()
    表.载入("大号")
    选中 = lambda: [槽["槽键"] for 槽, 行 in zip(表._槽们, 表.行们) if 行[1].isChecked()]
    assert 选中() == ["acc_b"]
    序 = next(序 for 序, 槽 in enumerate(表._槽们) if 槽["槽键"] == "default")
    表.行们[序][1].click()
    assert 选中() == ["default"] and [槽["槽键"] for 槽 in 隔.列出全部账号槽() if 槽["主号"]] == ["default"]
    总 = 账号卡片.我的账号(lambda: None)
    总.写(多账号概览.全部账号({}, "大号", time.time()), 轮流=True, 想换到=None, 运行中=True)
    assert sorted(块.本.text() for 块 in 总.块们) == ["16 本 · 主号", "19 本 · 副号"]
    表.deleteLater()
    总.deleteLater()
    app.processEvents()

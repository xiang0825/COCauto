"""rc383：长期记忆——同样情况下去过几趟、白跑几趟一直记着，大脑排先后时看得到；没得做的事不参加排名。"""
import time
from types import SimpleNamespace as NS

import pytest

from tests.test_rc381_watchdog_and_chat import _机, 库  # noqa: F401
from 模块 import 多账号隔离, 大脑, 空跑看守
from 线程.自动化机器人 import 自动化机器人

天 = 86400.0
现 = time.mktime((2026, 12, 24, 12, 0, 0, 0, 0, -1))
上限 = {"金币": 100, "圣水": 100}
夜满 = {"夜世界资源": {"金币": 99, "圣水": 99, "储罐参考上限": 上限}, "夜世界工人状态": {"空闲": 0}}
夜空 = {"夜世界资源": {"金币": 10, "圣水": 10, "储罐参考上限": 上限}, "夜世界工人状态": {"空闲": 0}}


def test_同样情况去过几趟白跑几趟_换了情况不算在一起(库):
    for 序 in range(4):
        空跑看守.记一趟(库, "night_resource", 60, 序 == 0, 夜满, 现在=现 + 序 * 3600)
    空跑看守.记一趟(库, "night_resource", 900, True, 夜空, 现在=现 + 5 * 3600)
    后 = 现 + 10 * 天                                                    # 过了十天也还记得
    assert 空跑看守.记得(库, 夜满, 后) == {"night_resource": (4, 3)}
    assert 空跑看守.记得(库, 夜空, 后) == {} == 空跑看守.记得(库, {}, 后)      # 才去过一趟，不下结论
    assert 空跑看守.记得的话(库, 后) == ["夜世界满着、大师都忙时去夜世界，4 趟有 3 趟白跑"]
    assert 空跑看守.记得(库, 夜满, 现 + (空跑看守.记得几天 + 1) * 天) == {}


def test_旧账慢慢让位给新的(库):
    for 序 in range(12):
        空跑看守.记一趟(库, "night_resource", 60, False, 夜满, 现在=现 + 序)
    for 序 in range(6):
        空跑看守.记一趟(库, "night_resource", 600, True, 夜满, 现在=现 + 100 + 序)
    趟, 白 = 空跑看守.记得(库, 夜满, 现 + 200)["night_resource"]
    assert 趟 == 12 and 白 == 6 and not 空跑看守.记得的话(库, 现 + 200)      # 十八趟里白跑十二趟，可最近六趟都成了


def test_照出门时的情况记_不是回来以后的(库):
    机 = _机(库)
    for 键, 值 in 夜空.items():
        库.更新状态(键, 值)
    for _ in range(3):
        这趟 = (机._开始一趟()[0], time.monotonic() - 300)
        机._结一趟(机.ctx, "night_resource", 这趟, 成=False)
    for 键, 值 in 夜满.items():                                         # 打满了才回来
        库.更新状态(键, 值)
    assert 空跑看守.记得(库, 夜空) == {"night_resource": (3, 3)} and 空跑看守.记得(库, 夜满) == {}


@pytest.mark.parametrize("坏", [None, "x", [1], {"110": "坏"}, {"110": [1, 2]}, {"110": [5, 5, 5, None]}, {"110": [5, -5, 5, 现]}])
def test_记录坏了不出错(库, 坏):
    from 模块.公共 import 日常公共

    日常公共.写入任务记录(库, 空跑看守.记录键, {"night_resource": {"记得": 坏}})
    assert 空跑看守.记得(库, 夜满, 现) == {} and 空跑看守.记得的话(库, 现) == []
    空跑看守.记一趟(库, "night_resource", 60, False, 夜满, 现在=现)


def _贴(键, 记得, **料):
    事, = 大脑.列事([键], {"仓": {"金币": 0.4, "圣水": 0.6}, "夜仓": {"金币": 0.5, "圣水": 0.5}, "闲大师": 0, "记得": 记得, **料})
    return 事["贴"], 事["话"]


def test_大脑看得到老账_只把不要紧的往后放():
    贴, 话 = _贴("night_resource", {"night_resource": (5, 4)})
    assert 贴 == "常白跑" and "以前这种情况去了 5 趟，4 趟一件没干成" in 话
    assert _贴("night_resource", {"night_resource": (5, 1)})[0] == "平常" == _贴("night_resource", {})[0]
    assert _贴("night_resource", {"night_resource": (5, 4)}, 闲大师=1)[0] == "大师闲着"          # 要紧的还是要紧，只提醒一句
    assert _贴("main_resource", {"main_resource": (5, 5)}, 仓={"金币": 1, "圣水": 1})[0] == "白打"   # 白打的照旧不列给它选
    局 = {"事": 大脑.列事(["main_resource", "night_resource"], {"夜仓": {"金币": 0.5, "圣水": 0.5}, "记得": {"night_resource": (5, 4)}})}
    assert "平常＞常白跑。" in 大脑.题_先做(局)[0]
    assert "常白跑" not in 大脑.题_先做({"事": 大脑.列事(["main_resource"], {})})[0]


@pytest.mark.parametrize("交代, 先, 话", [([], "main_resource", "夜世界打资源老是白跑，往后放"), (["今晚先冲夜世界"], "night_resource", "照你交代的")])
def test_老是白跑的_模型选了也往后放_玩家交代的除外(交代, 先, 话):
    料 = {"仓": {"金币": 0.4, "圣水": 0.6}, "夜仓": {"金币": 0.5, "圣水": 0.5}, "记得": {"night_resource": (5, 4)}}
    局 = {"事": 大脑.列事(["night_resource", "main_resource"], 料), "交代": 交代, "料": 料}
    排 = 大脑.排先后([0.7, 0.3], 局)                      # 12/24 考题：小模型看得到「常白跑」，照样选它
    assert 排["顺序"][0] == 先 and len(排["顺序"]) == 2 and 话 in 大脑.理由(排, 局)
    全白跑 = {"事": [事 for 事 in 局["事"] if 事["贴"] == "常白跑"]}
    assert "没有更该做的事" in 大脑.理由(大脑.排先后([1.0], 全白跑), 全白跑)


def test_没得做的不算规则想先做的(monkeypatch):
    人, 话, 记 = object.__new__(自动化机器人), [], []
    monkeypatch.setattr(自动化机器人, "设置", property(lambda 自: NS(是否启用本地模型辅助=True, 本地模型托管参谋=True)), raising=False)
    monkeypatch.setattr(多账号隔离, "读取索引", lambda *a: {"当前槽键": "槽"})
    monkeypatch.setattr(大脑, "记账", lambda *a: 记.append(a[2]))
    人.数据库, 上下文 = None, NS(置脚本状态=话.append)
    大脑.重置()
    大脑._想好["槽"] = {"时间": time.time(), "顺序": ["main_resource"], "先放着": [], "专抢": "", "打几场": 2, "理由": "练打法", "现状": {"时间": 1.0}}
    try:
        assert 人._照大脑排(上下文, ["ranked_battle", "main_resource"]) == ["main_resource", "ranked_battle"]
    finally:
        大脑.重置()
    assert "照规则" not in 话[0] and 记 == [["main_resource"]]      # 12/24：打完的排位天天被记成「跟规则不一样」


def test_学到了什么里也说得出来(monkeypatch):
    from 应用 import AI管家

    monkeypatch.setattr(空跑看守, "记得的话", lambda *a: ["夜世界满着、大师都忙时去夜世界，5 趟有 4 趟白跑"])
    assert "老是白跑的" in "".join(AI管家.学到的几行({}, 现, object())) and "白跑" not in "".join(AI管家.学到的几行({}, 现))

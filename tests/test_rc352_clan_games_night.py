"""rc352：部落竞赛也接夜世界任务；接到就去夜世界打几场，回来马上看进度。"""
import threading
import time
from types import SimpleNamespace as NS

import pytest

from 任务流程.活动 import 部落竞赛 as 竞
from 数据库.任务数据库 import 玩家设置, 部落竞赛没夜世界时的全选
from 线程 import 自动化机器人 as 机

配置 = 竞.加载配置()


@pytest.mark.parametrize("文本", [
    "在建筑大师基地战斗中摧毁8个双管加农炮", "在建筑大师基地对战中获得12颗星",
    "在建筑大师基地对战中赢得3场胜利", "在建筑大师基地战斗中摧毁5座建筑大师大本营",
])
def test_夜世界打仗的任务认得(文本):
    assert 竞.识别任务类型(文本, 配置) == 竞.夜世界任务类型


@pytest.mark.parametrize("文本", [
    "在建筑大师基地战斗中摧毁60段城墙", "使用钟楼加速1次", "在建筑大师基地升级1座建筑",
    "在多人对战中摧毁8个加农炮", "在建筑大师基地战斗中共获取800000圣水。",      # 抢资源要打太多场
])
def test_城墙_钟楼_升级和主世界的都不当成夜世界任务(文本):
    assert 竞.识别任务类型(文本, 配置) != 竞.夜世界任务类型


def test_夜世界任务不按主世界场次复查(monkeypatch):
    monkeypatch.setattr(竞.部落竞赛任务, "配置", 配置)
    任务 = object.__new__(竞.部落竞赛任务)
    记录 = {"当前任务": "夜世界任务（600分）", "当前任务类型": 竞.夜世界任务类型, "进攻计数": 5}
    assert 任务._计划进攻复查(记录, "已接任务") is None


def test_以前全选的自动带上_自己挑过的不动():
    assert 竞.夜世界任务类型 in 玩家设置(部落竞赛任务白名单=list(部落竞赛没夜世界时的全选)).部落竞赛任务白名单
    assert 玩家设置(部落竞赛任务白名单=["掠夺金币"]).部落竞赛任务白名单 == ["掠夺金币"]


class 场景:
    def __init__(self, monkeypatch, 几场做完=3, 找得到船=True, 打得成=True):
        self.记录 = {"当前任务类型": 竞.夜世界任务类型, "结果": "已接任务", "当前任务时间": 100.0, "当前任务文本": "摧毁8个双管加农炮"}
        self.打了, self.看了, self.话 = 0, 0, []
        外 = self

        class 假竞赛:
            def __init__(self, *_, **__): pass
            def _读状态(self): return dict(外.记录)
            def _写状态(self, 记录): 外.记录 = dict(记录)

        def 打(_):
            外.打了 += 1
            return 打得成

        def 看(_自, _上下文, **__):
            外.看了 += 1
            assert 外.记录["下次检查时间"] == 0
            外.记录["结果"] = "已有任务"
            if 外.打了 >= 几场做完:
                外.记录.update(当前任务类型="掠夺金币", 当前任务时间=200.0)
            return True

        人 = self.人 = object.__new__(机.自动化机器人)
        人.停止事件 = threading.Event()
        monkeypatch.setattr(竞, "部落竞赛任务", 假竞赛)
        monkeypatch.setattr("任务流程.夜世界.夜世界打鱼.夜世界打鱼任务", lambda _: NS(执行=lambda: 打(_)))
        monkeypatch.setattr(机, "到夜世界任务", lambda _: NS(执行=lambda: 找得到船))
        for 名, 值 in (("_有人点了换号", lambda _: False), ("_断线时恢复游戏连接", lambda *_: True),
                      ("_执行部落竞赛计划", 看)):
            monkeypatch.setattr(机.自动化机器人, 名, 值)
        monkeypatch.setattr(机.自动化机器人, "_连续确认夜世界主页", staticmethod(lambda *_: True))
        self.上下文 = NS(数据库=object(), 置脚本状态=self.话.append, 页面恢复失败=False, _待命恢复世界="主世界")

    def 跑(self):
        return self.人._打竞赛夜世界任务(self.上下文, None)


def test_打三场回来看_做完就不再去(monkeypatch):
    场 = 场景(monkeypatch)
    assert 场.跑() and (场.打了, 场.看了) == (3, 1)
    assert 场.上下文._待命恢复世界 == "主世界" and "双管加农炮" in 场.话[0]


def test_没做完一轮最多去两趟_打满十二场就不再为它跑(monkeypatch):
    场 = 场景(monkeypatch, 几场做完=99)
    assert 场.跑() and (场.打了, 场.看了) == (6, 2)
    assert 场.跑() and 场.打了 == 12
    assert 场.跑() and 场.打了 == 12
    场.记录["当前任务时间"] = 300.0      # 换了一单，重新数
    assert 场.跑() and 场.打了 == 18


def test_别的任务_点了换号都不去(monkeypatch):
    场 = 场景(monkeypatch)
    场.记录["当前任务类型"] = "掠夺金币"
    assert 场.跑() and not 场.打了
    场 = 场景(monkeypatch)
    monkeypatch.setattr(机.自动化机器人, "_有人点了换号", lambda _: True)
    assert 场.跑() and not 场.打了


def test_找不到船不算失败_下一轮再去(monkeypatch):
    场 = 场景(monkeypatch, 找得到船=False)
    场.上下文.页面恢复失败 = True
    assert 场.跑() and not 场.打了 and 场.上下文.页面恢复失败 is False


def test_打不成就回去_画面坏了才往上报(monkeypatch):
    场 = 场景(monkeypatch, 打得成=False)
    assert 场.跑() and 场.记录["夜世界打了"]["场"] == 0
    场 = 场景(monkeypatch, 打得成=False)
    场.上下文.页面恢复失败 = True
    assert not 场.跑()

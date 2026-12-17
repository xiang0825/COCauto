from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest
from 任务流程.日常 import 装备升级 as 任务
from 模块.账号档案 import 档案, 条目


def 样本():
    return 档案("", 0, 16, 9, [
        条目(1, "大守护者", "英雄", "主世界", 22),
        条目(2, "永恒书卷", "装备", "主世界", 9, 上限=18),
        条目(3, "巨型手套", "装备", "主世界", 8, 上限=27)])


def test_主力别名与费用():
    assert 任务.规划装备升级队列(样本())[0]["主力装备"]
    from 模块.装备建议 import 计算建议
    a,b = 计算建议(样本(), (6000,400,9), 0)
    assert a["名称"] == "永恒书卷" and a["能升"] == 3
    assert b["能升"] == 0 and b["下级费用"] == (1800,200,10)
    assert 计算建议(样本(), None, 0)[0]["能升"] is None


def test_三矿石必须完整():
    from 模块.装备建议 import 读取矿石
    字 = [("45495/50000",(301,530)),("4070/5000",(400,530)),("128/1000",(500,530))]
    assert 读取矿石(字)==(45495,4070,128)
    assert 读取矿石(字[:-1]) is None


@pytest.mark.parametrize("危", ["20.90","MYR 20.90","宝石","购买","gem"])
def test_拒绝付费(危):
    字 = [("永恒书卷",(300,120)),("升级",(500,460)),(危,(510,465))]
    assert 任务.查找安全装备升级按钮(np.zeros((600,800,3),np.uint8),字,"永恒书卷")[0] is None


def test_入口缺失不报成功(monkeypatch):
    monkeypatch.setattr(任务.账号档案,"读取最新",样本)
    monkeypatch.setattr(任务,"_截图",lambda ctx: None)
    monkeypatch.setattr(任务,"_是主世界主页",lambda *a: True)
    monkeypatch.setattr(任务,"关到主页",Mock())
    ctx=NS(置脚本状态=Mock())
    assert not 任务.升级英雄装备(ctx)


def test_绿色宝石或矿石旁付费词不可点击():
    图 = np.zeros((600,800,3),np.uint8)
    字 = [("永恒书卷",(300,120)),("升级",(500,460))]
    图[440:450,490:500]=(0,255,0)
    assert 任务.查找安全装备升级按钮(图,字,"永恒书卷")[0] is None
    assert not 任务.入口安全(图,字,(500,460))
    assert not 任务.入口安全(图*0,字+[("宝石",(530,450))],(500,460))


def test_矿石费用累计与上限():
    from 模块.装备建议 import 费用
    assert tuple(map(sum,zip(*(费用(i, True) for i in range(2,28))))) == (56060,3720,480)
    assert tuple(map(sum,zip(*(费用(i, False) for i in range(2,19))))) == (27260,1920,0)

"""rc371：打着打着工人空出来，先回去派活，不把这一轮剩下的仗打完（12/23 18:08 工人空着去打夜世界）。"""
from __future__ import annotations

import time

import pytest

from 任务流程.日常 import 日常公共
from 任务流程.日常.保持不闲 import 保持不闲任务
from tests.test_rc364_full_clan_games_loop import 境  # noqa: F401


@pytest.fixture
def 跑(境, monkeypatch):  # noqa: F811
    机, 库 = 境, 境.数据库
    设置 = 机.ctx.设置
    设置.是否刷夜世界, 设置.是否部落竞赛接任务 = True, False
    库.保存设置(设置)
    库.更新状态("家乡资源", {"识别成功": True, "可信": True, "位数已校验": True, "金币": 5_600_000, "圣水": 4_400_000,
                        "黑油": 60_000, "储罐参考上限": {"金币": 22_500_000, "圣水": 22_500_000}})
    库.更新状态("夜世界资源", {"识别成功": True, "可信": True, "位数已校验": True, "金币": 100_000, "圣水": 100_000,
                         "储罐参考上限": {"金币": 1_850_000, "圣水": 1_770_000}})
    机.空出 = ""
    monkeypatch.setattr(保持不闲任务, "__init__", lambda 自, *a, **k: None)
    monkeypatch.setattr(保持不闲任务, "_现场多出空闲工人", lambda 自, 记: 机.空出)

    def 派完(时):
        日常公共.写入任务记录(库, "keep_busy", {"上次检查": 时, "检查完空闲": 0})

    def 一轮():
        机.做过.clear()
        机.ctx._内层让出外层调度 = False
        机._执行账号托管任务(机.ctx, None, 1)
        return [键 for 键, _ in 机.做过]

    机.派完, 机.一轮 = 派完, 一轮
    派完(time.time() - 900)
    return 机


def test_没空出来_照常做完一轮(跑):
    assert "night_resource" in 跑.一轮() and not 跑.ctx._内层让出外层调度


def test_空出来了_打完手上的就回去派_夜世界下一轮再打(跑):
    跑.空出 = "现在 1/5 空闲，上次检查完是 0 个"
    做过 = 跑.一轮()
    assert 做过[-1] == "main_resource" and "night_resource" not in 做过
    assert 跑.ctx._内层让出外层调度
    assert any("先回去派活" in str(调.args[0]) for 调 in 跑.ctx.置脚本状态.call_args_list)


def test_派不出去也不来回空转_重新派过才再看(跑):
    跑.空出 = "现在 1/5 空闲，上次检查完是 0 个"
    跑.一轮()
    assert "night_resource" in 跑.一轮()          # 还是那一次检查：照常往下做
    跑.派完(time.time() - 120)
    assert "night_resource" not in 跑.一轮()      # 又派过一次、之后再空出来


def test_看工人出错_不挡住打仗(跑, monkeypatch):
    monkeypatch.setattr(保持不闲任务, "_现场多出空闲工人", lambda 自, 记: 1 / 0)
    assert "night_resource" in 跑.一轮()


def test_小村子还没开打就看_活几十秒就完(跑, monkeypatch):
    """rc399：12/25 15:22 新号派完两个工人，40 秒后又都空了，却去打了一场才回来。"""
    from 模块 import 账号档案

    monkeypatch.setattr(账号档案, "是小村子", lambda: True)
    跑.空出 = "现在 2/2 空闲，上次检查完是 0 个"
    assert 跑.一轮() == [] and 跑.ctx._内层让出外层调度
    assert "main_resource" in 跑.一轮()           # 派不出去：同一次检查只回去一次，接着打

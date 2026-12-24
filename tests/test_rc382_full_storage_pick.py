"""rc382：仓库满着打只看打不打得下来；红屋顶多的基地不再被当成弹窗；换不动对手就打这家。"""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest
from test_rc381_pick_winnable import 搜 as 搜, 折算
from test_search_button_guard import 搜索画面

from 任务流程.主世界打鱼 import 对手难度, 挑对手
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 任务流程.主世界打鱼.搜索页面识别 import 搜索页面识别器
from 任务流程.基础任务框架 import 任务上下文
from 模块.检测.页面识别器 import 页面识别器

好打, 难打 = 对手难度.对手情况(0, {}, 0.0), 对手难度.对手情况(4, {"地狱之塔": 4}, 1.95)


def _问(搜, 次, 评分=30_000, 建筑=8):
    return 搜._这家划算(搜.ctx, 搜._挑, None, {"战利品评分": 评分}, 7.3, 建筑, 次)


def test_仓库满了_没钱的好打对手也打_难打的先换_翻到第四家就不挑(搜):
    搜.难 = 好打
    assert not _问(搜, 1)                                 # 平时：30 万以下没人打
    搜.ctx._仓库满了只练手 = True
    assert _问(搜, 1) and "仓库满了，不看钱" in 搜.ctx.日志[-1] and 搜.ctx.本场目标战利品 == {"战利品评分": 30_000}
    搜.难 = 难打
    assert not _问(搜, 1, 9_000_000) and "不到" in 搜.ctx.日志[-1] and "万" not in 搜.ctx.日志[-1]
    assert _问(搜, 搜索目标敌人任务.练手最多翻几个, 9_000_000)
    assert not _问(搜, 9, 9_000_000, 建筑=2)              # 认不出建筑下不了兵，再怎么也不打


def test_还没学会估几星_仓库满了见到就打(搜):
    搜._挑 = 挑对手.挑法(搜._挑.表, 1e6, 折算)
    搜.ctx._仓库满了只练手, 搜.难 = True, 难打
    assert _问(搜, 1) and "星" not in 搜.ctx.日志[-1]


def test_一半的星_照最近见过的对手算(搜):
    assert 搜._挑.几星(4, 1.95) < 搜._挑.一半的星 <= 搜._挑.几星(0, 0.0)


@pytest.mark.parametrize("满, 话", [(True, "仓库满着打，不算钱；估计拿 1.4 星，实际 2 星"), (False, "这场估计能抢 190 万，实际抢到 170 万")])
def test_仓库满着打_不拿抢到多少说事(满, 话, monkeypatch):
    from 线程.自动化机器人 import 自动化机器人

    monkeypatch.setattr(挑对手, "记收益", lambda 净: {"抢到": {"金币": 1_000_000, "圣水": 700_000, "黑油": 0}, "星数": 2})
    日志 = []
    自动化机器人._记录实际进账(NS(), NS(置脚本状态=日志.append, 本场估计能抢=(1_900_000, 折算, 1.4), _仓库满了只练手=满), {})
    assert 话 in 日志[0]


# ------------------------------------------------------------ 红屋顶拼成「弹窗」
def _点上下文(在战场):
    画面 = 搜索画面()
    ctx = NS(op=NS(获取屏幕图像cv=Mock(return_value=画面)), 获取模板识别器=lambda: None,
             _获取点击页面识别器=lambda: NS(识别=lambda *a, **k: NS(页面="选择卡片弹窗"), 战场上有放弃或倒计时=lambda 图: 在战场),
             点击已确认安全按钮=Mock(return_value=True), 脚本延时=Mock(), 置脚本状态=Mock())
    return ctx, 搜索页面识别器.查找下一个按钮(画面)[1]


@pytest.mark.parametrize("在战场", [True, False])
def test_看得见放弃或倒计时_就不是弹窗_照样换下一个(在战场):
    ctx, 坐标 = _点上下文(在战场)
    assert 任务上下文.点击已确认搜索按钮(ctx, *坐标) is 在战场
    assert ctx.点击已确认安全按钮.call_count == int(在战场)


def test_放弃和倒计时_有一样就算(monkeypatch):
    器 = 页面识别器(None)
    for 弃, 倒, 对 in ((0.93, 0.0, True), (0.0, 0.96, True), (0.5, 0.5, False)):
        monkeypatch.setattr(器, "_红色放弃按钮分数", lambda 图, 值=弃: 值)
        monkeypatch.setattr(器, "_战斗倒计时分数", lambda 图, 值=倒: 值)
        assert 器.战场上有放弃或倒计时(np.zeros((600, 800, 3), np.uint8)) is 对


# ------------------------------------------------------------ 换不动就打这家
def test_换不动又认得出资源建筑_就打这家():
    任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
    任务.模板识别, 说 = None, []
    ctx = NS(op=NS(获取屏幕图像cv=lambda *a, **k: 搜索画面()), 置脚本状态=lambda 文, *a, **k: 说.append(文))
    assert not 任务._换不动就打这家(ctx, {"金币": 1}, 8)      # 断线、回主页那些不算
    任务._换不动 = True
    assert not 任务._换不动就打这家(ctx, {"金币": 1}, 2)
    任务._换不动 = True
    assert 任务._换不动就打这家(ctx, {"金币": 1}, 8) and ctx.本场目标战利品 == {"金币": 1} and "就打这家" in 说[-1]
    任务._换不动 = True
    ctx.op.获取屏幕图像cv = lambda *a, **k: np.zeros((600, 800, 3), np.uint8)
    assert not 任务._换不动就打这家(ctx, {"金币": 1}, 8)      # 「下一个」都不在了，不是搜索页


class _看建筑了(BaseException):
    pass


@pytest.mark.parametrize("满", [True, False])
def test_三样都满_专抢黑油的门槛也不看(满):
    任务, 换 = 搜索目标敌人任务.__new__(搜索目标敌人任务), []
    ctx = NS(设置=NS(是否采集进攻界面图像=False), op=NS(获取屏幕图像cv=lambda *a, **k: 搜索画面()), 置脚本状态=lambda *a, **k: None,
             _仓库满了只练手=满)
    任务.上下文 = ctx
    任务.等待下一个按钮出现 = lambda 上: True
    任务.识别当前资源 = lambda 上, 图: {"战利品评分": 900_000, "黑油": 100}
    任务._记录战利品评分 = lambda *a: None
    任务._取战利品优先级 = lambda 上: "黑水"
    任务.获取黑水优先最低候选黑油 = lambda *a, **k: 5000
    任务.点击下一个按钮 = lambda 上: 换.append(1) or True

    def 检测(图):
        raise _看建筑了

    任务.检测器 = NS(检测=检测)
    if 满:
        with pytest.raises(_看建筑了):
            任务.执行单次搜索(ctx, 1, 1000)
    else:
        assert 任务.执行单次搜索(ctx, 1, 1000) is False
    assert len(换) == (0 if 满 else 1)

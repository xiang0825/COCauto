"""rc381：挑对手把「预计能拿几星」也算进去，明知打不过的少打（12/24 用 163 场核对）。"""
from __future__ import annotations

import json
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from 任务流程.主世界打鱼 import 对手难度, 战斗档案, 挑对手
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 模块.学习 import 战斗学习

现在 = 1_800_000_000.0
万 = 10_000


def 折算(金, 水, 油):
    return 金 + 水


def 会(高级防空, 难度):
    return max(0.0, 1.8 - 难度)


def 对手们(瘦=20, 肥难=20, 中=20):
    """瘦的好打、肥的难打、中等的不太难：真实里就是肥的更难打。"""
    return [[80 * 万, 0, 7.3, 0.0]] * 瘦 + [[210 * 万, 4, 7.3, 1.95]] * 肥难 + [[130 * 万, 0, 7.3, 0.3]] * 中


def _挑(tmp_path, 会几星=None, 秒=15.6, 们=None):
    return 挑对手.开始挑(们 or 对手们(), 折算, 秒, tmp_path, 现在, 会几星)


# ---------------------------------------------------------------- 怎么算
def test_没学会就只看钱_跟以前一样(tmp_path):
    挑 = _挑(tmp_path)
    assert 挑.会几星 is None and 挑.星值 == 0 and 挑.几星(4, 2.0) is None
    assert 挑.扣难打(123.0, 4, 2.0) == 123.0
    assert 挑.及格线 == 挑对手.算及格线([挑.表.估(项[0], 项[3], 项[2]) for 项 in 对手们()], 15.6)


def test_少拿一颗星扣中位对手的两成半_好打的不扣(tmp_path):
    挑 = _挑(tmp_path, 会)
    assert 挑.星值 == pytest.approx(0.25 * 130 * 万)
    assert 挑.扣难打(100 * 万, 0, 0.0) == 100 * 万
    assert 挑.扣难打(100 * 万, 2, 1.0) == pytest.approx(100 * 万 - 挑.星值)
    assert 挑.扣难打(1 * 万, 4, 1.8) == 0, "扣不到负的，不然谁都不够格会一直翻下去"


def test_整体估高估低不影响挑谁(tmp_path):
    低, 高 = _挑(tmp_path, lambda 防, 难: 1.0 - 0.5 * 难), _挑(tmp_path, lambda 防, 难: 2.5 - 0.5 * 难)
    assert 低.及格线 == pytest.approx(高.及格线) and 低.各家 == pytest.approx(高.各家)


def test_肥但打不过的让位给打得过的(tmp_path):
    旧, 新 = _挑(tmp_path), _挑(tmp_path, 会)
    assert 旧.表.估(210 * 万, 1.95) == 新.表.估(210 * 万, 1.95), "能抢多少还是照实估，不掺星"

    def 够(挑, 分, 防, 难):
        return 挑.扣难打(挑.表.估(分, 难, 7.3), 防, 难) >= 挑.及格线
    assert 够(新, 130 * 万, 0, 0.3)
    只有旧的打 = [分 for 分 in range(50 * 万, 600 * 万, 5 * 万) if 够(旧, 分, 4, 1.95) and not 够(新, 分, 4, 1.95)]
    assert 只有旧的打, "难打的要更肥才打"
    assert 够(新, 700 * 万, 4, 1.95), "肥得多还是打，不会只挑软柿子"


def test_全是打不过的_照样打得成(tmp_path):
    挑 = _挑(tmp_path, lambda 防, 难: 3.0 - 1.4 * 难, 们=[[60 * 万, 4, 7.3, 2.0]] * 40)
    assert 挑.扣难打(挑.表.估(60 * 万, 2.0, 7.3), 4, 2.0) >= 挑.及格线


def test_学歪了说越难星越多_也不会专挑难的(tmp_path):
    挑 = _挑(tmp_path, lambda 防, 难: 1.0 + 难)
    assert 挑.几星(4, 2.0) == 挑.几星(0, 0.0) == 1.0 and 挑.扣难打(100.0, 4, 2.0) == 100.0


def test_匹配变慢重算及格线_星也算在里面(tmp_path):
    挑 = _挑(tmp_path, 会, 秒=7.0)
    慢 = 挑.照实测(3, 90.0)
    assert 慢.及格线 <= 挑.及格线 and 慢.会几星 is 会 and 慢.星值 == 挑.星值


# ---------------------------------------------------------------- 从战绩里学
def _记录(次, 难, 星, 账号="default", **改):
    return {"时间": time.time() - 次 * 600, "账号": 账号, "阵容": "雷龙x8+气球兵x8+弓箭女皇+野蛮人之王+大守护者", "部署比例": 100.0,
            "策略": "空军单侧集中推进", "高级防空数": min(4, int(难 * 2)), "难度": 难, "防空数": 3, "星数": 星, "技能时机": "残血保命续航",
            "下兵顺序": "王殿后", "进攻侧到大本营": 190, **改}


def _战绩(账号="default"):
    g = np.random.default_rng(3)
    们 = []
    for 次 in range(120, 0, -1):
        难 = float(g.choice([0.0, 0.5, 1.0, 1.5, 2.0]))
        们.append(_记录(次, 难, int(np.clip(round(2.2 - 难 + g.normal(0, 0.4)), 0, 3)), 账号))
    return 们


def test_会打几星_难的少_没学会或不是空军说不出来():
    们 = _战绩()
    脑 = 战斗学习.学(们)
    几星 = 战斗学习.会打几星(脑, 们[-1], "default")
    assert 几星(0, 0.0) > 1.7 and 几星(4, 2.0) < 0.8
    assert 战斗学习.会打几星(None, 们[-1], "default") is None
    assert 战斗学习.会打几星(脑, {}, "default") is None
    assert 战斗学习.会打几星(脑, {**们[-1], "阵容": "野猪骑士x30"}, "default") is None


# ---------------------------------------------------------------- 接在搜索里
@pytest.fixture
def 搜(monkeypatch, tmp_path):
    monkeypatch.setattr(战斗档案, "档案目录", lambda: tmp_path)
    monkeypatch.setattr("模块.学习.战斗档案.档案目录", lambda: tmp_path)
    monkeypatch.setitem(战斗学习._记着, "钥匙", None)
    (tmp_path / 战斗档案.文件名).write_text("".join(json.dumps(场, ensure_ascii=False) + "\n" for 场 in (
        *_战绩(), _记录(0.1, 2.0, 0, 排位=True))), encoding="utf-8")
    任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
    任务.难 = 对手难度.对手情况()
    monkeypatch.setattr(搜索目标敌人任务, "_看对手", lambda 自, 图: 自.难)
    状态 = {"搜敌战利品分布": {"评分": [1], "对手": 对手们()}}
    ctx = NS(日志=[], 数据库=NS(获取最新完整状态=lambda: NS(状态数据=状态)),
             设置=NS(启用搜索门槛自动抬升=True, 战利品优先级="均衡", 是否自动配兵=True, 自动配兵玩法=""))
    ctx.置脚本状态 = lambda 文, *a, **k: ctx.日志.append(文)
    任务.ctx, 任务._用户门槛 = ctx, 0
    任务._挑 = 任务._准备挑对手(ctx)
    return 任务


def _问(任务, 评分):
    return 任务._这家划算(任务.ctx, 任务._挑, None, {"战利品评分": 评分}, 7.3, 8, 1)


def test_最近一场是排位也说得出几星(搜):
    assert 搜._挑.会几星 is not None and 搜._挑.几星(0, 0.0) > 搜._挑.几星(4, 1.95) + 0.8


def test_一样能抢_打得过的打_打不过的换下一个(搜):
    挑 = 搜._挑
    # 同一家：钱刚好让「打得过」够格，难打的不够
    评分 = next(分 for 分 in range(20 * 万, 900 * 万, 2 * 万) if 挑.扣难打(挑.表.估(分, 0.3, 7.3), 0, 0.3) >= 挑.及格线)
    搜.难 = 对手难度.对手情况(0, {"地狱之塔": 1}, 0.3)
    assert _问(搜, 评分)
    assert "星（对手" in 搜.ctx.日志[-1] and 搜.ctx.本场估计能抢[2] == pytest.approx(挑.几星(0, 0.3))
    搜.难 = 对手难度.对手情况(4, {"地狱之塔": 4}, 1.95)
    assert not _问(搜, 评分)
    assert 搜.ctx.日志[-1].startswith("换下一个") and "4 座高级防空" in 搜.ctx.日志[-1] and "难打，扣完算" in 搜.ctx.日志[-1]


def test_太瘦的不用认防御(搜, monkeypatch):
    monkeypatch.setattr(搜索目标敌人任务, "_看对手", lambda 自, 图: pytest.fail("不该看"))
    assert not _问(搜, 10 * 万)
    assert "估计能抢" in 搜.ctx.日志[-1] and "星" not in 搜.ctx.日志[-1]


def test_学习那边出错_照旧只看钱(搜, monkeypatch):
    monkeypatch.setattr(战斗学习, "脑子", lambda: 1 / 0)
    挑 = 搜._准备挑对手(搜.ctx)
    assert 挑 is not None and 挑.会几星 is None


def test_打完说星估得准不准(tmp_path, monkeypatch):
    from 线程.自动化机器人 import 自动化机器人

    monkeypatch.setattr(挑对手, "记收益", lambda 净: {"抢到": {"金币": 1_000_000, "圣水": 700_000, "黑油": 0}, "星数": 2})
    日志 = []
    ctx = NS(置脚本状态=日志.append, 本场估计能抢=(1_900_000, 折算, 1.4))
    自动化机器人._记录实际进账(NS(), ctx, {})
    assert "实际抢到 170 万；估计拿 1.4 星，实际 2 星" in 日志[0]
    ctx.本场估计能抢 = (1_900_000, 折算, None)
    自动化机器人._记录实际进账(NS(), ctx, {})
    assert "星" not in 日志[1]

"""rc395：2 本的号没有实验室，不能一直算「实验室空着、有活没派」。"""

import time
from dataclasses import replace

import pytest

from 应用.多账号概览 import 账号卡
from 应用.总览数据 import 升级项, 资源格
from 模块 import 大脑, 换号参谋 as 参


def _卡(本, 工人=(0, 2), 实验室=None, 当前=False):
    现在 = time.time()
    return 账号卡(f"槽{本}", f"名{本}", "", 本, 当前, "大号", True, 现在 - 600, 0.0, 工人, 实验室,
               [资源格("主世界", 名, 50, 100) for 名 in ("金币", "圣水")], [])


@pytest.mark.parametrize("实验室", (None, 0, 1))
@pytest.mark.parametrize("当前", (True, False))
def test_两本的号不算实验室空着(实验室, 当前):
    势 = 参.局势(_卡(2, 实验室=实验室, 当前=当前), time.time())
    assert not 势["研究空"] and not 参._有活没派(势)
    assert "实验室空着" not in 大脑._号话(势)
    文 = 参._一段("甲", 势, 当前, 0.0)
    assert "还没有实验室" in 文 and "在研究" not in 文 and "夜世界" not in 文


@pytest.mark.parametrize("本", (0, 3, 16, 19))
def test_有实验室的号照旧(本):
    势 = 参.局势(_卡(本, 实验室=1), time.time())
    assert 势["研究空"] and 参._有活没派(势)
    assert "实验室空着" in 参._一段("甲", 势, False, 0.0)
    assert ("夜世界" in 参._一段("甲", 势, False, 0.0)) is (本 != 3)


def _在升(本, 名, 世界="主世界", 秒=1500.0, 工人=(1, 2)):
    卡 = replace(_卡(本, 工人=工人, 实验室=0), 升级=[升级项(名, 世界, "建筑", time.time() + 秒, time.time() - 60)])
    return 参.局势(卡, time.time())


def test_小号在升大本营时剩下的工人不算有活():
    势 = _在升(2, "大本营")
    assert 势["等升本"] and 势["闲工人"] == 0 and not 参._有活没派(势) and 1400 < 势["下个工人"] <= 1500
    assert "工人闲着" not in 大脑._号话(势)


@pytest.mark.parametrize("改", ({"本": 16}, {"名": "加农炮"}, {"名": "建筑大师大本营", "世界": "夜世界"}, {"秒": -5.0}))
def test_别的情况工人闲着照旧算有活(改):
    势 = _在升(**{"本": 4, "名": "大本营", **改})
    assert not 势["等升本"] and 势["闲工人"] == 1 and 参._有活没派(势)


def test_低本没有商人和夜世界_不找也不催(monkeypatch):
    from types import SimpleNamespace

    from 模块 import 停摆检查, 账号档案

    全开 = SimpleNamespace(**{开关: True for _, 开关们, _, _ in 停摆检查.监视表.values() for 开关 in 开关们})
    账 = {"事项账本": {"trader_free": {"连续失败次数": 9, "上次执行时间戳": time.time()}}}
    for 本, 该有 in ((2, False), (5, False), (6, True), (16, True), (None, True)):
        monkeypatch.setattr(账号档案, "自己几本", lambda 目录=None, 本=本: 本)
        键们 = {项["键"] for 项 in 停摆检查.找停摆(账, {}, 全开, None, 现在=time.time(), 开机=0.0)}
        assert ("trader_free" in 键们) is 该有
        assert ("night_lab_research" in 键们) is (本 != 2)

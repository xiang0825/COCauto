"""rc377：夜世界派完大师，数据库里的空闲人数要跟着减，不然大脑以为还有人闲着，白跑一趟。"""
import pytest

from test_rc303_night_visit import 境  # noqa: F401
from test_rc369_night_hall9 import _发育, _资源, 库, 页1, 页2, 页3  # noqa: F401
from 任务流程.夜世界 import 摆放新建筑


def _闲(库):
    return (库.获取最新完整状态().状态数据.get("夜世界工人状态") or {}).get("空闲")


@pytest.mark.parametrize("大师, 剩", [((2, 2), 0), ((1, 2), 0)])
def test_派出去几个就减几个(monkeypatch, 库, tmp_path, 大师, 剩):
    _资源(库, 水=1_700_000)
    摆放新建筑.记锁本(库, {"兵营": {"名称": "兵营", "资源": "圣水", "价": 2_000_000, "数量": 1, "坐标": (690, 300)}})
    任务, 做了 = _发育(monkeypatch, 库, tmp_path, [页1, 页2, 页3], 大师=大师)
    assert 任务.执行夜世界升级(强制=True)
    assert len([项 for 项 in 做了 if isinstance(项, str)]) == 大师[0]
    assert _闲(库) == 剩


def test_派完重新读不到人数_也按派出去的减(monkeypatch, 库, tmp_path):
    _资源(库)
    任务, _ = _发育(monkeypatch, 库, tmp_path, [页1, 页2, 页3], 大师=(2, 2))
    读们 = iter([(2, 2)])
    任务._查询建筑大师状态 = lambda: next(读们, None)
    assert 任务.执行夜世界升级(强制=True)
    assert _闲(库) == 0


def test_一个都没派出去_不改(monkeypatch, 库, tmp_path):
    _资源(库)
    任务, _ = _发育(monkeypatch, 库, tmp_path, [页1, 页2, 页3], 大师=(2, 2))
    任务._尝试提交目标升级 = lambda 名, **_k: (False, f"{名} 钱不够")
    任务.执行夜世界升级(强制=True)
    assert _闲(库) == 2

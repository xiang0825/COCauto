"""rc382：电脑太忙时下兵要一分多钟，这样的场平均 0.3 星；先等它缓过来再开打。"""
import threading
from types import SimpleNamespace as NS

import pytest

from 任务流程.主世界打鱼 import 等电脑空 as 等


@pytest.fixture
def 机(monkeypatch):
    钟, 慢 = [0.0], [0.4]
    monkeypatch.setattr(等, "time", NS(monotonic=lambda: 钟[0], perf_counter=lambda: 钟[0]))
    monkeypatch.setattr(等, "_不等到", 0.0)
    停 = threading.Event()
    停.wait = lambda 秒: 钟.__setitem__(0, 钟[0] + 秒) or 停.is_set()
    张 = []

    def 截(*a, **k):
        张.append(钟[0])
        钟[0] += 慢[0] if not callable(慢[0]) else 慢[0](钟[0])

    ctx = NS(op=NS(获取屏幕图像cv=截), 停止事件=停, 日志=[])
    ctx.置脚本状态 = lambda 文, *a: ctx.日志.append(文)
    return NS(ctx=ctx, 钟=钟, 慢=慢, 张=张, 停=停)


def test_不忙就只截一张_不耽误(机):
    assert 等.等一等(机.ctx) == 0 and len(机.张) == 1 and not 机.ctx.日志


def test_偶尔慢一张不算忙(机):
    机.慢[0] = lambda 时: 2.0 if 时 == 0 else 0.4
    assert 等.等一等(机.ctx) == 0 and not 机.ctx.日志


def test_忙就等到缓过来(机):
    机.慢[0] = lambda 时: 1.8 if 时 < 40 else 0.4
    assert 35 < 等.等一等(机.ctx) < 60
    assert "很忙" in 机.ctx.日志[0] and "缓过来了" in 机.ctx.日志[1]


def test_一直忙就照打_一小时内不再等(机):
    机.慢[0] = 1.8
    assert 等.等一等(机.ctx) >= 等.最多等秒 and "照打" in 机.ctx.日志[-1]
    几张 = len(机.张)
    assert 等.等一等(机.ctx) == 0 and len(机.张) == 几张
    机.钟[0] += 3700
    assert 等.等一等(机.ctx) > 0


def test_按了停止马上停_截不了图不拦着(机):
    机.慢[0] = 1.8
    机.停.set()
    assert 等.等一等(机.ctx) <= 12
    机.ctx.op.获取屏幕图像cv = lambda *a, **k: 1 / 0
    assert 等.等一等(机.ctx) == 0

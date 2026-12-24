"""rc385：2 本没有黑油栏，第三栏是宝石。读数不能当黑油，更不能点下去（一点就是花真钱的宝石商店）。"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 模块 import 账号接管, 账号档案, 运行节流与复盘

夹 = Path(__file__).parent / "fixtures"


def 图(名):
    return cv2.resize(cv2.imdecode(np.fromfile(next(夹.rglob(名)), np.uint8), 1), (800, 600), interpolation=cv2.INTER_AREA)


低本主页 = "home_th2_gem_row.jpg"


@pytest.mark.parametrize("名, 第三栏是宝石", [
    (低本主页, True), ("night_home_clear_rc170.png", True),
    ("home_boat_hidden_rc182.png", False), ("wall_selected_panel.png", False), ("home_zoomed_top_forest.jpg", False),   # 背后是草地的黑油栏
    ("已保存页_满格.jpg", False),                                                        # 绿色「分享」按钮
])
def test_第三栏是宝石还是黑油(名, 第三栏是宝石):
    assert 账号接管.还没有黑油(图(名)) is 第三栏是宝石
    assert 账号接管.点在宝石栏上(图(名), 700, 114) is 第三栏是宝石
    assert 账号接管.点在宝石栏上(图(名), 700, 32) is False


def test_有黑油的号_第四栏的宝石也不许点():
    assert 账号接管.点在宝石栏上(图("home_boat_hidden_rc182.png"), 672, 156)
    assert not 账号接管.点在宝石栏上(图("home_boat_hidden_rc182.png"), 700, 72)


def _上下文(画面):
    点了, 话 = [], []
    下 = SimpleNamespace(
        停止事件=None, 鼠标=SimpleNamespace(点击已确认坐标=lambda x, y: 点了.append((x, y)) or True), 脚本延时=lambda 毫秒: None,
        置脚本状态=lambda 文, *a, **k: 话.append(文), op=SimpleNamespace(获取屏幕图像cv=lambda *a, **k: 画面[a[1]:a[3], a[0]:a[2]] if a else 画面),
        数据库=None)
    下.点击已确认安全按钮 = lambda x, y, 延时=100, **k: 任务上下文.点击已确认安全按钮(下, x, y, 延时)
    return 下, 点了, 话


def test_不管谁叫点_点在宝石栏上都拦下(monkeypatch):
    monkeypatch.setattr(任务上下文, "_现在允许输入", lambda self: True)
    下, 点了, 话 = _上下文(图(低本主页))
    assert 下.点击已确认安全按钮(700, 114) is False and not 点了 and "宝石栏" in 话[-1]
    assert 下.点击已确认安全按钮(700, 72) is True and 点了 == [(700, 72)]


def test_低本读仓库容量只点金币和圣水_四千也算数(monkeypatch):
    monkeypatch.setattr(任务上下文, "_现在允许输入", lambda self: True)
    monkeypatch.setattr(账号档案, "自己几本", lambda 目录=None: 2)
    下, 点了, _ = _上下文(图(低本主页))
    引擎 = lambda 块: ([([[10, 10], [60, 10], [60, 20], [10, 20]], "最大储量：4 000", 0.99)], None)
    assert 运行节流与复盘.直读资源栏最大储量(下, "主世界", 强制=True, ocr引擎=引擎) == {"金币": 4000, "圣水": 4000}
    assert {y for _, y in 点了} == {32, 72}


def test_平常的点击入口也拦(monkeypatch):
    """agy 复审查出：只有「已确认安全按钮」那条路拦了，各任务平常用的 点击() 没拦。"""
    monkeypatch.setattr(任务上下文, "_现在允许输入", lambda self: True)
    下, 点了, 话 = _上下文(图(低本主页))
    for 名 in ("检查宝石商店危险页面", "_主世界商店入口禁点", "_结算后回营区禁点"):
        setattr(下, 名, lambda *a, **k: False)
    assert 任务上下文.点击(下, 700, 114, 延时=0, 是否精确点击=True) is False
    assert not 点了 and "宝石栏" in 话[-1]


def test_教程叫按住宝石栏也不按():
    from pathlib import Path

    源 = Path("任务流程/新手教程.py").read_text(encoding="utf-8")
    assert 源.index("叫按住的地方跟宝石有关") < 源.index("长按触控(*步")

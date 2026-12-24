"""rc357：都城飞艇、铸币坊小岛停在西南海岸，常被底部图标条挡住或在画面外：收起图标条、把地图往上拖。

12/22～12/23 两个号都是「两帧未确认都城飞艇」「看不到小岛」，一次都没进去。
"""
from types import SimpleNamespace as NS

import numpy as np
import pytest

from 任务流程.日常 import 都城捐金币, 每日领取, 铸币坊, 面板工具

图 = np.full((600, 800, 3), 200, np.uint8)


def _找小岛(monkeypatch, 拖后看得见, 选中=False):
    轨迹, 点了 = [], []
    monkeypatch.setattr(面板工具, "截图", lambda 上: 图)
    monkeypatch.setattr(铸币坊, "_截图", lambda 上: 图)
    monkeypatch.setattr(面板工具, "是主世界主页", lambda *a: True)
    假找 = lambda 图像, 名: (337, 470) if 轨迹 and 拖后看得见 else None      # noqa: E731
    monkeypatch.setattr(面板工具, "找入口", 假找)
    monkeypatch.setattr(铸币坊, "找入口", 假找)
    monkeypatch.setattr(铸币坊, "_记", lambda *a: None)
    monkeypatch.setattr(铸币坊, "_读文字", lambda *a: [])
    上 = NS(鼠标=NS(_设备=NS(滑动=lambda 起, 止, 毫秒: 轨迹.append((起, 止)))), 脚本延时=lambda *a: None,
           有选中建筑=lambda 图像: 选中, 点击已确认安全按钮=lambda *点, **k: 点了.append(点) or True, 置脚本状态=lambda *a: None)
    铸币坊.领免费都城金币(上)
    return 轨迹, 点了, 上


def test_小岛在画面下面_往上拖就找到_办完拖回去(monkeypatch):
    轨迹, 点了, 上 = _找小岛(monkeypatch, True)
    assert 轨迹 == [铸币坊.往上拖] and 点了 == [(337, 470)]
    每日领取._拖回原位(上)
    assert 轨迹[-1] == 铸币坊.往上拖[::-1]


def test_选中着建筑不拖_拖了也没有就算了(monkeypatch):
    assert _找小岛(monkeypatch, True, 选中=True)[:2] == ([], [])
    轨迹, 点了, _ = _找小岛(monkeypatch, False)
    assert len(轨迹) == 1 and not 点了


@pytest.mark.parametrize("再看,进", [((303, 476), True), ((330, 480), False), (None, False)])
def test_飞艇会上下浮_差几个像素照样进(monkeypatch, 再看, 进):
    看到 = [None, (300, 480), 再看]      # 主页上没有 → 往上拖以后有 → 再确认一帧
    monkeypatch.setattr(都城捐金币, "定位飞艇", lambda 图像: 看到.pop(0))
    轨迹, 点了 = [], []
    导 = 都城捐金币.都城导航.__new__(都城捐金币.都城导航)
    导.参数 = {**都城捐金币.读取参数(), "匹配飞艇": True}
    导.上下文 = NS(鼠标=NS(_设备=NS(滑动=lambda 起, 止, 毫秒: 轨迹.append((起, 止)))), 脚本延时=lambda *a: None)
    导.截图, 导.日志, 导.已停止 = lambda: 图, lambda *a: None, lambda: False
    导.点击前护栏, 导.都城页在 = lambda *a: True, lambda 图像: True
    导.点击 = lambda x, y, *a: 点了.append((x, y)) or True
    assert (导.进入都城() == "已进入") is 进 and 点了 == ([再看] if 进 else [])
    拖 = ((430, 400), (430, 250))
    assert 轨迹 == ([拖] if 进 else [拖, 拖[::-1]])       # 没进去就拖回原位


@pytest.mark.parametrize("文件,要", [
    ("home_boat_visible_rc182.png", (323, 497)), ("rc179_zoom/home_max_deselected.jpg", (344, 504)),
    ("rc289/主页_选中英雄殿堂.png", None),       # 小岛在半透明按钮后面：不能点
])
def test_海水沙滩布景的小岛也认得(文件, 要):
    import cv2

    图像 = cv2.imdecode(np.fromfile(f"tests/fixtures/{文件}", np.uint8), cv2.IMREAD_COLOR)
    得 = 每日领取.找入口(cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA), "铸币坊")
    assert (得 is None) if 要 is None else (abs(得[0] - 要[0]) <= 3 and abs(得[1] - 要[1]) <= 3)

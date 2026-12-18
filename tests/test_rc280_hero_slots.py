"""rc280：出战英雄自动补位（12/18 实机：升级中的女皇占着格子，空闲的亡灵王子不上场）。"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2

from 任务流程.军队配置 import 出战英雄
from 任务流程.军队配置.编辑军队 import 编辑军队任务, 关闭按钮
from 模块.检测.OCR识别器 import 安全OCR引擎

夹具 = Path(__file__).parent / "fixtures" / "rc279"
页一 = "军队页_英雄1of4_三个在升级.png"
选择窗 = "军队页_选择英雄_亡灵王子可用.png"
选后 = "军队页_英雄2of4_换上亡灵王子.png"


def _图(名):
    return cv2.resize(cv2.imread(str(夹具 / 名)), (800, 600), interpolation=cv2.INTER_AREA)


def test_灰格与可选英雄():
    assert 出战英雄.灰英雄格(_图(页一)) == [1, 2, 3]
    assert 出战英雄.亮英雄格数(_图(页一)) == 1
    选项 = 出战英雄.可选英雄(_图(选择窗))
    assert len(选项) == 1 and abs(选项[0][0] - 284) <= 3          # 亡灵王子
    assert 出战英雄.可选英雄(_图(选后)) == []                      # 已勾上，没有可选的了
    assert 出战英雄.可选英雄(_图(页一)) == []                      # 不是选择窗


def test_补位流程_换上亡灵王子后第二个灰格没人可换就停():
    ocr = 安全OCR引擎()
    状态 = {"页": 页一, "已换": False}
    点击记录 = []

    def 点击(x, y, **_k):
        点击记录.append((状态["页"], x, y))
        页 = 状态["页"]
        if 页 == 页一 and y == 300:
            状态["页"] = 选择窗
        elif 页 == 选择窗 and abs(x - 284) <= 3 and 290 <= y <= 315:
            状态["页"], 状态["已换"] = 选后, True
        elif (x, y) == 关闭按钮 and 页 in (选择窗, 选后):
            状态["页"] = "换后页" if 状态["已换"] else 页一
        elif 页 == "换后页" and y == 300:
            状态["页"] = 选后            # 第二个灰格：没有可选英雄
        else:
            raise AssertionError(f"不该点：{页} {x},{y}")
        return True

    def 取图():
        if 状态["页"] == "换后页":
            图 = _图(页一).copy()
            图[208:375, 109:159] = _图(选后)[208:375, 109:159]   # 第 2 格亮了
            return 图
        return _图(状态["页"])

    上下文 = SimpleNamespace(
        点击=点击, 置脚本状态=Mock(), 获取OCR引擎=lambda: ocr, 脚本延时=Mock(),
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 取图()),
    )
    任务 = 编辑军队任务.__new__(编辑军队任务)
    任务.上下文 = 上下文
    with patch.object(编辑军队任务, "_打开编辑页", return_value=True), \
         patch.object(编辑军队任务, "_退出到主世界"), patch.object(编辑军队任务, "_结束编辑状态"):
        assert 任务.补齐出战英雄() == 1
    # 只点了：灰格→亡灵王子勾→关闭→第二个灰格→关闭
    assert len(点击记录) == 5, 点击记录


def test_需要补位的判断(monkeypatch):
    from 模块 import 英雄保留

    上下文 = SimpleNamespace(账号模式="新手号", _本次核对过战宠=True)
    monkeypatch.setattr(英雄保留, "英雄出战情况",
                        lambda *a, **k: (["野蛮人之王", "弓箭女皇", "大守护者", "飞盾战神", "亡灵王子"],
                                         {"弓箭女皇", "大守护者", "飞盾战神"}))
    monkeypatch.setattr(出战英雄, "上一场英雄数", lambda 名们: 1)
    要, 原因 = 出战英雄.需要补位(上下文, 现在=1e9)
    assert 要 and "能上场 2 个" in 原因
    monkeypatch.setattr(出战英雄, "上一场英雄数", lambda 名们: 2)
    assert not 出战英雄.需要补位(上下文, 现在=1e9)[0]
    # 大号不动；30 分钟内补过不再补
    monkeypatch.setattr(出战英雄, "上一场英雄数", lambda 名们: 1)
    assert not 出战英雄.需要补位(SimpleNamespace(账号模式="大号"), 现在=1e9)[0]
    assert not 出战英雄.需要补位(SimpleNamespace(账号模式="新手号", _上次补英雄时间=1e9 - 60), 现在=1e9)[0]

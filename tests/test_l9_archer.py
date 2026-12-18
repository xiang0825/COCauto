from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np

from 模块.检测.OCR识别器 import 安全OCR引擎
from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务 as 研究


def 研究页():
    return cv2.imread(
        str(Path(__file__).parent / "fixtures/rc241/军队升级页_实验室空闲.png")
    )


def 识别(图):
    t = 研究.__new__(研究)
    t.上下文 = NS(置脚本状态=Mock(), 点击=Mock())
    t.ocr引擎 = 安全OCR引擎()
    行 = t._公共_识别建造菜单(t.上下文, 屏幕图像=图)
    命中 = t._在当前菜单标签查找目标(
        ["弓箭手", "隐形法术"],
        初始ocr=行,
        排除集合=set(),
        允许兜底=False,
        跳过城墙=True,
        最大滑动次数=0,
    )
    t.上下文.点击.assert_not_called()
    return 命中


def test_真实弓箭手优先():
    名, (x, y) = 识别(研究页())
    assert 名 == "弓箭手" and 620 <= x <= 680 and 117 <= y <= 138


def test_错误头像不得纠正():
    from 模块.菜单重读 import 局部重读
    from 模块.名称识别 import 标准名

    assert 标准名("写箭手") != "弓箭手"
    t = 研究.__new__(研究)
    t.上下文 = NS()
    t.ocr引擎 = Mock(return_value=([([], "写箭手", 0.78)], None))
    for y in (80, 193, 241, 289, 336, 383, 431, 478):
        t._最近建造菜单帧ROI = 研究页()[:540, 585:]
        结果 = 局部重读(t, [([635, y], "写箭手", 0.60)], ["弓箭手"])
        assert 结果[0][1] != "弓箭手"
    assert 局部重读(t, [([635, 128], "弓箭女皇", 0.99)], ["弓箭手"])[0][1] == "弓箭女皇"


def test_同像素免重复模板搜索(monkeypatch):
    from 模块.检测.模板匹配器 import 模板匹配引擎

    引擎 = 模板匹配引擎()
    图 = np.random.default_rng(2026).integers(0, 256, (75, 100, 3), dtype=np.uint8)
    模板 = 图[10:35, 20:40].copy()
    monkeypatch.setattr(引擎, "_安全加载模板", lambda _: 模板)
    匹配 = Mock(wraps=cv2.matchTemplate)
    monkeypatch.setattr(cv2, "matchTemplate", 匹配)
    assert 引擎.执行最佳匹配(图, "a")[1] == (30, 22)
    assert 引擎.执行匹配(图.copy(), "a", 1.1)[0] is False
    assert 匹配.call_count == 1
    图[0, 0] ^= 1
    引擎.执行匹配(图, "a")
    模板[0, 0] ^= 1
    引擎.执行匹配(图, "a")
    引擎.执行匹配(图, "a", 匹配算法=cv2.TM_SQDIFF_NORMED)
    assert 匹配.call_count == 4


def test_压缩头像与同排干扰():
    from 模块.菜单重读 import _弓箭手同排分

    图 = 研究页()[:540, 585:]
    for 质量 in (95, 90, 80):
        压缩 = cv2.imdecode(
            cv2.imencode(".jpg", 图, [cv2.IMWRITE_JPEG_QUALITY, 质量])[1], 1
        )
        assert _弓箭手同排分(压缩, 128) >= 0.9
        assert all(
            _弓箭手同排分(压缩, y) < 0.9
            for y in (80, 193, 241, 289, 336, 383, 431, 478)
        )


def test_模板异常不能误认(monkeypatch):
    from 模块 import 菜单重读

    monkeypatch.setattr(
        菜单重读, "_弓箭手参照", lambda: np.zeros((18, 14, 3), np.uint8)
    )
    assert 菜单重读._弓箭手同排分(研究页()[:540, 585:], 128) == 0

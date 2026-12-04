"""rc182 #3：主世界主页置信度脱离 0.70 悬崖线 & 弹窗遮罩拦截优先级单测。"""

from __future__ import annotations

import numpy as np
import pytest

from 任务流程.世界跳转.世界识别器 import 世界识别器
from 模块.检测.页面识别器 import 页面识别器, 主页HUD被遮罩变暗


class _假模板识别:
    def __init__(self, 分数映射: dict[str, float]):
        self._分数映射 = dict(分数映射)

    def 执行最佳匹配(self, 图像, 模板路径, **kwargs):
        最佳分 = 0.0
        最佳名 = 模板路径.split("|")[0]
        for 项 in str(模板路径).split("|"):
            项 = 项.strip()
            分 = self._分数映射.get(项, 0.0)
            if 分 > 最佳分:
                最佳分 = 分
                最佳名 = 项
        return (最佳分, (10, 10), 最佳名)

    def 匹配结果(self, 图像, 模板路径, **kwargs):
        分数, 坐标, _ = self.执行最佳匹配(图像, 模板路径, **kwargs)
        return (坐标[0], 坐标[1], 分数) if 分数 > 0 else (None, None, 0.0)


def _构造空白图() -> np.ndarray:
    return np.zeros((600, 800, 3), dtype=np.uint8)


def _构造带黄色按钮图(亮度: int) -> np.ndarray:
    """在主页黄色按钮区填充指定亮度（HSV V通道）的纯黄色块。"""
    import cv2

    图像 = _构造空白图()
    hsv = np.zeros((600, 800, 3), dtype=np.uint8)
    # 覆盖 _主页黄色按钮区域 中的左下战斗按钮 (10, 480, 130, 590)
    hsv[480:590, 10:130, 0] = 25
    hsv[480:590, 10:130, 1] = 220
    hsv[480:590, 10:130, 2] = 亮度
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


def test_新版主世界双强锚点连续评分脱离070悬崖(monkeypatch):
    识别器 = 世界识别器(
        _假模板识别(
            {
                "主世界圣水图标.bmp": 0.94,
                "夜世界圣水图标.bmp": 0.80,
                "夜世界圣水图标1.bmp": 0.80,
            }
        )
    )
    monkeypatch.setattr(世界识别器, "_新版战斗入口分数", classmethod(lambda cls, img: 0.95))
    monkeypatch.setattr(世界识别器, "_主世界三栏资源证据", classmethod(lambda cls, roi: True))
    monkeypatch.setattr(识别器, "_徽章颜色证据", lambda img: (1.0, 0.0))

    结果 = 识别器.识别(_构造空白图())
    assert 结果.当前世界 == "主世界"
    assert 0.82 <= 结果.主世界分数 <= 0.95
    assert "主世界三栏资源栏" in 结果.依据


def test_新版主世界高资源分连续递增有上限(monkeypatch):
    分数列表 = []
    for 主资源分 in (0.92, 0.94, 0.96, 0.98, 1.0):
        识别器 = 世界识别器(
            _假模板识别(
                {
                    "主世界圣水图标.bmp": 主资源分,
                    "夜世界圣水图标.bmp": 0.78,
                    "夜世界圣水图标1.bmp": 0.78,
                }
            )
        )
        monkeypatch.setattr(世界识别器, "_新版战斗入口分数", classmethod(lambda cls, img: 0.95))
        monkeypatch.setattr(世界识别器, "_主世界三栏资源证据", classmethod(lambda cls, roi: False))
        monkeypatch.setattr(识别器, "_徽章颜色证据", lambda img: (0.0, 0.0))
        结果 = 识别器.识别(_构造空白图())
        assert 结果.当前世界 == "主世界"
        分数列表.append(结果.主世界分数)

    assert 分数列表[0] == pytest.approx(0.78, abs=1e-4)
    assert 分数列表[-1] == pytest.approx(0.92, abs=1e-4)
    assert 分数列表 == sorted(分数列表)
    assert 分数列表[1] > 分数列表[0]


def test_单帧微弱抖动靠三独立锚点维持074(monkeypatch):
    识别器 = 世界识别器(
        _假模板识别(
            {
                "主世界圣水图标.bmp": 0.89,
                "夜世界圣水图标.bmp": 0.75,
                "夜世界圣水图标1.bmp": 0.75,
            }
        )
    )
    monkeypatch.setattr(世界识别器, "_新版战斗入口分数", classmethod(lambda cls, img: 0.95))
    monkeypatch.setattr(世界识别器, "_主世界三栏资源证据", classmethod(lambda cls, roi: True))
    monkeypatch.setattr(识别器, "_徽章颜色证据", lambda img: (1.0, 0.0))

    结果 = 识别器.识别(_构造空白图())
    assert 结果.当前世界 == "主世界"
    assert 结果.主世界分数 >= 0.74
    assert "三独立锚点交叉印证" in 结果.依据


def test_缺少三锚点印证时弱资源不抬高安全门(monkeypatch):
    识别器 = 世界识别器(
        _假模板识别(
            {
                "主世界圣水图标.bmp": 0.89,
                "夜世界圣水图标.bmp": 0.75,
                "夜世界圣水图标1.bmp": 0.75,
            }
        )
    )
    monkeypatch.setattr(世界识别器, "_新版战斗入口分数", classmethod(lambda cls, img: 0.95))
    monkeypatch.setattr(世界识别器, "_主世界三栏资源证据", classmethod(lambda cls, roi: False))
    monkeypatch.setattr(识别器, "_徽章颜色证据", lambda img: (0.0, 0.0))

    结果 = 识别器.识别(_构造空白图())
    assert 结果.主世界分数 == pytest.approx(0.56, abs=1e-4)


def test_资源栏歧义时绝不误判主世界(monkeypatch):
    识别器 = 世界识别器(
        _假模板识别(
            {
                "主世界圣水图标.bmp": 0.95,
                "夜世界圣水图标.bmp": 0.95,
                "夜世界圣水图标1.bmp": 0.95,
            }
        )
    )
    monkeypatch.setattr(世界识别器, "_新版战斗入口分数", classmethod(lambda cls, img: 0.95))
    monkeypatch.setattr(世界识别器, "_主世界三栏资源证据", classmethod(lambda cls, roi: True))
    monkeypatch.setattr(识别器, "_徽章颜色证据", lambda img: (1.0, 0.0))

    结果 = 识别器.识别(_构造空白图())
    assert 结果.当前世界 is None


def test_主页HUD被遮罩变暗时仍优先拦截为未知(monkeypatch):
    变暗图 = _构造带黄色按钮图(亮度=85)
    assert 主页HUD被遮罩变暗(变暗图) is True

    识别器 = 页面识别器(
        _假模板识别(
            {
                "主世界圣水图标.bmp": 0.96,
                "夜世界圣水图标.bmp": 0.70,
                "夜世界圣水图标1.bmp": 0.70,
            }
        )
    )
    monkeypatch.setattr(世界识别器, "_新版战斗入口分数", classmethod(lambda cls, img: 0.95))
    monkeypatch.setattr(世界识别器, "_主世界三栏资源证据", classmethod(lambda cls, roi: True))
    monkeypatch.setattr(识别器.世界识别, "_徽章颜色证据", lambda img: (1.0, 0.0))
    monkeypatch.setattr(识别器, "定位军队配置页攻击按钮", lambda img: None)

    结果 = 识别器.识别(变暗图, 战斗中=False)
    assert 结果.页面 == "未知"
    assert 结果.可信度 == 0.0
    assert any("遮罩压暗" in 项 for 项 in 结果.依据)


def test_结算页优先级高于新版高分主页(monkeypatch):
    亮图 = _构造带黄色按钮图(亮度=220)
    assert 主页HUD被遮罩变暗(亮图) is False

    识别器 = 页面识别器(
        _假模板识别(
            {
                "回营.bmp": 0.92,
                "主世界圣水图标.bmp": 0.96,
                "夜世界圣水图标.bmp": 0.70,
                "夜世界圣水图标1.bmp": 0.70,
            }
        )
    )
    monkeypatch.setattr(世界识别器, "_新版战斗入口分数", classmethod(lambda cls, img: 0.95))
    monkeypatch.setattr(世界识别器, "_主世界三栏资源证据", classmethod(lambda cls, roi: True))
    monkeypatch.setattr(识别器.世界识别, "_徽章颜色证据", lambda img: (1.0, 0.0))

    结果 = 识别器.识别(亮图, 战斗中=False)
    assert 结果.页面 == "战斗结算"

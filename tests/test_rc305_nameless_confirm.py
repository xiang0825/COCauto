"""rc305：夜世界确认窗标题只写「确定升至N级吗？」，不能当成「不是目标」拦下。

12/19 05:10 实机：大师 1/1、星空实验室 1/1 都闲着，7 个目标全被 rc298 的标题核对拦掉。
截图是那两分钟里拍的。
"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.夜世界.夜世界发育 import 夜世界发育任务
from 模块 import 名称识别

夹具 = Path(__file__).parent / "fixtures" / "rc305"


@pytest.fixture(scope="module")
def 引擎():
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def _行(名, 工期, 价, y):
    """夜世界「军队升级」菜单，位置按 05:15 截图。"""
    def 字(文, cx, cy, 宽=24):
        return [[cx - 宽, cy - 7], [cx + 宽, cy - 7], [cx + 宽, cy + 7], [cx - 宽, cy + 7]], 文, 0.97
    return [字(名, 640, y), 字(工期, 774, y), 字(价, 758, y + 14)]


菜单 = [([[680, 60], [720, 60], [720, 74], [680, 74]], "建议升级", 0.97),
      *_行("夜世界飞龙", "12小时", "1000000", 79), *_行("隐秘弓箭手", "18小时", "1 000 000", 192),
      *_行("异变亡灵", "2小时", "50000", 336)]


def _任务(图名, 引擎, 菜单页=菜单):
    图 = cv2.imdecode(np.fromfile(夹具 / f"{图名}.jpg", np.uint8), 1)
    任务 = 夜世界发育任务.__new__(夜世界发育任务)
    任务.上下文 = NS(置脚本状态=Mock(), 点击已确认安全按钮=Mock(return_value=True),
                op=NS(获取屏幕图像cv=lambda *a, **k: 图))
    任务.执行OCR识别 = lambda 区域=None: 引擎(图)[0]
    if 菜单页 is not None:
        任务._命中菜单页 = 菜单页
    return 任务


@pytest.mark.parametrize("图名, 目标, 点", [
    ("夜研究窗_隐秘弓箭手", "隐秘弓箭手", (583, 520)),
    ("夜研究窗_异变亡灵", "异变亡灵", (590, 520)),
    ("夜建筑窗_双管加农炮", "双管加农炮", (384, 522)),
    ("夜建筑窗_金矿", "金矿", (392, 524)),
])
def test_没写名字的窗对得上就能点(图名, 目标, 点, 引擎):
    是窗, 绿点, 说明 = _任务(图名, 引擎)._识别直接升级确认弹窗(目标)
    assert 是窗 and 绿点, 说明
    assert abs(绿点[0] - 点[0]) <= 20 and abs(绿点[1] - 点[1]) <= 20


@pytest.mark.parametrize("图名, 目标", [
    ("夜建筑窗_金矿", "双管加农炮"),              # 窗里写着别的建筑
    ("夜研究窗_隐秘弓箭手", "异变亡灵"),           # 价格、工期跟那一行不同
    ("夜研究窗_异变亡灵", "隐秘弓箭手"),
    ("夜研究窗_隐秘弓箭手", "夜世界飞龙"),          # 价格一样、工期不同
    ("夜研究窗_隐秘弓箭手", "炸弹兵"),            # 菜单里没有这一行
])
def test_对不上的照样不点(图名, 目标, 引擎):
    是窗, 绿点, 说明 = _任务(图名, 引擎)._识别直接升级确认弹窗(目标)
    assert 是窗 and 绿点 is None and "不符" in 说明


def test_没有菜单记录就不放行(引擎):
    assert _任务("夜研究窗_隐秘弓箭手", 引擎, None)._识别直接升级确认弹窗("隐秘弓箭手")[1] is None


def _框(文, x, y):
    return [[x - 40, y - 10], [x + 40, y - 10], [x + 40, y + 10], [x - 40, y + 10]], 文, 0.98


def test_只有确定升至才算没写名字():
    assert 名称识别.标题没写名字([_框("确定升至10级吗？", 400, 46)])
    for 题 in ("升至11级？", "将雷电飞龙升至11级？", "升级加成："):
        assert not 名称识别.标题没写名字([_框(题, 400, 46)])
    assert not 名称识别.标题没写名字([_框("确定升至10级吗？", 400, 46), _框("将飞龙升至11级？", 400, 70)])


@pytest.mark.parametrize("文, 秒", [("18小时电", 64800), ("1天12小时", 129600), ("4时时", 14400), ("8小时", 28800),
                                  ("升级时间2小时", 7200), ("30分", 1800), ("快", None)])
def test_工期换秒(文, 秒):
    assert 名称识别._工期秒(文) == 秒


def test_看不出是金币圣水就不点(引擎):
    任务 = _任务("夜建筑窗_金矿", 引擎)
    图 = 任务.上下文.op.获取屏幕图像cv()
    图[490:560, 434:476] = (40, 200, 120)              # 图标换成绿色（宝石）
    assert 任务._识别直接升级确认弹窗("金矿")[1] is None


@pytest.mark.parametrize("夹", ["rc298/工人全忙要宝石.jpg", "night_wall_gem_fill_dialog_rc176.png"])
def test_要宝石的真窗不算金币圣水(夹, 引擎):
    图 = cv2.resize(cv2.imdecode(np.fromfile(夹具.parent / 夹, np.uint8), 1), (800, 600))
    行 = [(框, 文, 分) for 框, 文, 分 in 引擎(图)[0] if 360 <= sum(p[1] for p in 框) / 4 <= 410]
    assert 行
    下移 = [([[p[0], p[1] + 140] for p in 框], "250", 0.9) for 框, _, _ in 行]
    挪 = np.zeros_like(图)
    挪[140:] = 图[:-140]
    assert not 名称识别.花的是金币或圣水(挪, 下移)


# ---------- 先找大本营 ----------

def _发育(monkeypatch, 页们, 提交结果, 上限=1_500_000):
    """页们：每次打开菜单看到的几屏。提交结果：名字 → (成功, 说明)。"""
    from 任务流程.夜世界 import 夜世界发育 as 模块

    任务 = 夜世界发育任务.__new__(夜世界发育任务)
    库 = NS(获取最新完整状态=lambda: NS(状态数据={"夜世界资源": {"储罐参考上限": {"金币": 上限}}}), 更新状态=Mock())
    任务.数据库 = 库
    任务.上下文 = NS(置脚本状态=Mock(), 账号模式="新手号", 设置=NS(), 停止事件=None, 数据库=库)
    位 = NS(屏=0)
    任务._查询建筑大师状态 = lambda: (1, 1)
    任务._公共_打开建造菜单并切换标签 = lambda *a, **k: setattr(位, "屏", 0) or (True, 页们[0])
    任务._公共_快速滑动建造菜单 = lambda *a, **k: setattr(位, "屏", min(位.屏 + 1, len(页们) - 1))
    任务._公共_识别建造菜单 = lambda *a, **k: 页们[位.屏]
    任务._公共_包含危险词 = lambda *a: False
    任务._公共_关闭建造菜单 = Mock()
    任务._收尾关闭残留面板 = Mock()
    任务._公共_点击建造菜单安全点 = Mock(return_value=True)
    试过 = []
    任务._尝试提交目标升级 = lambda 名, **k: 试过.append(名) or 提交结果.get(名, (False, f"{名} 资源不足"))
    monkeypatch.setattr(模块, "规划夜世界发育", lambda 档: {"建筑队列": ["建筑大师大本营", "多管迫击炮", "箭塔"]})
    monkeypatch.setattr(模块.日常公共, "读取任务记录", lambda *a: {})
    monkeypatch.setattr(模块.日常公共, "写入任务记录", lambda *a: None)
    monkeypatch.setattr("模块.菜单重读.局部重读", lambda 自, ocr, 队列: ocr)
    return 任务, 试过


页1 = _行("多管迫击炮", "1天12小时", "1200000", 140) + _行("双管加农炮", "12小时", "900000", 250)
页2 = _行("箭塔", "4小时", "250000", 140)
页3 = _行("建筑大师大本营", "1天12小时", "1200000", 140) + _行("地雷", "1小时", "25000", 250)


def test_大本营在第三页也先升它(monkeypatch):
    任务, 试过 = _发育(monkeypatch, [页1, 页2, 页3], {"建筑大师大本营": (True, "已提交")})
    assert 任务.执行夜世界升级(强制=True) is True
    assert 试过 == ["建筑大师大本营"]


def test_大本营差一点钱就等_不升别的(monkeypatch):
    任务, 试过 = _发育(monkeypatch, [页1, 页2, 页3], {})
    assert 任务.执行夜世界升级(强制=True) is False
    assert 试过 == ["建筑大师大本营"]


def test_仓库装不下大本营的价就先升别的(monkeypatch):
    任务, 试过 = _发育(monkeypatch, [页1, 页2, 页3], {"多管迫击炮": (True, "已提交")}, 上限=1_000_000)
    assert 任务.执行夜世界升级(强制=True) is True
    assert 试过[:2] == ["建筑大师大本营", "多管迫击炮"]


def test_菜单里没有大本营就照旧(monkeypatch):
    任务, 试过 = _发育(monkeypatch, [页1, 页2], {"多管迫击炮": (True, "已提交")})
    assert 任务.执行夜世界升级(强制=True) is True
    assert 试过 == ["多管迫击炮"]

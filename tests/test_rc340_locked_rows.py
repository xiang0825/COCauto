"""rc340：夜世界研究菜单里锁着的兵种不再点开（12/22 14:36 实机截图）。"""
from pathlib import Path

import cv2
import numpy as np

from 任务流程.夜世界.夜世界发育 import 去掉锁着的行
from 模块.检测.OCR识别器 import 安全OCR引擎

夹具 = Path(__file__).resolve().parent / "fixtures" / "rc340"


def _读菜单():
    图 = cv2.imdecode(np.fromfile(夹具 / "夜研究菜单_三行锁着.png", np.uint8), 1)
    底 = np.zeros((600, 800, 3), np.uint8)
    底[:, 585:] = 图
    返回 = 安全OCR引擎()(底)
    return list((返回[0] if isinstance(返回, tuple) else 返回) or [])


def test_锁着的三行拿掉_能研究的四行还在():
    剩下, 锁着 = 去掉锁着的行(_读菜单())
    文 = "".join(str(项[1]) for 项 in 剩下)
    assert len(锁着) >= 2        # 兵名可能漏读一个，但锁行一定要全没了
    assert "升级至" not in 文 and not any(字 in 文 for 字 in ("野蛮", "隐秘", "暗夜"))
    assert "加农炮战车" in 文 and "炸弹兵" in 文 and 文.count("000") >= 4


def test_没有锁行时原样返回_坏数据不报错():
    行 = [[[[600, 100], [660, 100], [660, 116], [600, 116]], "炸弹兵", 0.9], [None, "升级至6级", 0.9]]
    assert 去掉锁着的行(行) == (行, [])


def test_账本按标准名存_清除时认得同一个(tmp_path):
    from 模块 import 托管决策脑

    托管决策脑.批量同步建造菜单升级中项目("主世界", "建筑", [("写箭女皇", 37620), ("大守护者", 6)], 根目录=tmp_path)
    assert 托管决策脑.在升名单("主世界", "建筑", 根目录=tmp_path) == {"弓箭女皇"}   # 还剩 6 秒的当它快好了
    assert 托管决策脑.在升名单("夜世界", "建筑", 根目录=tmp_path) == set()
    托管决策脑.清除进行中项目("主世界", "建筑", "写箭女皇", 根目录=tmp_path)
    assert 托管决策脑.在升名单("主世界", "建筑", 根目录=tmp_path) == set()


def test_目标英雄都在升级就不翻英雄殿堂_有一个空着照常翻(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from 任务流程.建筑升级.寻找建筑 import 寻找建筑
    from 模块 import 托管决策脑

    说 = []
    任务 = SimpleNamespace(上下文=SimpleNamespace(_托管巡检根目录=tmp_path, 置脚本状态=说.append))
    托管决策脑.批量同步建造菜单升级中项目("主世界", "建筑", [("写箭女皇", 37620), ("飞盾战神", 82000)], 根目录=tmp_path)
    assert 寻找建筑._英雄都在升级(任务, ["飞盾战神", "弓箭女皇"]) is True
    assert "不用翻英雄殿堂" in 说[-1]
    assert 寻找建筑._英雄都在升级(任务, ["飞盾战神", "大守护者"]) is False

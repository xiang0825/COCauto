"""rc385：刚开的村庄里，树散在整块草地上；清不起就别一棵棵点。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 清理障碍物 as 清

夹 = Path(__file__).parent / "fixtures" / "home_th2_gem_row.jpg"


def 新村():
    return cv2.resize(cv2.imdecode(np.fromfile(str(夹), np.uint8), 1), (800, 600))


def test_盖着雪的树和树桩都找得到_石头和建筑不找():
    点们 = 清.查找新村障碍物(新村())
    for 树 in ((187, 265), (583, 323), (544, 374), (278, 382), (596, 219), (487, 431), (234, 359)):
        assert any(abs(x - 树[0]) <= 8 and abs(y - 树[1]) <= 10 for x, y in 点们), 树
    for 石头 in ((643, 272), (189, 312), (286, 421)):
        assert not any(abs(x - 石头[0]) <= 10 and abs(y - 石头[1]) <= 10 for x, y in 点们), 石头
    assert not any(330 <= x <= 490 and 210 <= y <= 330 for x, y in 点们)            # 中间那几座建筑
    assert not any(清._新村界面上(x, y) for x, y in 点们) and len(点们) <= 24


def test_不是草地的画面什么都不找():
    assert 清.查找新村障碍物(np.full((600, 800, 3), (60, 200, 150), np.uint8)) == []
    assert 清.查找新村障碍物(None) == []


@pytest.mark.parametrize("本, 用新的", [(2, True), (5, True), (6, False), (19, False), (None, False)])
def test_五本以前才用新村庄的找法(monkeypatch, 本, 用新的):
    from 模块 import 账号档案

    monkeypatch.setattr(账号档案, "自己几本", lambda 目录=None: 本)
    monkeypatch.setattr(清, "查找新村障碍物", lambda 图, 最多数量: "新")
    monkeypatch.setattr(清, "查找障碍物候选点", lambda 图, 最多数量: "旧")
    assert 清.查找主世界障碍物(None) == ("新" if 用新的 else "旧")


def test_标题只有一个树字也认_别的带树的不乱认():
    assert 清.判断障碍物名称("树")[0] and 清.判断障碍物名称("樹")[0]
    assert not 清.判断障碍物名称("圣诞树")[0] and not 清.判断障碍物名称("石头")[0]


def test_连着三个清不起就停_半天后再来(monkeypatch):
    记, 点 = {}, []

    class 上:
        数据库 = object()
        设置 = None

        def 置脚本状态(self, 话):
            记.setdefault("话", []).append(话)

        def 脚本延时(self, 毫秒):
            pass

        def 点击已确认安全按钮(self, x, y, **_):
            点.append((x, y))
            return True
    monkeypatch.setattr(清, "_截图", lambda 上下文: 新村())
    monkeypatch.setattr(清, "_读文字", lambda *_: [("树", (400, 400))])
    monkeypatch.setattr(清, "_世界入口位置", lambda *_: None)
    monkeypatch.setattr(清, "查找安全移除按钮", lambda 图, 字: (None, "移除费用显示红色（资源不足），跳过"))
    monkeypatch.setattr(清, "_安全取消选中", lambda *_, **__: True)
    monkeypatch.setattr(清.日常公共, "读取任务记录", lambda 库, 键: {})
    monkeypatch.setattr(清.日常公共, "写入任务记录", lambda 库, 键, 值: 记.__setitem__("值", 值))
    monkeypatch.setattr(清, "_是主世界主页", lambda *_: True)
    monkeypatch.setattr(清, "查找主世界障碍物", lambda 图, 最多数量=24: [(100 + 40 * 序, 300) for 序 in range(3, 12)])
    assert 清.清理障碍物(上()) is True
    assert len(点) == 3 and any("清不起" in 话 for 话 in 记["话"])
    assert 记["值"]["下次检查时间"] > 清.time.time() + 5 * 3600


@pytest.mark.parametrize("本, 价, 留", [(2, "250", False), (2, "1 000", True), (2, "7500", True), (4, "1000", False), (19, "7500", False), (2, "", False)])
def test_刚开村庄太贵的先不清(monkeypatch, 本, 价, 留):
    from 模块 import 账号档案

    monkeypatch.setattr(账号档案, "自己几本", lambda 目录=None: 本)
    monkeypatch.setattr(清.日常公共, "合并储罐上限", lambda 上下文, 上限: {"圣水": 4000 if 本 == 2 else 100_000})
    字 = [("树干", (400, 400)), (价, (401, 437)), ("移除", (402, 499))]
    assert bool(清._太贵先留着(None, 字, (402, 499))) is 留

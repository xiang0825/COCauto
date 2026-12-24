"""rc387：没到本数的事不去找，低本升级一两分钟就完，工人全空着就接着升同一样。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 每日领取
from 模块 import 账号档案
from 线程.自动化机器人 import 自动化机器人


@pytest.mark.parametrize("本,做", [
    (2, ["main_star_bonus", "main_resource"]),
    (4, ["main_star_bonus", "main_resource", "night_star_bonus", "night_resource"]),
    (19, ["event", "main_star_bonus", "ranked_battle", "main_resource", "night_star_bonus", "night_resource"]),
    (None, ["event", "main_star_bonus", "ranked_battle", "main_resource", "night_star_bonus", "night_resource"]),
])
def test_hosting_skips_what_this_town_hall_does_not_have(monkeypatch, 本, 做):
    from 数据库 import 任务数据库

    monkeypatch.setattr(账号档案, "自己几本", lambda: 本)
    monkeypatch.setattr(任务数据库, "任务开关已打开", lambda 设置, 键: True)
    assert 自动化机器人._全包要做的(NS(), set()) == 做
    assert "main_resource" not in 自动化机器人._全包要做的(NS(), {"main_resource"})
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库 = NS()
    assert 机._现在有得做("night_resource", {}, NS()) == ("night_resource" in 做)      # AI 排活、换号参谋都问这里
    assert bool(每日领取.还没解锁("capital_raid")) == (本 in (2, 4))


@pytest.mark.parametrize("空闲,总数,升得到", [(2, 2, True), (1, 2, False), (0, 0, False)])
def test_same_name_again_once_every_builder_is_free(monkeypatch, 空闲, 总数, 升得到):
    import 任务流程.建筑升级 as 升模
    from 模块 import 刷墙工人, 升级验收, 本级进度

    class 假找:
        def __init__(self, 上下文, 名单, *a, **k):
            self.名单, self.当前建筑, self.安全跳过 = list(名单), None, False

        def __getattr__(self, 名):
            return None

        def 执行(self):
            self.当前建筑 = self.名单[0] if self.名单 else None
            return bool(self.当前建筑)

    monkeypatch.setattr(升模, "寻找建筑", 假找)
    monkeypatch.setattr(本级进度, "去掉大本营", lambda 名单, *_: 名单)
    monkeypatch.setattr(刷墙工人, "该留", lambda *a: False)
    monkeypatch.setattr(升级验收, "暂缓", lambda *a: True)            # 刚提交过同名的
    monkeypatch.setattr(升模, "更新工人状态任务", lambda *a: NS(执行=lambda: True, 是否有空闲工人=lambda: True))
    升了 = []
    monkeypatch.setattr(升模, "升级普通建筑任务", lambda 上, 名: NS(执行=lambda: 升了.append(名) or False, 安全跳过=False))
    上 = NS(置脚本状态=Mock(), 设置=NS(建筑升级检查间隔=0), 账号模式="大号", 页面恢复失败=False, 获取模板识别器=lambda: None,
            数据库=NS(获取最新完整状态=lambda: NS(状态数据={})))
    务 = 升模.建筑升级任务(上, 指定建筑覆盖=["训练营"], 启用建议覆盖=False)
    for 名 in ("_清理残留研究目标页", "_刷新最新工人快照", "_关掉误开的升级窗", "_写入建筑执行摘要", "记录失败", "_请求建筑任务退避", "_升级提交后确认主世界"):
        setattr(务, 名, Mock(return_value=True))
    务._英雄保留限制 = lambda *_: ""
    务.最新工人状态 = {"空闲": 空闲, "总数": 总数}
    务.执行()
    assert 升了 == (["训练营"] if 升得到 else [])


def test_cross_glued_to_a_red_roof_still_finds_the_tick():
    from 任务流程.夜世界.摆放新建筑 import 找摆放按钮

    图 = cv2.imdecode(np.fromfile(str(Path(__file__).parent / "fixtures" / "account" / "home_place_wall_red_roof.jpg"), np.uint8), cv2.IMREAD_COLOR)
    红叉, 绿勾 = 找摆放按钮(图)
    assert abs(红叉[0] - 349) <= 2 and abs(绿勾[0] - 370) <= 2 and abs(绿勾[1] - 271) <= 3
    图[255:290, 362:385] = 图[300:335, 260:283]              # 绿勾换成草地：不能还说有
    assert 找摆放按钮(图) is None

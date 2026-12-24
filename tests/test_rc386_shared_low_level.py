"""rc386：低本经验所有号一起用；翻菜单到底先比画面，不再多认两遍字。"""
from __future__ import annotations

import json

import numpy as np

from 任务流程.建筑升级 import 寻找建筑
from 模块.学习 import 地面打法, 小村子对手, 战斗档案


def test_a_new_account_starts_with_what_the_last_one_learned(tmp_path, monkeypatch):
    场 = {"地面打法": {"几边": "打一边", "铺开": "铺半边"}, "星数": 0, "摧毁率": 20, "自己几本": 2, "部署比例": 100, "村子大小": 21000, "兵力": 20}
    行 = [{**场, "账号": "acc_a"}] * 6 + [{"账号": "default", "星数": 3, "摧毁率": 100, "阵容": "飞龙x10"}]
    (tmp_path / 战斗档案.文件名).write_text("".join(json.dumps(项, ensure_ascii=False) + "\n" for 项 in 行), encoding="utf-8")
    monkeypatch.setattr(战斗档案, "当前账号键", lambda: "acc_b")
    assert 战斗档案.读取(tmp_path) == []                    # 战绩还是各记各的
    经验 = 战斗档案.低本经验(tmp_path)
    assert len(经验) == 6                                   # 大号的飞龙场次不混进来
    assert 小村子对手.打不打([], 21000, 2, 20, 1)[0] and not 小村子对手.打不打(经验, 21000, 2, 20, 1)[0]
    assert 地面打法.成绩(经验, "铺开", 2)["铺半边"][0] == 6 and 地面打法.成绩(经验, "铺开", 9)["铺半边"][0] == 0


def test_menu_that_did_not_move_is_the_end():
    图 = np.random.default_rng(1).integers(0, 255, (440, 200, 3), np.uint8)
    跳字 = 图.copy()
    跳字[100:112, 150:180] = 255                            # 倒计时跳了一下
    assert 寻找建筑._菜单没动(图, 跳字)
    assert not 寻找建筑._菜单没动(图, np.roll(图, 80, axis=0))
    assert not 寻找建筑._菜单没动(None, 图) and not 寻找建筑._菜单没动(图, None)


def test_lineup_choice_does_not_travel_between_accounts(tmp_path):
    from types import SimpleNamespace as NS

    from 模块 import 多账号隔离 as 隔

    设 = NS(阵容预设="飞龙气球狂暴", 玩家标签="", 不闲研究优先级=[], 不闲建筑优先级=[])
    库 = NS(获取设置=lambda: 设, 保存设置=lambda *a, **k: None, 获取最新完整状态=lambda: NS(状态数据={}), 更新状态=lambda *a: None)
    隔._保存数据库槽快照("acc_big", 库, 设, 基础根=tmp_path)
    隔._恢复或重置数据库槽快照("acc_small", 库, 设, 基础根=tmp_path)
    assert 设.阵容预设 == "自定义勾选"
    设.阵容预设 = "全野蛮人"
    隔._保存数据库槽快照("acc_small", 库, 设, 基础根=tmp_path)
    隔._恢复或重置数据库槽快照("acc_big", 库, 设, 基础根=tmp_path)
    assert 设.阵容预设 == "飞龙气球狂暴"


def test_old_snapshot_without_lineup_keeps_the_real_one(tmp_path):
    """rc386 以前的快照没记阵容：老号第一次换回来，用它上次真正配的那套，不能清成「自定义勾选」。"""
    from types import SimpleNamespace as NS

    from 模块 import 多账号隔离 as 隔

    def 换到(状态, 现在用的):
        目录 = tmp_path / "账号分档" / "acc_old"
        目录.mkdir(parents=True, exist_ok=True)
        (目录 / "运行状态快照.json").write_text(json.dumps({"状态": 状态, "设置": {"玩家标签": ""}}, ensure_ascii=False), encoding="utf-8")
        设 = NS(阵容预设=现在用的, 玩家标签="", 不闲研究优先级=[], 不闲建筑优先级=[])
        库 = NS(获取设置=lambda: 设, 保存设置=lambda *a, **k: None, 获取最新完整状态=lambda: NS(状态数据={}), 更新状态=lambda *a: None)
        隔._恢复或重置数据库槽快照("acc_old", 库, 设, 基础根=tmp_path)
        return 设.阵容预设

    assert 换到({"自动配兵": {"预设": "飞龙气球狂暴"}}, "全野蛮人") == "飞龙气球狂暴"
    练 = {"日常任务记录": {"adaptive_army_explorer": {"主世界": {"锁定最佳": "雷龙气球"}}}}
    assert 换到(练, "全野蛮人") == "雷龙气球"
    assert 换到({}, "全野蛮人") == "自定义勾选"            # 自己什么都没记过：也不能拿上一个号的来用


def test_other_town_halls_do_not_push_out_or_mix_in():
    场 = lambda 本, 星, 大小=21000: {"地面打法": {"铺开": "铺半边"}, "星数": 星, "摧毁率": 20, "自己几本": 本, "部署比例": 100, "村子大小": 大小, "兵力": 20}
    两本的 = [场(2, 0)] * 6
    后来的 = [{**场(9, 3), "村子大小": None}] * 900
    assert not 小村子对手.打不打(两本的 + 后来的, 21000, 2, 20, 1)[0]
    assert 地面打法.成绩(两本的 + 后来的, "铺开", 2)["铺半边"][0] == 6
    没写几本 = [{**场(2, 0), "自己几本": None}] * 6
    assert 小村子对手.打不打(没写几本, 21000, 2, 20, 1)[0] and 地面打法.成绩(没写几本, "铺开", 2)["铺半边"][0] == 0

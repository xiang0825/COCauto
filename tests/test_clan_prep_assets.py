"""离线核对部落竞赛、部落战准备文件、安全骨架与核对脚本（不碰模拟器）。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from 任务流程.日常 import 部落战

根 = Path(__file__).resolve().parents[1]


def _读JSON(相对路径: str) -> dict:
    return json.loads((根 / 相对路径).read_text(encoding="utf-8"))


def test_部落战校准过了_要不要打仍由用户自己开_别的红线全关():
    """12/23 用真图校准好、用户点头后打开第二道锁；第一道锁（用户设置）默认必须是关。"""
    from 数据库.任务数据库 import 玩家设置
    from 任务流程.日常 import 部落战进攻

    数据 = _读JSON("资源/日常/部落战.json")
    assert 数据["calibrated"] is True and 数据["启用自动进攻"] is True
    assert 部落战进攻.还缺什么(数据) == []
    assert 玩家设置().是否自动打部落战 is False
    assert 数据["启用联赛自动进攻"] is False
    安全 = 数据["安全规则"]
    for 键 in ("允许修改参战状态", "允许报名或退出联赛", "允许部落聊天发言", "允许请求部落战援军", "允许花宝石或真钱"):
        assert 安全[键] is False
    # W1 锚点与已实测代码常量一致
    锚点 = 数据["W1_已实测只读锚点"]
    assert tuple(锚点["主页图标点击点"]) == 部落战.图标坐标
    assert tuple(锚点["地图回营点"]) == 部落战.回营坐标
    assert tuple(锚点["地图横幅区域"]) == 部落战.横幅区域
    for 相对 in ("img/部落战/部落战.png", "img/部落战/部落联赛.png", "img/部落战地图/对战详细信息.png"):
        assert (根 / 相对).is_file()


def test_部落竞赛与活动日历关键条目齐全():
    配置 = _读JSON("资源/活动/部落竞赛.json")
    assert 配置["已校准"] is True
    for 名 in 配置["必需模板"]:
        路径们 = 配置["模板"][名]["路径"]
        assert 路径们 and all((根 / "资源/活动" / 相对).is_file() for 相对 in 路径们)
    assert "部落竞赛/面板标题_简体.png" in 配置["模板"]["面板标题"]["路径"]

    日历 = _读JSON("资源/活动/活动日历.json")
    编号们 = {项["id"]: 项 for 项 in 日历["活动"]}
    assert 编号们["2026-12-clan-games"]["开始"] == "2026-12-22T08:00:00Z"
    assert 编号们["2026-12-clan-games"]["结束"] == "2026-12-28T08:00:00Z"
    assert 编号们["2026-12-clan-games"]["领奖截止"] == "2027-01-04T08:00:00Z"
    assert 编号们["2027-01-cwl"]["自动执行"] is False


def test_准备核对脚本可运行并报出待补项():
    结果 = subprocess.run(
        [sys.executable, str(根 / "scripts/核对竞赛与部落战准备.py")],
        cwd=根,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert 结果.returncode == 0, 结果.stdout + 结果.stderr
    assert "硬错误 0 项" in 结果.stdout
    assert "开启按钮_简体.png" in 结果.stdout
    assert "开始按钮_简体.png" in 结果.stdout
    assert "资源/日常/部落战.json" in 结果.stdout
    assert "PASS 简体竞赛面板(rc167) / 面板标题" in 结果.stdout

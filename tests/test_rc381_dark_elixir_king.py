"""R176：黑油满仓花不完，留着刷墙的那个先去升王（12/24 02:07 副号，飞盾战神在升，黑油还是一直满着溢出）。"""
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 任务流程.日常.保持不闲 import 保持不闲任务
from 数据库.任务数据库 import 任务数据库
from 模块 import 刷墙工人, 托管决策脑, 账号档案, 账号模式, 预告

号 = {项["名"]: 编 for 编, 项 in 账号档案.编号表().items() if 项.get("村") == "主世界"}


def _条(名, 类, 完=None):
    return 账号档案.条目(号[名], 名, 类, "主世界", 40, 上限=60, 完成时间=完)


@pytest.fixture
def 境(tmp_path, monkeypatch):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    设 = 库.获取设置()
    设.账号模式, 设.是否保持实验室工人不闲, 设.满仓自动顺手刷墙 = 账号模式.新手号, True, True
    设.不闲建筑优先级, 设.排位部落战保留英雄数 = ["兵营", "弓箭女皇", "野蛮人之王"], 2
    库.保存设置(设)
    库.更新状态("工人状态", {"空闲工人": 1, "工人总数": 5, "更新时间": time.time()})
    库.更新状态("家乡资源", {"金币": 4_000_000, "圣水": 5_000_000, "黑油": 320_000, "识别成功": True})
    库.更新状态("储罐容量档案", {"主世界": {"黑油": {"上限": 320_000}}})
    刷墙工人.记一笔(库, "刷墙")
    条们 = [_条("弓箭女皇", "英雄"), _条("野蛮人之王", "英雄"), _条("飞盾战神", "英雄"), _条("亡灵王子", "英雄"), _条("兵营", "建筑")]
    monkeypatch.setattr(账号档案, "读取最新", lambda *a, **k: 账号档案.档案("#A", int(time.time()), 16, 9, 条们))
    monkeypatch.setattr(预告, "要花多少", lambda 名, *a: ("圣水", 5_250_000) if 名 == "兵营" else ("黑油", 37_000))
    c = NS(数据库=库, 设置=设, 账号模式=账号模式.新手号, _托管巡检根目录=tmp_path, 置脚本状态=Mock(),
           请求任务计划等待=Mock(), 停止事件=None, 页面恢复失败=False, 条们=条们, 根=tmp_path)
    c.任务 = 保持不闲任务(c)
    c.任务._托管自救启用 = lambda: True
    c.任务._出门前先刷墙 = Mock()
    c.任务._先找哪个 = lambda 类, 队列: ""
    return c


队 = ["兵营", "飞盾战神", "弓箭女皇", "野蛮人之王"]
在 = lambda 名: _条(名, "英雄", time.time() + 86400)


def test_黑油满着_只放王出去_已经在升一个也去(境):
    assert 境.任务._黑油满先升王(队) == ["飞盾战神", "弓箭女皇", "野蛮人之王"]
    境.条们[2] = 在("飞盾战神")
    assert 境.任务._黑油满先升王(队) == ["弓箭女皇", "野蛮人之王"]


def test_黑油没满_买不起_两个王在升_都照旧留着刷墙(境, monkeypatch):
    境.数据库.更新状态("家乡资源", {"金币": 1, "圣水": 1, "黑油": 280_000, "识别成功": True})
    assert 境.任务._黑油满先升王(队) == []
    境.数据库.更新状态("家乡资源", {"金币": 1, "圣水": 1, "黑油": 320_000, "识别成功": True})
    monkeypatch.setattr(预告, "要花多少", lambda *a: ("黑油", 330_000))
    assert 境.任务._黑油满先升王(队) == []
    monkeypatch.setattr(预告, "要花多少", lambda *a: ("", 0))            # 不知道价钱：不白跑
    assert 境.任务._黑油满先升王(队) == []
    monkeypatch.setattr(预告, "要花多少", lambda *a: ("黑油", 37_000))
    境.条们[2], 境.条们[3] = 在("飞盾战神"), 在("亡灵王子")
    assert 境.任务._黑油满先升王(队) == []


def test_账本里有王在升也算(境, monkeypatch):
    monkeypatch.setattr(托管决策脑, "读取档案", lambda *a, **k: {"进行中项目": {
        序: {"名称": 名, "世界": "主世界", "类别": "建筑", "预计完成时间戳": time.time() + 86400} for 序, 名 in enumerate(("野蛮人之王", "飞盾战神"))}})
    assert 境.任务._黑油满先升王(队) == []


def test_部落战要留王就不去(境):
    境.任务._现在不能再升王 = lambda: True
    assert 境.任务._黑油满先升王(队) == []


def _跑(境, 王升成):
    叫过 = []

    def 建筑类(c, 指定建筑覆盖=None, 启用建议覆盖=None, 只做短活=False, 先找="", 不留刷墙=False):
        def 执行():
            叫过.append((list(指定建筑覆盖), bool(不留刷墙), bool(只做短活)))
            升 = ["弓箭女皇"] if 不留刷墙 and 王升成 else []
            if 升:
                c.数据库.更新状态("工人状态", {"空闲工人": 0, "工人总数": 5, "更新时间": time.time()})
            c._最近建筑升级结果 = {"状态": "成功" if 升 else "跳过", "原因": "", "已升级": 升, "资源不足": []}
            return True
        return NS(执行=执行)

    境.任务.建筑任务类 = 建筑类
    assert 境.任务.执行工人段() is True
    return 叫过


def test_升成了就不再找短活(境):
    境.条们[2] = 在("飞盾战神")
    assert _跑(境, True) == [(["弓箭女皇", "野蛮人之王"], True, False)]
    assert any("黑油满了花不完" in str(调.args[0]) for 调 in 境.置脚本状态.call_args_list)
    assert 境.任务._出门前先刷墙.called


def test_没升成照旧接短活_一小时内不再翻(境):
    叫过 = _跑(境, False)
    assert 叫过[0][1] and not any(留 for _, 留, _ in 叫过[1:]) and any(短 for *_, 短 in 叫过[1:])
    assert not any(留 for _, 留, _ in _跑(境, False))

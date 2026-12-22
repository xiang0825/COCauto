"""rc181 C1 + C3 单元测试：官方活动日历、轻量化活动期判断与只读日志提醒。"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from 任务流程.活动 import 活动日历
from 任务流程.活动.部落竞赛 import 加载配置, 是墙类任务, 部落竞赛任务
from 任务流程.日常 import 都城突袭
from 线程.自动化机器人 import 自动化机器人


def test_calendar_json_load_and_malformed_fallback():
    # 1) 仓库内置 2026-12 静态活动日历可正常加载
    内置日历 = 活动日历.加载活动日历()
    assert isinstance(内置日历, dict)
    assert len(内置日历.get("活动") or []) >= 3

    # 2) 文件缺失、JSON 损坏、空列表均安全返回 无配置 且不抛异常
    临时目录 = Path(tempfile.mkdtemp(prefix="coc-cal-"))
    缺失 = 临时目录 / "不存在.json"
    assert 活动日历.加载活动日历(路径=缺失) is None
    assert 活动日历.当前活动状态("部落竞赛", 路径=缺失).状态 == "无配置"
    assert 活动日历.获取待提醒活动列表(路径=缺失) == []

    损坏 = 临时目录 / "损坏.json"
    损坏.write_text("{坏掉的json", encoding="utf-8")
    assert 活动日历.加载活动日历(路径=损坏) is None
    assert 活动日历.当前活动状态("部落竞赛", 路径=损坏).状态 == "无配置"

    空表 = 临时目录 / "空.json"
    空表.write_text(json.dumps({"版本": 1, "活动": []}), encoding="utf-8")
    assert 活动日历.当前活动状态("部落竞赛", 路径=空表).状态 == "无配置"

    # 3) 日历跨月过期（例如 2027-01 未更新）平滑降级为 无配置
    assert (
        活动日历.当前活动状态(
            "部落竞赛",
            datetime(2027, 1, 10, 12, 0, tzinfo=timezone.utc),
        ).状态
        == "无配置"
    )


def _造部落竞赛任务(时刻: datetime, *, 活动日历配置: dict | None = None):
    点击记录 = []
    日志 = []
    状态存储 = {}

    class _假库:
        def 获取最新完整状态(self):
            return SimpleNamespace(状态数据=dict(状态存储))

        def 更新状态(self, 键, 值):
            状态存储[键] = dict(值)

    上下文 = SimpleNamespace(
        数据库=_假库(),
        设置=SimpleNamespace(
            是否部落竞赛接任务=True,
            部落竞赛检查间隔分钟=30,
            部落竞赛任务白名单=["掠夺金币"],
            部落竞赛动态配兵模式="关闭",
            部落竞赛个人积分上限=4000,
        ),
        点击=lambda x, y, **k: (点击记录.append((x, y)), True)[1],
        滑动屏幕=lambda *_a, **_k: None,
        脚本延时=lambda *_a, **_k: None,
        置脚本状态=lambda 文本: 日志.append(str(文本)),
        停止事件=None,
        页面恢复失败=False,
    )
    配置 = 加载配置()
    任务 = 部落竞赛任务(
        上下文,
        配置=配置,
        时钟=lambda: 1000.0,
        现在=lambda: 时刻,
        活动日历=活动日历配置,
    )
    return 任务, 点击记录, 日志, 状态存储


def test_clan_games_skips_panel_outside_calendar_window():
    # 12-10（非竞赛期）：0 次点击、不打开活动列表并写入长冷却
    任务非期, 点击非期, 日志非期, 存储非期 = _造部落竞赛任务(
        datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    )
    流程被调用 = []
    任务非期._流程 = lambda: (流程被调用.append(True), "入口不存在")[1]

    assert 任务非期.执行() is True
    assert 点击非期 == []
    assert 流程被调用 == []
    assert any("非部落竞赛活动期" in 条 and "跳过打开活动列表" in 条 for 条 in 日志非期)
    记录 = 存储非期.get("部落竞赛检查记录") or {}
    assert 记录.get("结果") == "非活动期"
    assert float(记录.get("下次检查时间", 0)) - float(记录.get("时间", 0)) >= 30 * 60

    # 12-23（竞赛期内）：正常进入面板流程
    任务期内, _点击期内, _日志期内, _存储期内 = _造部落竞赛任务(
        datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    )
    期内进入流程 = []
    任务期内._是主世界主页 = lambda: True
    任务期内._回到主页 = lambda: True
    任务期内._流程 = lambda: (期内进入流程.append(True), "已有任务")[1]
    任务期内.缺少的模板 = lambda: []

    assert 任务期内.执行() is True
    assert 期内进入流程 == [True]


def test_clan_games_wall_blacklist_preserved_with_calendar():
    # 竞赛期内确认日历命中“进行中”，同时拆墙/城墙/墙壁任务仍被永久拉黑
    状态 = 活动日历.当前活动状态(
        "部落竞赛", datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    )
    assert 状态.状态 == "进行中"
    for 墙文本 in ("摧毁100块城墙", "破坏墙壁", "拆墙挑战", "摧毁50段墙"):
        assert 是墙类任务(墙文本) is True
    assert 是墙类任务("任意文本", 类型="拆墙") is True


def test_capital_raid_calendar_override_and_default_fallback():
    # 1) 无特例时沿用默认 UTC 周五 07:00 ~ 周一 07:00
    空日历 = {"版本": 1, "活动": []}
    assert 都城突袭.是否突袭周末(
        datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc), 日历=空日历
    ) is True
    assert 都城突袭.是否突袭周末(
        datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc), 日历=空日历
    ) is False

    # 2) 有覆盖当周的都城突袭特例窗口时按特例生效（假设顺延至周六 07:00 ~ 周二 07:00）
    特例日历 = {
        "版本": 1,
        "活动": [
            {
                "id": "2026-12-raid-special",
                "类型": "都城突袭",
                "名称": "特例突袭周末",
                "开始": "2026-12-05T07:00:00Z",
                "结束": "2026-12-08T07:00:00Z",
                "自动执行": True,
            }
        ],
    }
    # 周五 08:00 在默认规则下是突袭周末，但特例覆盖了本周且未开始 -> False
    assert 都城突袭.是否突袭周末(
        datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc), 日历=特例日历
    ) is False
    # 周一 10:00 在默认规则下已结束，但在特例窗口内 -> True
    assert 都城突袭.是否突袭周末(
        datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc), 日历=特例日历
    ) is True


def test_c3_craft_event_reminder_logged_once_never_clicks():
    机器人 = object.__new__(自动化机器人)
    日志 = []
    点击次数 = []
    状态存储 = {}

    class _假库:
        def 获取最新完整状态(self):
            return SimpleNamespace(状态数据=dict(状态存储))

        def 更新状态(self, 键, 值):
            状态存储[键] = dict(值)

    上下文 = SimpleNamespace(
        数据库=_假库(),
        置脚本状态=lambda 文本: 日志.append(str(文本)),
        点击=lambda *_a, **_k: (点击次数.append(1), True)[1],
    )

    时刻1 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    时刻2 = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)

    # 首轮、同日二轮、跨日三轮均只提醒一次（按活动 id 去重），且 0 次点击
    首次 = 机器人._检查活动日历提醒(上下文, 首轮=True, 现在=时刻1)
    二轮 = 机器人._检查活动日历提醒(上下文, 首轮=False, 现在=时刻1)
    跨日 = 机器人._检查活动日历提醒(上下文, 首轮=False, 现在=时刻2)

    assert "2026-12-craft-event" in 首次
    assert 二轮 == []
    assert 跨日 == []
    制作提醒日志 = [条 for 条 in 日志 if "冬季制作活动" in 条]
    assert len(制作提醒日志) == 1
    assert "绝不会自动兑换" in 制作提醒日志[0]
    assert 点击次数 == []


def test_clan_games_post_event_claim_period_keeps_reminder_without_clicking():
    # 12-29（本月领奖期）与 2027-01-02（跨月领奖期）均判定 已结束 + 可领奖=True
    for 时刻 in (
        datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc),
        datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc),
    ):
        状态 = 活动日历.当前活动状态("部落竞赛", 时刻)
        assert 状态.状态 == "已结束"
        assert 状态.可领奖 is True
        assert 状态.距领奖截止秒 is not None and 状态.距领奖截止秒 > 0

        任务, 点击记录, 日志, 存储 = _造部落竞赛任务(时刻)
        流程调用 = []
        任务._流程 = lambda: (流程调用.append(True), "入口不存在")[1]

        assert 任务.执行() is True
        assert 点击记录 == []
        assert 流程调用 == []
        assert any("可以领奖了" in 条 and "不会点领奖" in 条 for 条 in 日志)
        assert (存储.get("部落竞赛检查记录") or {}).get("已提醒领奖") == 时刻.strftime("%Y-%m")


def test_calendar_unmatched_fallback_probe_flag_controls_clan_games():
    # 1) 未命中时回退探测=True：无匹配配置时回退原探测流程
    允许回退日历 = {"版本": 1, "未命中时回退探测": True, "活动": []}
    任务回退, _点击1, _日志1, _存储1 = _造部落竞赛任务(
        datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc),
        活动日历配置=允许回退日历,
    )
    进入流程1 = []
    任务回退._是主世界主页 = lambda: True
    任务回退._回到主页 = lambda: True
    任务回退._流程 = lambda: (进入流程1.append(True), "已有任务")[1]
    任务回退.缺少的模板 = lambda: []
    assert 任务回退.执行() is True
    assert 进入流程1 == [True]

    # 2) 未命中时回退探测=False：无匹配配置时不回退探测、0 点击直接跳过
    关闭回退日历 = {"版本": 1, "未命中时回退探测": False, "活动": []}
    状态 = 活动日历.当前活动状态(
        "部落竞赛",
        datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc),
        日历=关闭回退日历,
    )
    assert 状态.状态 == "无配置"
    assert 状态.允许回退探测 is False

    任务不回退, 点击2, 日志2, _存储2 = _造部落竞赛任务(
        datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc),
        活动日历配置=关闭回退日历,
    )
    进入流程2 = []
    任务不回退._流程 = lambda: (进入流程2.append(True), "已有任务")[1]
    assert 任务不回退.执行() is True
    assert 点击2 == []
    assert 进入流程2 == []
    assert any("已关闭未命中回退探测" in 条 for 条 in 日志2)


def test_本机时间没带时区时按本机时区比_不能当成UTC():
    """rc334：日历写 08:00Z（北京 16:00）开赛，12/22 早上 8 点起就每 20 分钟白查一次入口。"""
    开赛 = datetime(2026, 12, 22, 8, 0, tzinfo=timezone.utc)
    日历 = {"版本": 1, "活动": [{"类型": "部落竞赛", "名称": "x", "开始": "2026-12-22T08:00:00Z",
                              "结束": "2026-12-28T08:00:00Z"}]}
    for 差小时, 要进 in ((-1, False), (1, True)):
        本机 = datetime.fromtimestamp(开赛.timestamp() + 差小时 * 3600)     # 程序平时用的就是不带时区的本机时间
        任务, _点击, _日志, _存储 = _造部落竞赛任务(本机, 活动日历配置=日历)
        进了 = []
        任务._是主世界主页 = 任务._回到主页 = lambda: True
        任务._流程 = lambda: (进了.append(True), "已有任务")[1]
        任务.缺少的模板 = lambda: []
        任务.执行()
        assert bool(进了) is 要进, 差小时

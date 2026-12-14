"""托管新顺序（清障→收金矿/日常→工人升级→研究所计时升级→刷资源）、
冬季雪地障碍物识别与托管巡检日志/未运行截图留证的回归测试。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from 数据库.任务数据库 import 任务数据库
from 任务流程.日常 import 日常公共, 清理障碍物
from 任务流程.日常.保持不闲 import 保持不闲任务, 任务键 as 不闲键
from 模块 import 托管巡检日志, 账号接管, 账号档案, 账号模式
from 线程.自动化机器人 import 自动化机器人


def test_解析剩余时长秒_覆盖简繁英多种格式():
    assert 托管巡检日志.解析剩余时长秒("1天12小时") == 36 * 3600
    assert 托管巡检日志.解析剩余时长秒("2天3小時") == (2 * 24 + 3) * 3600
    assert 托管巡检日志.解析剩余时长秒("5小时20分钟") == 5 * 3600 + 20 * 60
    assert 托管巡检日志.解析剩余时长秒("45分钟") == 45 * 60
    assert 托管巡检日志.解析剩余时长秒("1d 6h") == 30 * 3600
    assert 托管巡检日志.解析剩余时长秒("3h 15m") == 3 * 3600 + 15 * 60
    assert 托管巡检日志.解析剩余时长秒([[[0, 0]], "雷电飞龙", 0.99]) is None
    assert 托管巡检日志.解析剩余时长秒([([[0, 0]], "升级中"), ([[0, 0]], "12小时30分钟")]) == 12 * 3600 + 30 * 60
    assert 托管巡检日志.解析剩余时长秒("花费500宝石") is None


def test_升级与研究账本_资源不足记录与实验室临近完工唤醒(tmp_path):
    现在 = 1_700_000_000.0
    托管巡检日志.记录工人状态(2, 5, 根目录=tmp_path, 现在=现在)
    托管巡检日志.记录资源快照({"金币": 500_000, "圣水": 600_000, "黑油": 10_000}, 根目录=tmp_path, 现在=现在)
    托管巡检日志.记录资源不足(
        "建筑", "兵营", 原因="工人空闲但资源不足",
        当前资源={"金币": 500_000, "圣水": 600_000, "黑油": 10_000},
        根目录=tmp_path, 现在=现在,
    )

    # 资源未显著增长：不唤醒
    可查, _ = 托管巡检日志.检查资源不足是否可复查({"金币": 550_000, "圣水": 620_000, "黑油": 10_500}, 根目录=tmp_path)
    assert 可查 is False

    # 刷资源后金币涨了 30 万：立即唤醒复查
    可查, 说明 = 托管巡检日志.检查资源不足是否可复查({"金币": 800_000, "圣水": 620_000, "黑油": 10_500}, 根目录=tmp_path)
    assert 可查 is True
    assert "兵营" in 说明

    # 提交研究并记录耗时（2 小时）
    提交 = 托管巡检日志.记录升级提交("研究", "飞龙", 耗时秒=7200, 根目录=tmp_path, 现在=现在)
    assert 提交["预计耗时秒"] == 7200
    assert 提交["预计完成时间戳"] == 现在 + 7200

    # 1 小时后：尚未临近完工
    临近, _, 剩余 = 托管巡检日志.检查实验室是否临近完工(根目录=tmp_path, 现在=现在 + 3600)
    assert 临近 is False
    assert 剩余 == 3600.0

    # 距完工仅剩 3 分钟（<= 5 分钟提前窗口）：立刻唤醒验收
    临近, 提示, 剩余 = 托管巡检日志.检查实验室是否临近完工(根目录=tmp_path, 现在=现在 + 7020)
    assert 临近 is True
    assert "飞龙" in 提示
    assert 剩余 == 180.0

    # 实验室空闲验收：确认上一项研究已完成
    刚完工 = 托管巡检日志.记录实验室已空闲(根目录=tmp_path, 现在=现在 + 7250)
    assert 刚完工 is not None
    assert 刚完工["目标"] == "飞龙"
    账本 = 托管巡检日志.读取账本(tmp_path)
    assert 账本["实验室追踪"]["上次验收状态"] == "已确认完工"


def test_托管巡检日志_未运行截图留证与轮次覆盖审计(tmp_path):
    假图 = np.full((600, 800, 3), 120, dtype=np.uint8)
    ctx = SimpleNamespace(
        _托管巡检根目录=tmp_path,
        _当前任务轮次=1,
        _本轮巡检事件=[],
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a: 假图),
    )
    事件 = 托管巡检日志.记录巡检事件(
        ctx,
        阶段="托管内政",
        任务键="clear_obstacles",
        任务名="清理障碍物",
        状态="无候选",
        原因="外围未检出障碍物",
        需要截图=True,
        截图节流秒=0,
    )
    assert 事件["截图路径"]
    assert Path(事件["截图路径"]).exists()

    审计 = 托管巡检日志.记录轮次覆盖审计(
        ctx,
        轮次=1,
        计划顺序=["keep_busy", "main_resource", "night_resource"],
        本轮状态映射={
            "keep_busy": {"状态": "已复用前置结果", "原因": "本轮前置已覆盖"},
            "main_resource": {"状态": "跳过(满仓冷却)", "原因": "满仓冷却中"},
            # night_resource 缺失 -> 应记为未运行并自动留图
        },
        任务名称映射={"keep_busy": "实验室和工人不闲", "main_resource": "主世界刷资源", "night_resource": "夜世界刷资源"},
        根目录=tmp_path,
    )
    assert 审计["异常未运行数"] == 1
    assert 审计["异常未运行"][0]["任务键"] == "night_resource"

    jsonl行 = (tmp_path / "托管巡检" / "巡检记录.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(jsonl行) == 2
    审计事件 = json.loads(jsonl行[-1])
    assert 审计事件["状态"] == "存在未运行项"
    assert 审计事件["截图路径"] and Path(审计事件["截图路径"]).exists()
    摘要文本 = (tmp_path / "托管巡检" / "巡检摘要.log").read_text(encoding="utf-8")
    assert "夜世界刷资源" in 摘要文本


def test_清理障碍物支持冬季雪地草坪并能找到外围灌木丛():
    # 构造 800x600 冬季雪地场景（浅白蓝雪地背景 + 外环暗绿灌木丛）
    hsv = np.zeros((600, 800, 3), dtype=np.uint8)
    hsv[:, :, 0] = 102  # 浅蓝白雪地
    hsv[:, :, 1] = 28
    hsv[:, :, 2] = 228
    # 在右侧外环草地坐标 (625, 290) 放一团暗绿灌木丛（避开左侧聊天栏与商人帐篷区）
    hsv[275:305, 610:640, 0] = 58
    hsv[275:305, 610:640, 1] = 175
    hsv[275:305, 610:640, 2] = 95
    bgr = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

    候选 = 清理障碍物.查找障碍物候选点(bgr, 最多数量=5)
    assert len(候选) >= 1
    assert any(abs(x - 625) <= 20 and abs(y - 290) <= 20 for x, y in 候选)
    # 左侧聊天抽屉拉手 (82, 284) 与商人帐篷 (146, 277) 必须在排除区内
    assert 清理障碍物._在排除区内(82, 284) is True
    assert 清理障碍物._在排除区内(146, 277) is True
    assert 清理障碍物._在排除区内(720, 300) is True
    # 标题区域不得把 y=435 按钮上的费用数字当作标题
    点, _ = 清理障碍物.查找安全移除按钮(
        np.full((600, 800, 3), 200, dtype=np.uint8),
        [("灌木丛", (400, 395)), ("2000", (400, 440)), ("移除", (400, 510))],
    )
    assert 点 == (400, 510)


def test_保持不闲冷却中_实验室临近完工或资源增长时自动唤醒(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    设置 = 库.获取设置()
    设置.账号模式 = 账号模式.新手号
    设置.不闲检查间隔分钟 = 60
    库.保存设置(设置)
    库.更新状态("家乡资源", {"金币": 900_000, "圣水": 800_000, "黑油": 20_000, "识别成功": True})
    日常公共.写入任务记录(库, 不闲键, {"下次检查时间": time.time() + 3000})

    ctx = SimpleNamespace(
        数据库=库,
        设置=设置,
        账号模式=账号模式.新手号,
        _托管巡检根目录=tmp_path,
        置脚本状态=Mock(),
        请求任务计划等待=Mock(),
    )
    任务 = 保持不闲任务(ctx)
    # 没有任何临近完工或资源不足记录 -> 正常处于冷却
    assert 任务.冷却中() is True

    # 记录 2 分钟后实验室即将完工 -> 立刻解除冷却唤醒复查
    托管巡检日志.记录升级提交("研究", "飞龙", 耗时秒=120, 根目录=tmp_path)
    assert 任务.冷却中() is False


def test_托管前置内政按用户指定顺序执行_大号模式不受影响(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    设置 = 库.获取设置()
    设置.账号模式 = 账号模式.新手号
    设置.是否自动清理障碍物 = True
    设置.是否保持实验室工人不闲 = True
    设置.是否自动收宝库 = False
    设置.是否自动领战令免费奖励 = False
    设置.是否自动领成就宝石 = False
    设置.是否自动指派免费帮手 = False
    设置.是否自动铸造活动 = False
    设置.是否自动领商人免费货品 = False
    设置.是否自动升级英雄装备 = False
    设置.是否自动请求增援 = False
    设置.是否每天读活动列表 = False
    库.保存设置(设置)

    执行轨迹: list[str] = []

    实例 = 自动化机器人.__new__(自动化机器人)
    实例.数据库 = 库
    实例.停止事件 = threading.Event()
    实例._进入并确认主世界 = Mock(return_value=True)
    实例._断线时恢复游戏连接 = Mock(return_value=True)
    实例._主世界收集资源 = Mock(side_effect=lambda _ctx: (执行轨迹.append("2_收金矿"), True)[1])

    假图 = np.zeros((600, 800, 3), dtype=np.uint8)
    ctx = SimpleNamespace(
        数据库=库,
        设置=设置,
        账号模式=账号模式.新手号,
        _托管巡检根目录=tmp_path,
        _当前任务轮次=1,
        _本轮巡检事件=[],
        页面恢复失败=False,
        停止事件=实例.停止事件,
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a: 假图),
        置脚本状态=Mock(),
        请求任务计划等待=Mock(),
    )

    假保持不闲 = SimpleNamespace(
        冷却中=Mock(return_value=False),
        执行工人段=Mock(side_effect=lambda: (执行轨迹.append("3_工人升级"), True)[1]),
        执行研究段=Mock(side_effect=lambda: (执行轨迹.append("4_研究所升级"), True)[1]),
        记录完成=Mock(),
    )

    def 假清障(_ctx):
        执行轨迹.append("1_清理障碍物")
        _ctx._最近障碍物清理结果 = {"状态": "成功", "原因": "已清理灌木丛"}
        return True

    def 假日常(_ctx, *_a, **_kw):
        执行轨迹.append("2b_免费日常")
        return 0

    with patch("任务流程.日常.清理障碍物.清理障碍物", side_effect=假清障), \
         patch("任务流程.日常.每日领取.顺手做一遍", side_effect=假日常), \
         patch("线程.自动化机器人.更新家乡资源状态任务", return_value=SimpleNamespace(执行=lambda: True)), \
         patch("任务流程.日常.保持不闲.保持不闲任务", return_value=假保持不闲):
        assert 实例._执行托管前置内政(ctx, object(), 1) is True

    assert 执行轨迹 == ["1_清理障碍物", "2_收金矿", "2b_免费日常", "3_工人升级", "4_研究所升级"]
    assert ctx._本轮托管前置已完成保持不闲 is True

    # 随后外层任务计划遇到 keep_busy / hero / building / research 时直接复用结果，不重复开面板
    for 键 in ("keep_busy", "hero", "building", "research"):
        ok, 满 = 实例._执行任务计划项(键, ctx, object())
        assert ok is True and 满 is False
    assert 假保持不闲.执行工人段.call_count == 1
    assert 假保持不闲.执行研究段.call_count == 1

    # 托管推荐顺序应把 keep_busy 放在第一位
    原始 = json.dumps({
        "tag": "#TEST", "timestamp": int(time.time()),
        "buildings": [{"data": 1000001, "lvl": 14, "cnt": 1}],
        "buildings2": [{"data": 1000034, "lvl": 5, "cnt": 1}],
    })
    档 = 账号档案.解析(原始)
    计划 = 账号接管.生成接管计划(档, 模式=账号模式.新手号)
    assert 计划["执行配置"]["推荐任务顺序"][0] == "keep_busy"


def test_建造菜单展开态允许建筑扫描滑动选中与红X关闭():
    from 任务流程.建筑升级.寻找建筑 import 寻找建筑, 建筑查找模式

    滑动调用 = []
    安全点击调用 = []
    ctx = SimpleNamespace(
        停止事件=threading.Event(),
        _最近点击页面结果=SimpleNamespace(页面="建造菜单展开"),
        _宝石保护已触发=False,
        _内存保护已触发=False,
        页面恢复失败=False,
        输入前安全检查=Mock(return_value=True),  # 模拟关闭X护栏拦截普通点击
        点击=Mock(return_value=False),
        点击已确认安全按钮=Mock(side_effect=lambda x, y, **kw: (安全点击调用.append((x, y)), True)[1]),
        脚本延时=Mock(),
        置脚本状态=Mock(),
        op=SimpleNamespace(设备=SimpleNamespace(滑动=lambda p1, p2, 时长毫秒=900: (滑动调用.append((p1, p2)), True)[1])),
    )

    任务 = 寻找建筑.__new__(寻找建筑)
    任务.上下文 = ctx
    # 1) 建造菜单展开态下，面板内垂直滚动不再被关闭X护栏误拒
    assert 任务._执行新版建造面板滑动((700, 440), (700, 140)) is True
    assert len(滑动调用) == 1
    # 2) 选中经 OCR 确认的建造面板条目改走点击已确认安全按钮，不再被关闭X护栏误拒
    assert 任务.选中建筑(610, 220, 740, 250) is True
    assert len(安全点击调用) == 1

    # 3) 混合队列首项为普通建筑时，先找普通建筑不因英雄入口误置页面恢复失败
    任务2 = 寻找建筑.__new__(寻找建筑)
    任务2.上下文 = SimpleNamespace(页面恢复失败=False, 置脚本状态=Mock())
    任务2.查找模式 = 建筑查找模式.指定建筑
    任务2.建筑列表 = ["兵营", "法术工厂", "大守护者"]
    任务2.找建筑循环 = Mock(return_value=True)
    任务2._寻找指定英雄 = Mock(return_value=False)
    assert 任务2.执行() is True
    任务2.找建筑循环.assert_called_once()
    任务2._寻找指定英雄.assert_not_called()


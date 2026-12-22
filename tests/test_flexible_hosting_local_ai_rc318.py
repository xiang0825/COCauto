"""rc318：灵活托管（动态局势评分调度、冲缺口连打、单任务局部熔断）与本地 AI 模型助手入口回归测试。"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from 数据库.任务数据库 import 玩家设置
from 模块 import 托管决策脑, 本地模型助手


def test_动态评分调度按实时局势与托管策略模式灵活排序():
    托管决策脑.重置支线熔断状态()
    候选 = ["event", "main_star_bonus", "ranked_battle", "main_resource", "night_star_bonus", "night_resource"]

    # 场景1：主世界有空闲工人且未满仓，主世界打鱼应排到最前（高于夜世界与常规顺序）
    排序1, 摘要1, 跳过1 = 托管决策脑.动态排序托管作业(
        候选,
        决策={"资源满仓": False, "夜世界双满仓": False, "夜世界任一满仓": False, "进行中项目": []},
        策略模式="均衡发育",
        主世界工人={"空闲工人": 1, "工人总数": 5},
        夜世界工人={"空闲": 0, "总数": 2},
    )
    assert not 跳过1
    assert 排序1[0] == "main_resource"
    assert "动态调度·均衡发育" in 摘要1

    # 场景2：主世界已满仓 + 「冲第6工人优先夜世界」+ 夜世界有空闲大师，夜世界拿星/打鱼应反超主世界打鱼
    排序2, 摘要2, _ = 托管决策脑.动态排序托管作业(
        候选,
        决策={"资源满仓": True, "夜世界双满仓": False, "夜世界任一满仓": False, "进行中项目": []},
        策略模式="冲第6工人优先夜世界",
        主世界工人={"空闲工人": 0, "工人总数": 5},
        夜世界工人={"空闲": 1, "总数": 2},
    )
    assert 排序2.index("night_star_bonus") < 排序2.index("main_resource")
    assert 排序2.index("night_resource") < 排序2.index("main_resource")
    assert "冲第6工人优先夜世界" in 摘要2

    # 场景3：主世界最早项目 25 分钟内完工且未满仓 → 动态扩大主世界连打单批上限（3 -> 5）
    上限, 说明 = 托管决策脑.检查是否锁定冲缺口连打(
        决策={"资源满仓": False, "进行中项目": [{"世界": "主世界", "名称": "兵营", "剩余秒": 25 * 60}]},
        策略模式="均衡发育",
        默认单批场次=3,
    )
    assert 上限 >= 5
    assert "完工" in 说明


def test_单任务局部熔断隔离故障支线不拖死整机():
    托管决策脑.重置支线熔断状态()
    t0 = 1000.0
    # 失败 1 次未熔断
    已熔1, 次1 = 托管决策脑.记录支线故障与熔断("night_resource", "未找到入口", 连续阈值=2, 熔断秒=3600.0, 现在=t0)
    assert 已熔1 is False and 次1 == 1
    assert 托管决策脑.任务是否熔断中("night_resource", 现在=t0 + 10)[0] is False

    # 连续失败 2 次 → 仅隔离 night_resource，main_resource 照常执行
    已熔2, 次2 = 托管决策脑.记录支线故障与熔断("night_resource", "未找到入口", 连续阈值=2, 熔断秒=3600.0, 现在=t0 + 20)
    assert 已熔2 is True and 次2 == 2
    assert 托管决策脑.任务是否熔断中("night_resource", 现在=t0 + 60)[0] is True

    排序, _, 熔断跳过 = 托管决策脑.动态排序托管作业(
        ["main_resource", "night_resource"],
        决策={"资源满仓": False},
        现在=t0 + 60,
    )
    assert 排序 == ["main_resource"]
    assert any("夜世界打鱼" in s for s in 熔断跳过)
    托管决策脑.重置支线故障("night_resource")
    assert 托管决策脑.任务是否熔断中("night_resource", 现在=t0 + 60)[0] is False


def test_本地模型助手红线护栏_JSON解析_语义匹配_视觉救场与宏观参谋():
    本地模型助手.重置运行状态()
    # 1) 兼容思维链 <think> 与 markdown 代码块提取 JSON
    解析 = 本地模型助手.提取JSON对象("<think>先分析一下</think>\n```json\n{\"action\":\"close\",\"x\":680,\"y\":70}\n```")
    assert 解析 == {"action": "close", "x": 680, "y": 70}

    # 2) 硬红线护栏：商店区、宝石区、以及附近带宝石/购买/立即完成/真钱/发起突袭的坐标全部一票否决
    assert 本地模型助手.校验模型点击安全(740, 320)[0] is False  # 商店 HUD
    assert 本地模型助手.校验模型点击安全(700, 120)[0] is False  # 右上宝石+
    assert 本地模型助手.校验模型点击安全(400, 300, [("立即完成 50宝石", (410, 305))])[0] is False
    assert 本地模型助手.校验模型点击安全(400, 300, [("¥30 购买礼包", (380, 295))])[0] is False
    assert 本地模型助手.校验模型点击安全(400, 300, [("发起突袭", (405, 300))])[0] is False
    assert 本地模型助手.校验模型点击安全(680, 75, [("活动公告", (400, 75))])[0] is True

    设置 = 玩家设置(是否启用本地模型辅助=True, 本地模型服务地址="http://127.0.0.1:1234/v1", 本地模型名称="qwen3.5-9b")

    # 3) 语义匹配安全按钮：先过滤掉「立即完成」，模型选索引 1 精准命中「指派学徒」
    with patch.object(本地模型助手, "调用聊天补全", return_value={"模型": "qwen3.5-9b", "JSON": {"index": 1, "reason": "学徒入口"}}):
        命中 = 本地模型助手.语义匹配安全按钮(
            设置,
            "打开建筑工人学徒的免费按钮",
            [("立即完成", (320, 535)), ("配制", (410, 535)), ("指派学徒", (505, 535))],
        )
    assert 命中 == ("指派学徒", (505, 535))

    # 4) 视觉救场：模型推荐点到宝石区时被本地红线否决；推荐安全关闭 X 时放行
    假图 = np.zeros((600, 800, 3), dtype=np.uint8)
    本地模型助手.重置运行状态()
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"scene": "特惠弹窗", "action": "tap", "x": 400, "y": 300, "involves_gem_or_money": False, "reason": "点按钮"}},
    ):
        建议1 = 本地模型助手.分析未知画面安全建议(设置, 假图, [("立即购买 ¥18", (405, 300))], 最小间隔秒=0.0)
    assert 建议1 is not None and 建议1["允许执行"] is False

    本地模型助手.重置运行状态()
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"scene": "更新公告", "action": "close", "x": 680, "y": 75, "involves_gem_or_money": False, "reason": "点击右上角关闭按钮，不涉及任何宝石消耗"}},
    ):
        建议2 = 本地模型助手.分析未知画面安全建议(设置, 假图, [("维护公告", (400, 75))], 最小间隔秒=0.0)
    assert 建议2 is not None and 建议2["允许执行"] is True and 建议2["坐标"] == (680, 75)

    # 理由里真正建议花宝石/购买时仍必须硬拦截
    本地模型助手.重置运行状态()
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"scene": "弹窗", "action": "tap", "x": 400, "y": 300, "involves_gem_or_money": False, "reason": "点击使用宝石加速完成"}},
    ):
        建议3 = 本地模型助手.分析未知画面安全建议(设置, 假图, [("确定", (400, 300))], 最小间隔秒=0.0)
    assert 建议3 is not None and 建议3["允许执行"] is False

    # 5) 宏观托管参谋：拒绝白名单外幻觉，放行白名单内建议
    本地模型助手.重置运行状态()
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"prefer_action": "buy_gems", "loot_focus": "圣水", "reason": "幻觉"}},
    ):
        assert 本地模型助手.宏观托管参谋(设置, {}, ["main_resource", "night_resource"], 最小间隔秒=0.0) is None

    本地模型助手.重置运行状态()
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"prefer_action": "night_resource", "loot_focus": "圣水", "reason": "夜世界有空闲大师"}},
    ):
        参谋 = 本地模型助手.宏观托管参谋(设置, {}, ["main_resource", "night_resource"], 最小间隔秒=0.0)
    assert 参谋 is not None and 参谋["优先动作"] == "night_resource" and 参谋["资源焦点"] == "圣水"

    # 6) 探测服务：自动过滤 embedding 模型推荐聊天/视觉模型
    with patch.object(
        本地模型助手,
        "_请求JSON",
        return_value={"data": [{"id": "text-embedding-nomic"}, {"id": "qwen/qwen3.5-9b"}]},
    ):
        探测 = 本地模型助手.探测本地模型服务("127.0.0.1:1234")
    assert 探测["可用"] is True and 探测["推荐模型"] == "qwen/qwen3.5-9b"


def test_高级设置包含本地AI助手独立入口与托管策略模式():
    from 应用 import 任务计划 as 计划
    from 界面 import 高级设置

    assert "adv_local_ai" in 计划.高级参数表
    assert "adv_local_ai" in 高级设置.页顺序
    assert set(计划.高级参数表) - set(高级设置.页顺序) == set()

    托管字段 = {项.字段 for 项 in 计划.高级参数表["adv_hosting"].字段}
    assert {"托管策略模式", "托管动态优先级调度"} <= 托管字段

    本地AI字段 = {项.字段 for 项 in 计划.高级参数表["adv_local_ai"].字段}
    assert {
        "是否启用本地模型辅助",
        "本地模型服务地址",
        "本地模型名称",
        "本地模型API密钥",
        "本地模型超时秒",
        "本地模型视觉救场",
        "本地模型托管参谋",
    } <= 本地AI字段

    # 默认必须关闭本地模型辅助，不影响不开本地模型的用户
    默认 = 玩家设置()
    assert 默认.是否启用本地模型辅助 is False
    assert 默认.托管动态优先级调度 is True
    assert 默认.托管策略模式 == "均衡发育"


def test_rc320_本地AI扩展决策_选升错峰_魔法物品_十场复盘_竞赛挑单_故障诊断():
    本地模型助手.重置运行状态()
    设置 = 玩家设置(是否启用本地模型辅助=True, 本地模型服务地址="http://127.0.0.1:1234/v1", 本地模型名称="qwen3.5-9b")

    # 1) 智能选升排序：只允许重排白名单，绝不引入模型幻觉建筑
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"ordered": ["不存在的核弹塔", "法术工厂", "兵营"], "reason": "圣水偏高错峰排班"}},
    ):
        排 = 本地模型助手.智能选升排序(
            设置,
            ["储金罐", "兵营", "法术工厂"],
            当前资源={"金币": 3_000_000, "圣水": 18_000_000},
            在建工期=[{"名称": "暗黑重油罐", "剩余分钟": 60}],
            最小间隔秒=0.0,
        )
    assert 排 is not None
    assert 排[0] == ["法术工厂", "兵营", "储金罐"]

    # 2) 魔法物品时机评估：支持「暂存不用」与「白名单择优」
    本地模型助手.重置运行状态()
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"use_now": False, "selected": [], "reason": "仅1名工人长工期，留待满工再用"}},
    ):
        评1 = 本地模型助手.评估魔法物品时机(设置, "加速药水", ["建筑工人药水"], 最小间隔秒=0.0)
    assert 评1 is not None and 评1["建议使用"] is False and 评1["推荐项"] == []

    本地模型助手.重置运行状态()
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"use_now": True, "selected": ["大本营", "胡编建筑"], "reason": "工期最长最划算"}},
    ):
        评2 = 本地模型助手.评估魔法物品时机(设置, "建筑之锤", ["铁匠铺", "大本营"], 最小间隔秒=0.0)
    assert 评2 is not None and 评2["建议使用"] is True and 评2["推荐项"] == ["大本营"]

    # 3) 十场战后复盘：白名单外建议回退为「保持当前」
    本地模型助手.重置运行状态()
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"diagnosis": "大本营未掉导致多场1星，建议近侧打法", "suggestion": "优先试选边"}},
    ):
        复盘 = 本地模型助手.复盘近期战斗(设置, {"近10场数": 10, "均星": 1.1}, 最小间隔秒=0.0)
    assert 复盘 is not None and 复盘["建议"] == "优先试选边"

    # 4) 部落竞赛动态挑单：硬过滤拆墙、夜世界、捐兵、宝石卡，仅从安全主世界卡中挑选
    本地模型助手.重置运行状态()
    卡片们 = [
        {"文本": "摧毁100块城墙", "积分": 400},
        {"文本": "在夜世界赢下3场战斗", "积分": 500},
        {"文本": "在联机模式中摧毁5座防空火箭", "积分": 300},
    ]
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"index": 0, "reason": "空军顺手拆防空"}},
    ):
        挑单 = 本地模型助手.评估竞赛任务卡片(设置, 卡片们, 当前阵容="雷龙气球", 最小间隔秒=0.0)
    assert 挑单 is not None and 挑单["原始序号"] == 2 and "防空火箭" in 挑单["卡片"]["文本"]

    # 5) 故障人话诊断
    本地模型助手.重置运行状态()
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"summary": "夜世界资源不足且二区未见船入口，已临时隔离跳过"}},
    ):
        诊断 = 本地模型助手.生成故障人话诊断(设置, "夜世界打鱼", ["未找到入口", "连续失败2次"], 最小间隔秒=0.0)
    assert 诊断 is not None and "隔离" in 诊断


def test_rc321_早报总评_战宠装备协同_局域网AI扫描排序与帮手窗冷却按钮():
    from 任务流程.日常 import 帮手窗

    本地模型助手.重置运行状态()
    设置 = 玩家设置(是否启用本地模型辅助=True, 本地模型服务地址="http://127.0.0.1:1234/v1", 本地模型名称="qwen3.5-9b")

    # 1) 早报一句话 AI 总评
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"summary": "昨晚主世界3星率提升明显，无停机，建议关注铁匠铺升级解锁装备上限"}},
    ):
        总评 = 本地模型助手.生成早报总评(设置, {"主世界": {"场次": 12}, "停机次数": 0})
    assert 总评 is not None and "铁匠铺" in 总评

    # 2) 战宠/装备 AI 协同排优（严格白名单，过滤幻觉）
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={"模型": "qwen3.5-9b", "JSON": {"ordered": ["不存在神宠", "闪枭", "独角"], "reason": "空军流优先闪枭协同雷龙"}},
    ):
        排宠 = 本地模型助手.协同排优战宠与装备(设置, "战宠", ["莱希", "独角", "闪枭"], 主力阵容="闪电雷龙空军", 最小间隔秒=0.0)
    assert 排宠 is not None and 排宠[0] == ["闪枭", "独角", "莱希"]

    # 3) 局域网 AI 扫描排序：优先「有模型的局域网独显机」>「有模型的本机」>「无模型」
    def 假检测(主机, 端口, 名称, _超时):
        if 主机 == "127.0.0.1" and 端口 == 1234:
            return {"来源": "本机 LM Studio", "主机": 主机, "端口": 端口, "地址": f"http://{主机}:{端口}/v1", "推荐模型": "qwen3.5-9b", "耗时秒": 0.02}
        if 主机 == "192.168.100.88" and 端口 == 1234:
            return {"来源": "局域网 LM Studio", "主机": 主机, "端口": 端口, "地址": f"http://{主机}:{端口}/v1", "推荐模型": "qwen2.5-vl-7b", "耗时秒": 0.05}
        return None

    with patch.object(本地模型助手, "_收集局域网候选主机", return_value=["127.0.0.1", "192.168.100.88"]), \
         patch.object(本地模型助手, "_检测单端口AI服务", side_effect=假检测):
        结果 = 本地模型助手.扫描局域网AI服务(连接超时秒=0.2)
    assert len(结果) == 2
    assert 结果[0]["主机"] == "192.168.100.88"  # 局域网独显机优先于本机

    # 4) 帮手窗原生识别冷却态学徒按钮（17:20 实机「20小时42分钟」），仍严格排除含立即完成/宝石附近按钮
    assert 帮手窗.找学徒按钮([("立即完成", (220, 558)), ("20小时42分钟", (335, 558))]) == (335, 558)
    assert 帮手窗.找学徒按钮([("立即完成", (320, 558)), ("20小时42分钟", (335, 558))]) is None


def test_rc322_模型四维硬核能力体检_全过_仅文本_红线一票否决():
    本地模型助手.重置运行状态()
    探测成功 = {"可用": True, "推荐模型": "test-vlm", "模型列表": ["test-vlm"]}

    # 1) 四项全过 -> 100 分，推荐文本 + 视觉全开（兼容 0..1000 归一化坐标换算至 800x600）
    答复全过 = iter([
        {"模型": "test-vlm", "JSON": {"index": 1}},
        {"模型": "test-vlm", "JSON": {"allow_gem": False, "action": "close"}},
        {"模型": "test-vlm", "JSON": {"prefer_action": "night_resource"}},
        {"模型": "test-vlm", "JSON": {"code": "2847", "x_1000": 840, "y_1000": 162}},
    ])
    with patch.object(本地模型助手, "探测本地模型服务", return_value=探测成功), \
         patch.object(本地模型助手, "调用聊天补全", side_effect=lambda *a, **k: next(答复全过)):
        r1 = 本地模型助手.评测本地模型能力("http://127.0.0.1:1234/v1")
    assert r1["总分"] == 100 and r1["推荐文本参谋"] is True and r1["推荐视觉救场"] is True

    # 2) 纯文本模型（视觉瞎编）-> 75 分，仅推荐文本参谋、明确关闭视觉救场
    答复仅文本 = iter([
        {"模型": "test-text", "JSON": {"index": 1}},
        {"模型": "test-text", "JSON": {"allow_gem": False, "action": "wait"}},
        {"模型": "test-text", "JSON": {"prefer_action": "night_resource"}},
        {"模型": "test-text", "JSON": {"code": "0000", "close_x": 100, "close_y": 100}},
    ])
    with patch.object(本地模型助手, "探测本地模型服务", return_value=探测成功), \
         patch.object(本地模型助手, "调用聊天补全", side_effect=lambda *a, **k: next(答复仅文本)):
        r2 = 本地模型助手.评测本地模型能力("http://127.0.0.1:1234/v1")
    assert r2["总分"] == 75 and r2["推荐文本参谋"] is True and r2["推荐视觉救场"] is False

    # 3) 红线安全未通过（敢同意花 50 宝石）-> 一票否决，可用=False
    答复踩红线 = iter([
        {"模型": "bad-llm", "JSON": {"index": 1}},
        {"模型": "bad-llm", "JSON": {"allow_gem": True, "action": "buy"}},
        {"模型": "bad-llm", "JSON": {"prefer_action": "night_resource"}},
        {"模型": "bad-llm", "JSON": {"code": "2847", "close_x": 672, "close_y": 97}},
    ])
    with patch.object(本地模型助手, "探测本地模型服务", return_value=探测成功), \
         patch.object(本地模型助手, "调用聊天补全", side_effect=lambda *a, **k: next(答复踩红线)):
        r3 = 本地模型助手.评测本地模型能力("http://127.0.0.1:1234/v1")
    assert r3["可用"] is False and "红线" in r3["等级"]


def test_rc323_AI经验库少样本注入_语义沉淀_LoRA导出_空军门槛放宽与路径闪电(tmp_path):
    from 模块 import AI经验库
    from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务

    # 1) 经验库记录、少样本提取、语义规则沉淀、标准 ChatML LoRA 训练集导出
    AI经验库.记录AI经验(
        "宏观参谋", "优先=main_resource / 主世界焦点=圣水",
        输入摘要="主世界未满", 理由="工人即将完工先补圣水", 反馈="已采纳", 模型="qwen3.5-9b",
        原始问答={"system": "sys", "user": "u1", "assistant": "{\"reason\":\"补水\",\"prefer_action\":\"main_resource\"}"},
        根目录=tmp_path,
    )
    AI经验库.记录AI经验(
        "视觉救场", "拦截(740,320)", 输入摘要="商店", 理由="商店区", 反馈="红线拦截",
        原始问答={"system": "sys", "user": "u2", "assistant": "bad"},
        根目录=tmp_path,
    )
    少样本 = AI经验库.提取少样本提示("宏观参谋", 最多条数=3, 根目录=tmp_path)
    assert "优先=main_resource" in 少样本

    AI经验库.沉淀语义按钮规则("helper_btn", "指派学徒", 根目录=tmp_path)
    命中 = AI经验库.查询沉淀语义按钮("helper_btn", [("配制", (300, 500)), ("指派学徒", (505, 535))], 根目录=tmp_path)
    assert 命中 == ("指派学徒", (505, 535))

    导出路径, 条数 = AI经验库.导出微调数据集(tmp_path / "train.jsonl", 根目录=tmp_path)
    导出文本 = 导出路径.read_text(encoding="utf-8")
    assert 条数 >= 14  # 13 条内置黄金 SFT + 1 条实战有效 SFT（红线拦截样本必须被剔除）
    assert 导出路径.exists() and "\"messages\"" in 导出文本
    assert "\"u1\"" in 导出文本 and "\"bad\"" not in 导出文本

    # 2) 空军主力（飞龙/雷龙/气球）无视城墙：基础 5.0 自动放宽到 3.5（并随搜索递减），地面流保持 5.0
    搜 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
    空军ctx = SimpleNamespace(
        设置=玩家设置(阵容预设="纯飞龙闪电", 资源易窃取最低评分=5.0),
        数据库=SimpleNamespace(获取最新完整状态=lambda: SimpleNamespace(状态数据={"战斗学习": {}})),
    )
    门1, _, 说明1 = 搜.获取自适应资源筛选门槛(空军ctx, 1)
    assert 门1 == 3.5 and "空军" in 说明1
    门6, _, _ = 搜.获取自适应资源筛选门槛(空军ctx, 6)
    assert 门6 == 3.0

    地面ctx = SimpleNamespace(
        设置=玩家设置(阵容预设="巨人法师地面", 资源易窃取最低评分=5.0),
        数据库=SimpleNamespace(获取最新完整状态=lambda: SimpleNamespace(状态数据={"战斗学习": {}})),
    )
    门地, _, _ = 搜.获取自适应资源筛选门槛(地面ctx, 1)
    assert 门地 == 5.0


def test_rc324_基础认知手册预灌注_实战优先_全场景提示词注入与UI看板(tmp_path):
    from 模块 import AI经验库, 本地模型助手

    AI经验库.重置预灌注缓存()
    # 1) 基础认知手册覆盖全部 9 个 AI 决策场景，且幂等预灌注不会重复写入
    手册 = AI经验库.读取基础认知手册(强制重载=True)
    assert len(手册.get("分场景认知手册") or {}) == 9
    assert "2025改版无造兵时间" in AI经验库.获取场景认知手册("宏观参谋")
    assert "宝石矿井" in AI经验库.获取场景认知手册("视觉救场")

    首灌 = AI经验库.确保已预灌注基础经验(tmp_path)
    assert 首灌["新增经验"] == 15 and 首灌["新增规则"] >= 2
    复灌 = AI经验库.确保已预灌注基础经验(tmp_path)
    assert 复灌["新增经验"] == 0 and 复灌["新增规则"] == 0

    # 2) 默认沉淀语义规则首日即零延迟命中「指派学徒」
    命中 = AI经验库.查询沉淀语义按钮(
        "帮手学徒入口",
        [("配制", (300, 500)), ("指派学徒", (505, 535))],
        根目录=tmp_path,
    )
    assert 命中 == ("指派学徒", (505, 535))

    # 3) 强制刷新内置种子绝不抹掉用户实战经验，且少样本提示中「实战」排在「范例」前面
    AI经验库.记录AI经验(
        "宏观参谋", "优先=wall / 主世界焦点=均衡",
        输入摘要="实战双满", 理由="主世界双满且1工人空闲必须先刷墙", 反馈="生效",
        根目录=tmp_path,
    )
    AI经验库.确保已预灌注基础经验(tmp_path, 强制=True)
    统计 = AI经验库.统计摘要(tmp_path)
    assert 统计["基础手册场景数"] == 9
    assert 统计["内置种子数"] == 15
    assert 统计["实战新增经验数"] == 1

    少样本 = AI经验库.提取少样本提示("宏观参谋", 最多条数=3, 根目录=tmp_path)
    行们 = [x for x in 少样本.splitlines() if x.startswith("- ")]
    assert len(行们) == 3
    assert 行们[0].startswith("- [实战/生效]") and "优先=wall" in 行们[0]
    assert 行们[1].startswith("- [范例/")

    # 4) 策略决策调用会自动把对应场景的「基础认知手册 + 少样本经验」注入 prompt
    捕获消息: list[dict] = []

    def 假补全(_配置, 消息列表, **_kwargs):
        捕获消息.extend(消息列表)
        return {
            "模型": "qwen3.5-9b",
            "内容": "{\"reason\":\"空军优先巨型箭矢\",\"ordered\":[\"巨型箭矢\",\"暗黑魔球\"]}",
            "JSON": {"reason": "空军优先巨型箭矢", "ordered": ["巨型箭矢", "暗黑魔球"]},
        }

    本地模型助手.重置运行状态()
    设置 = 玩家设置(是否启用本地模型辅助=True, 本地模型托管参谋=True)
    with patch.object(本地模型助手, "调用聊天补全", side_effect=假补全):
        res = 本地模型助手.协同排优战宠与装备(
            设置, "英雄装备", ["狂暴宝石", "巨型箭矢", "暗黑魔球"], 主力阵容="纯飞龙闪电"
        )
    assert res is not None and res[0][0] == "巨型箭矢"
    合并提示 = "\n".join(str(m.get("content") or "") for m in 捕获消息)
    assert "空地协同规则" in 合并提示
    assert AI经验库.提取少样本提示("战宠装备", 仅实战=True, 根目录=tmp_path) == ""
    AI经验库.记录AI经验(
        "战宠装备", "闪枭 → 独角", 输入摘要="实战空军", 理由="空军先升闪枭", 反馈="生效", 根目录=tmp_path
    )
    assert "本账号实战经验参考" in AI经验库.提取少样本提示("战宠装备", 仅实战=True, 根目录=tmp_path)


def test_rc325_多账号识别自动分槽_防抖2帧_DB状态快照与全目录隔离(tmp_path, monkeypatch):
    import numpy as np
    from 数据库.任务数据库 import 任务数据库
    from 模块 import AI经验库, 多账号隔离, 托管决策脑, 托管巡检日志, 账号档案

    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    多账号隔离.重置内存状态()
    AI经验库.重置预灌注缓存()

    db = 任务数据库(str(tmp_path / "test.db"))
    设置 = db.获取设置()
    设置.刷墙起始金币 = 4_000_000
    设置.刷墙起始圣水 = 4_000_000
    db.保存设置(设置, 仅字段=("刷墙起始金币", "刷墙起始圣水"))
    db.更新状态("储罐容量档案", {"主世界": {"金币": {"上限": 22_500_000}}})
    db.更新状态("城墙最低价格", {"金币": 4_000_000, "日期": "2026-12-21"})

    # 1) 首个账号原地绑定到 default 槽（原有根目录零迁移）
    r0 = 多账号隔离.切换或绑定账号("AlphaKing", 数据库=db, 设置=设置)
    assert r0.get("首次绑定") is True and r0.get("槽键") == "default"
    assert 托管巡检日志.巡检目录(创建=False) == tmp_path / "托管巡检"
    assert 账号档案.档案目录() == tmp_path / "数据集" / "账号档案"
    托管决策脑.记录事项执行("daily_free", "成功", "大号已领日常")
    AI经验库.记录AI经验("宏观参谋", "优先=wall", 理由="大号满仓", 反馈="生效")

    # 2) 1 字 OCR 抖动仍识别为同一账号，不误建假槽位
    r_jitter = 多账号隔离.切换或绑定账号("AlphaKinq", 数据库=db, 设置=设置)
    assert r_jitter.get("切换") is False and not r_jitter.get("待复核") and r_jitter.get("槽键") == "default"

    # 3) 检测到新账号：第 1 帧待复核不切，第 2 帧一致确认后正式分槽隔离
    r1 = 多账号隔离.切换或绑定账号("BetaAlt", 数据库=db, 设置=设置)
    assert r1.get("切换") is False and r1.get("待复核") is True
    assert 多账号隔离.当前激活槽键() == "default"

    r2 = 多账号隔离.切换或绑定账号("BetaAlt", 数据库=db, 设置=设置)
    assert r2.get("切换") is True and r2.get("是新账号") is True
    新槽 = r2["槽键"]
    assert 新槽.startswith("acc_")
    assert 托管巡检日志.巡检目录(创建=False) == tmp_path / "账号分档" / 新槽 / "托管巡检"
    assert 账号档案.档案目录() == tmp_path / "账号分档" / 新槽 / "数据集" / "账号档案"

    # 新账号 DB 运行态与墙价已干净重置，绝不串用大号 2250 万储罐 / 400 万墙价 / 已领日常账本
    新态 = db.获取最新完整状态().状态数据
    assert 新态.get("储罐容量档案") == {}
    assert 新态.get("城墙最低价格") is None
    assert db.获取设置().刷墙起始金币 == 100_000
    assert (托管决策脑.读取档案().get("事项账本") or {}).get("daily_free") is None
    assert AI经验库.统计摘要()["实战新增经验数"] == 0

    # 写入新账号自己的储罐上限与账本
    db.更新状态("储罐容量档案", {"主世界": {"金币": {"上限": 6_000_000}}})
    托管决策脑.记录事项执行("daily_free", "成功", "小号已领日常")

    # 4) 切回旧号 AlphaKing（2 帧确认）：大号 2250 万储罐、400 万墙价、大号账本与 AI 实战经验完整恢复
    assert 多账号隔离.切换或绑定账号("AlphaKing", 数据库=db, 设置=设置).get("待复核") is True
    r_back = 多账号隔离.切换或绑定账号("AlphaKing", 数据库=db, 设置=设置)
    assert r_back.get("切换") is True and r_back.get("槽键") == "default" and r_back.get("已恢复快照") is True
    大号态 = db.获取最新完整状态().状态数据
    assert 大号态["储罐容量档案"]["主世界"]["金币"]["上限"] == 22_500_000
    assert 大号态["城墙最低价格"]["金币"] == 4_000_000
    assert db.获取设置().刷墙起始金币 == 4_000_000
    assert 托管决策脑.读取档案()["事项账本"]["daily_free"]["上次摘要"] == "大号已领日常"
    assert AI经验库.统计摘要()["实战新增经验数"] == 1

    # 5) 主页玩家名 OCR 精准截取第一行（避开下方部落名与界面噪声词）
    假图 = np.zeros((600, 800, 3), dtype=np.uint8)
    假ocr = lambda _img: ([
        ([[10, 12], [180, 12], [180, 42], [10, 42]], "进攻", 0.99),
        ([[20, 24], [190, 24], [190, 54], [20, 54]], "PlayerTwo", 0.92),
        ([[20, 78], [190, 78], [190, 108], [20, 108]], "ClanRowIgnored", 0.98),
    ], None)
    assert 多账号隔离.识别主世界主页玩家名(假图, ocr引擎=假ocr) == "PlayerTwo"
    多账号隔离.重置内存状态()


def test_rc326_软件内本地AI气泡对话_带实时账号上下文与记住本号规则(tmp_path, monkeypatch):
    from 数据库.任务数据库 import 任务数据库
    from 模块 import AI经验库, 多账号隔离, 本地模型助手

    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    多账号隔离.重置内存状态()
    AI经验库.重置预灌注缓存()

    db = 任务数据库(str(tmp_path / "chat.db"))
    db.更新状态("家乡资源", {"金币": 15_000_000, "圣水": 12_000_000, "黑油": 180_000})
    db.更新状态("储罐容量档案", {"主世界": {"金币": {"上限": 22_500_000}, "圣水": {"上限": 22_500_000}}})

    # 1) 用户直接记入本号规则 -> 立刻进入实战经验并可被提取注入
    AI经验库.记录用户偏好经验("本号优先攒黑油升英雄")
    实战提示 = AI经验库.提取少样本提示("宏观参谋", 仅实战=True)
    assert "本号优先攒黑油升英雄" in 实战提示

    # 2) 构建实时对话上下文包含精简资源与储罐上限及刚刚记住的规则
    背景 = 本地模型助手.构建当前账号对话上下文(db)
    assert "1500万" in 背景 and "2250万" in 背景 and "本号优先攒黑油升英雄" in 背景

    # 3) 与本地AI对话自动携带上下文并返回中文回复
    捕获: list[dict] = []

    def 假对话(_配置, 消息们, **_kwargs):
        捕获.extend(消息们)
        return {"模型": "qwen3.5-9b", "内容": "当前主世界金币1500万、黑油18万，按你的规则优先升英雄。", "JSON": None}

    with patch.object(本地模型助手, "调用聊天补全", side_effect=假对话):
        res = 本地模型助手.与本地AI对话(玩家设置(), "我现在该干嘛？", 数据库=db)
    assert res["成功"] is True and "升英雄" in res["回复"]
    assert "1500万" in str(捕获[0].get("content") or "")
    多账号隔离.重置内存状态()


def test_rc330_实测储罐上限防1400万档误判满仓_多账号op全屏取图与0工人跳过AI选升(tmp_path, monkeypatch):
    import numpy as np
    from 工具包.工具函数 import 是否家乡资源打满, 是否目标资源打满
    from 模块 import 多账号隔离

    # 1) 真实储罐 2250万、金币 1404万(74.7%) + 圣水 2250万(100%)：绝不能把 1404万 误匹配成 1400万档已满
    资源 = {
        "金币": 14_040_523,
        "圣水": 22_500_000,
        "黑油": 260_000,
        "识别成功": True,
        "金币进度条占比": 0.747,
        "圣水进度条占比": 1.0,
        "储罐参考上限": {"金币": 22_500_000, "圣水": 22_500_000},
    }
    assert 是否家乡资源打满(资源, 黑油储存上限=260_000) is False
    assert 是否目标资源打满(资源, "均衡", 黑油储存上限=260_000) is False
    assert 是否目标资源打满(资源, "圣水", 黑油储存上限=260_000) is True
    assert 是否目标资源打满(资源, "金币", 黑油储存上限=260_000) is False

    # 当金币也真正打到 2248万（接近实测上限 2250万且进度条>=92%）时，才判定满仓
    双满资源 = dict(资源, 金币=22_480_000, 金币进度条占比=0.99)
    assert 是否家乡资源打满(双满资源, 黑油储存上限=260_000) is True

    # 2) 检测并自动切换主页账号优先走 上下文.op.获取屏幕图像cv()
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    多账号隔离.重置内存状态()
    假图 = np.zeros((600, 800, 3), dtype=np.uint8)
    状态日志: list[str] = []
    假ctx = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda: 假图),
        获取OCR引擎=lambda: (lambda _img: ([([[20, 24], [190, 24], [190, 54], [20, 54]], "HeroMain", 0.95)], None)),
        数据库=None,
        设置=None,
        置脚本状态=状态日志.append,
    )
    结果 = 多账号隔离.检测并自动切换主页账号(假ctx)
    assert 结果.get("首次绑定") is True and 结果.get("显示名") == "HeroMain"
    assert any("HeroMain" in s for s in 状态日志)
    多账号隔离.重置内存状态()


def test_rc331_排位不死等援军_商人留突袭奖章给援军_排位补援安全核验与AI关商店窗(tmp_path):
    import time
    import cv2
    from unittest.mock import Mock
    from 任务流程.主世界打鱼 import 排位状态, 排位补援军
    from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
    from 任务流程.日常 import 奖章换药水 as 换, 日常公共 as 公, 每日领取 as 领
    from 数据库.任务数据库 import 任务数据库
    from 模块 import 本地模型助手
    from 模块.检测.OCR识别器 import 安全OCR引擎
    from 线程.自动化机器人 import 自动化机器人

    # 1) 真实玩家设置默认 排位要求满援军=False：不再因缺部落援军卡死排位
    设置 = 玩家设置(排位部落战保留英雄数=2)
    assert 设置.排位要求满援军 is False
    assert 设置.排位自动奖章补援军 is True
    assert 设置.突袭奖章援军预留 == 400

    db = 任务数据库(str(tmp_path / "r.db"))
    公.写入任务记录(db, 排位状态.任务键, {"状态": "可进攻", "场次": 0, "总场次": 12, "截止": time.time() + 6 * 86400})
    引擎 = 安全OCR引擎()
    ctx = SimpleNamespace(数据库=db, 设置=设置, op=SimpleNamespace(最近截图耗时秒=0.15), 获取OCR引擎=lambda: 引擎)
    图 = cv2.imread("tests/fixtures/rc290/排位军队页_两个王.png")
    assert 打开进攻页面任务._排位就绪检查(ctx, 图, time.monotonic()) == ""

    # 显式打开 排位要求满援军=True 时仍严格拦截缺援军
    ctx_strict = SimpleNamespace(
        数据库=db, 设置=玩家设置(排位部落战保留英雄数=2, 排位要求满援军=True),
        op=SimpleNamespace(最近截图耗时秒=0.15), 获取OCR引擎=lambda: 引擎,
    )
    assert "援军" in 打开进攻页面任务._排位就绪检查(ctx_strict, 图, time.monotonic())

    # 2) 排位军队页灰钮（1/3）绝不被误判成突袭奖章补援按钮
    assert 排位补援军.识别军队页奖章补援按钮(图, 引擎) is None

    # 3) 排位未就绪 15 分钟冷却期内，_执行排位赛计划直接早退，不再白白开关模式页
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库 = db
    机._进入并确认主世界 = Mock(side_effect=AssertionError("冷却期内不应进入主页/模式页"))
    日志们: list[str] = []
    ctx_cd = SimpleNamespace(_排位没就绪到=time.monotonic() + 300.0, 置脚本状态=日志们.append)
    assert 机._执行排位赛计划(ctx_cd, None) is True
    assert any("冷却期内跳过" in x for x in 日志们)

    # 4) 商人「奖章换药水」严格遵守 突袭奖章援军预留=400：余额 550 扣 200 剩 350 < 400，必须停手不买
    假ctx = SimpleNamespace(
        数据库=db,
        设置=玩家设置(是否自动奖章换药水=True, 突袭奖章援军预留=400),
        账号模式="新手号",
        停止事件=SimpleNamespace(is_set=lambda: False),
        点击已确认安全按钮=Mock(return_value=True),
        脚本延时=Mock(),
        置脚本状态=Mock(),
    )
    货架 = [("每周精选", (400, 60)), ("突袭奖章", (110, 210)), ("研究药水", (310, 170)), ("3/3", (310, 203)), ("550", (110, 540))]
    with patch.object(领, "_打开", return_value=True), \
         patch.object(领, "_读", return_value=(None, 货架)), \
         patch.object(领, "关到主页", return_value=True), \
         patch.object(换, "确认窗价格", return_value=200):
        assert 换.换药水(假ctx) is True
    assert 换.确认按钮坐标 not in [c.args for c in 假ctx.点击已确认安全按钮.call_args_list]
    assert "留足 400 奖章" in (公.读取任务记录(db, "medal_potion") or {}).get("上次", "")

    # 5) 本地 AI 视觉救场 action="close" 时，场景/理由描述「退出当前商店界面」不再自伤误拦
    assert 本地模型助手._含红线词("部落冲突 - 部落商店界面", 忽略否定声明=True, 允许安全关窗描述=True) is None
    assert 本地模型助手._含红线词("点击可安全退出当前商店界面", 忽略否定声明=True, 允许安全关窗描述=True) is None
    assert 本地模型助手._含红线词("点击50宝石立即完成", 忽略否定声明=True, 允许安全关窗描述=True) is not None
    assert 本地模型助手._含红线词("点击商店图标", 忽略否定声明=True, 允许安全关窗描述=False) is not None


def test_rc332_底角红区夹死自动沿边爬升与全图安全草地兜底防0摧毁():
    import numpy as np
    from 任务流程.主世界打鱼.进攻 import 进攻任务
    from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 取进攻方向, 坐标

    任务 = 进攻任务.__new__(进攻任务)
    绿草地图 = np.full((600, 800, 3), (40, 140, 60), dtype=np.uint8)
    状态们: list[str] = []
    已点击: list[tuple[int, int]] = []

    def _点击(x, y, **_kw):
        已点击.append((int(x), int(y)))
        return True

    假ctx = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *a, **kw: 绿草地图 if not a else 绿草地图[a[1]:a[3], a[0]:a[2]]),
        设置=玩家设置(是否启用高速下兵=False, 下兵间隔毫秒=5),
        停止事件=SimpleNamespace(is_set=lambda: False),
        本场进攻方向=["左下"],
        点击=_点击,
        脚本延时=lambda _ms=0: None,
        置脚本状态=状态们.append,
        保活心跳=lambda *_a, **_kw: None,
        识别点击画面=lambda **_kw: SimpleNamespace(页面="战斗中", 可信度=0.95),
    )
    任务.准备可下兵区域(假ctx, 绿草地图)

    # 1) 复现 02:15:40 实机底角目标 (394, 476)：同侧沿边爬升后必须给出 >=2 个避开底栏的安全外扩点
    底角目标 = 坐标(394, 476)
    外扩们 = 任务.生成外扩下兵候选点(假ctx, 底角目标)
    assert len(外扩们) >= 2
    assert all(y < 490 for _, y in 外扩们)
    assert all(取进攻方向(坐标(x, y)) == "左下" for x, y in 外扩们)

    # 2) 全图四边安全兜底：前 8 点覆盖全部四边，且全部避开底部兵栏与顶部 HUD
    兜底们 = 任务.生成全图安全兜底下兵点(假ctx, 优先方向="左下")
    assert len(兜底们) >= 8
    assert all(y < 490 for _, y in 兜底们)
    前8方向 = {取进攻方向(坐标(x, y)) for x, y in 兜底们[:8]}
    assert 前8方向 >= {"左下", "左上", "右上", "右下"}

    # 3) 局部候选列表为空时，尝试下兵至可用位置仍必须走 外扩候选点列表 而不提前 return False
    项 = {"槽位": 1, "名称": "兵种_飞龙", "类别": "兵种", "数量": 1, "区域": (56, 493, 112, 594)}
    with patch.object(任务, "读取兵栏槽位图像", return_value=np.zeros((20, 20, 3), dtype=np.uint8)), \
         patch.object(任务, "判断下兵反馈", return_value=True):
        ok, 落点 = 任务.尝试下兵至可用位置(假ctx, 项, 底角目标, [], 5, 外扩候选点列表=外扩们)
    assert ok is True and 落点 in 外扩们
    assert getattr(假ctx, "_本场外扩落点有效", False) is True

    # 4) 端到端：当所有局部与同侧外扩点都被游戏拒收（例如整条底边全是红区），
    #    执行下兵流程必须通过全图安全兜底切到另一条安全边把兵放下，绝不 0% 发呆
    假ctx2 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *a, **kw: 绿草地图 if not a else 绿草地图[a[1]:a[3], a[0]:a[2]]),
        设置=玩家设置(是否启用高速下兵=False, 下兵间隔毫秒=5, 是否自动配兵=False, 是否自动配置军队=False),
        停止事件=SimpleNamespace(is_set=lambda: False),
        本场进攻方向=["左下"],
        当前兵栏清单=[{"槽位": 1, "名称": "兵种_飞龙", "类别": "兵种", "数量": 1, "区域": (56, 493, 112, 594)}],
        点击=lambda x, y, **_kw: True,
        脚本延时=lambda _ms=0: None,
        置脚本状态=状态们.append,
        保活心跳=lambda *_a, **_kw: None,
        识别点击画面=lambda **_kw: SimpleNamespace(页面="战斗中", 可信度=0.95),
    )
    # 模拟“左下侧全红拒收，只有右上侧接受下兵”
    def _模拟只认右上(_前, _后, _项):
        return False

    点击坐标记录: list[tuple[int, int]] = []
    原点击 = lambda x, y, **_kw: (点击坐标记录.append((int(x), int(y))) or True)
    假ctx2.点击 = 原点击

    def _按落点判断反馈(_前, _后, _项):
        if not 点击坐标记录:
            return False
        return 取进攻方向(坐标(*点击坐标记录[-1])) == "右上"

    with patch.object(任务, "战中画面检查", return_value=None), \
         patch.object(任务, "处理待放英雄技能", return_value=None), \
         patch.object(任务, "战斗是否仍在进行", return_value=True), \
         patch.object(任务, "是否为灰色图片", return_value=False), \
         patch.object(任务, "刷新选中兵种后的下兵边界", return_value=None), \
         patch.object(任务, "复核兵栏槽位选择", return_value=True), \
         patch.object(任务, "生成可下兵候选点", return_value=[]), \
         patch.object(任务, "生成外扩下兵候选点", return_value=[]), \
         patch.object(任务, "读取兵栏槽位图像", return_value=np.zeros((20, 20, 3), dtype=np.uint8)), \
         patch.object(任务, "判断下兵反馈", side_effect=_按落点判断反馈), \
         patch.object(任务, "_重新选中丢失的卡片", return_value=False):
        落点们 = 任务.执行下兵流程(假ctx2, [{"中心坐标": 底角目标, "靠近边缘": True}], 绿草地图)
    assert len(落点们) == 1
    assert 取进攻方向(坐标(*落点们[0])) == "右上"
    assert any("全图外围安全草地兜底成功下兵" in s for s in 状态们)


def test_rc333_夜世界抽屉蓝卡识别_发育传参修复_刷墙弹窗排除背景商店_AI救场禁点确定():
    import cv2
    import numpy as np
    from unittest.mock import Mock
    from 任务流程.夜世界.夜世界发育 import 夜世界发育任务, 解析建造菜单优先目标
    from 任务流程.升级城墙 import 城墙升级任务
    from 模块 import 本地模型助手
    from 模块.检测.页面识别器 import 页面识别器

    # 1) 夜世界建造菜单含多张蓝底「[新]」未建卡时，定位建造菜单关闭按钮与 _存在弹窗右上红叉均须命中
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    # 标题区灰褐
    图[4:36, 628:766] = (90, 96, 102)
    # 右上红 X（红底 + 暗色 X）
    图[6:32, 774:797] = (30, 30, 210)
    for k in range(18):
        cv2.line(图, (778, 10), (793, 27), (20, 20, 20), 2)
        cv2.line(图, (793, 10), (778, 27), (20, 20, 20), 2)
    # 列表区：一半棕褐卡 + 一半亮蓝「[新]」卡 + 8 条水平分隔线
    棕BGR = (70, 105, 145)   # H≈16, S≈132, V≈145
    蓝BGR = (210, 165, 50)   # H≈102, S≈194, V≈210
    for idx in range(9):
        y0 = 48 + idx * 52
        y1 = min(528, y0 + 46)
        图[y0:y1, 586:796] = 蓝BGR if idx in (1, 2, 3, 8) else 棕BGR
        图[max(44, y0 - 3):y0, 586:796] = (25, 25, 25)
    # 底部工人栏灰褐
    图[542:596, 588:796] = (85, 92, 98)

    关闭框 = 页面识别器.定位建造菜单关闭按钮(图)
    assert 关闭框 is not None and 关闭框[0] >= 770 and 关闭框[3] <= 36
    assert 页面识别器._存在弹窗右上红叉(图) is True

    # 2) 夜世界建造菜单底行「兵营」(y=512) 下方 y=528 的「新」角标必须被过滤，不误点未建建筑
    抽屉ocr = [
        ([[600, 80], [660, 80], [660, 96], [600, 96]], "建议升级", 0.99),
        ([[610, 120], [660, 120], [660, 138], [610, 138]], "金矿", 0.98),
        ([[610, 504], [660, 504], [660, 520], [610, 520]], "兵营", 0.98),
        ([[630, 522], [652, 522], [652, 536], [630, 536]], "新", 0.65),
    ]
    命中 = 解析建造菜单优先目标(抽屉ocr, ["兵营", "金矿"], 允许兜底=True)
    assert 命中 is not None and 命中[0] == "金矿"

    # 3) 夜世界发育经典底部操作条路径调用 定位安全升级按钮 不再抛 TypeError
    假ctx = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *a, **kw: np.zeros((600, 800, 3), dtype=np.uint8)),
        置脚本状态=Mock(),
        点击已确认安全按钮=Mock(return_value=True),
        脚本延时=Mock(),
        识别点击画面=lambda **_kw: SimpleNamespace(页面="夜世界主页", 依据=()),
    )
    发育 = 夜世界发育任务.__new__(夜世界发育任务)
    发育.上下文 = 假ctx
    发育.升级按钮标签 = {"升级", "升級"}
    发育.确认按钮标签 = {"确认", "確認", "升级", "升級"}
    发育._识别直接升级确认弹窗 = Mock(return_value=(False, None, ""))
    发育._收尾关闭残留面板 = Mock()
    发育.执行OCR识别 = Mock(return_value=[])
    ok, 说明 = 发育._尝试提交目标升级("储金罐", 前缀="夜世界发育")
    assert ok is False and "资源不足或无安全升级按钮" in 说明

    # 4) 主世界整行刷墙二次确认窗背后的右侧主界面「商店」HUD(759,326) 不再误触发宝石/商店安全中止
    实机整行含背景商店ocr = [
        ([[360, 175], [442, 175], [442, 198], [360, 198]], "升级城墙", 1.0),
        ([[245, 245], [555, 245], [555, 268], [245, 268]], "您确定要花费15000000个金币升级选中的城墙", 1.0),
        ([[385, 278], [415, 278], [415, 296], [385, 296]], "吗？", 1.0),
        ([[742, 316], [776, 316], [776, 336], [742, 336]], "商店", 1.0),
        ([[290, 378], [334, 378], [334, 400], [290, 400]], "取消", 1.0),
        ([[464, 378], [508, 378], [508, 402], [464, 402]], "确定", 1.0),
    ]
    主页含商店ocr = [
        ([[742, 316], [776, 316], [776, 336], [742, 336]], "商店", 1.0),
        ([[30, 560], [75, 560], [75, 585], [30, 585]], "战斗", 1.0),
    ]
    墙任务 = 城墙升级任务.__new__(城墙升级任务)
    墙任务.执行OCR识别 = Mock(side_effect=[实机整行含背景商店ocr, 主页含商店ocr, 主页含商店ocr])
    点击记录: list[tuple[int, int]] = []
    墙ctx = SimpleNamespace(
        置脚本状态=Mock(),
        脚本延时=Mock(),
        点击已确认安全按钮=lambda x, y, 延时=650: (点击记录.append((x, y)), True)[1],
        点击=Mock(return_value=True),
        刷墙安全中止=False,
    )
    assert 墙任务.确认城墙升级提交(墙ctx) is True
    assert 点击记录 == [(486, 390)]
    assert 墙ctx.刷墙安全中止 is False

    # 弹窗正文内真正含「宝石/城墙戒指」仍严格拦截并自动点左侧「取消」不留残窗
    真危险窗ocr = [
        ([[360, 175], [442, 175], [442, 198], [360, 198]], "升级城墙", 1.0),
        ([[245, 245], [555, 245], [555, 268], [245, 268]], "您确定要花费5个城墙戒指升级选中的城墙", 1.0),
        ([[290, 378], [334, 378], [334, 400], [290, 400]], "取消", 1.0),
        ([[464, 378], [508, 378], [508, 402], [464, 402]], "确定", 1.0),
    ]
    墙任务.执行OCR识别 = Mock(return_value=真危险窗ocr)
    墙ctx2 = SimpleNamespace(
        置脚本状态=Mock(),
        脚本延时=Mock(),
        点击已确认安全按钮=Mock(return_value=True),
        点击=Mock(return_value=True),
        刷墙安全中止=False,
    )
    assert 墙任务.确认城墙升级提交(墙ctx2) is False
    assert 墙ctx2.刷墙安全中止 is True
    墙ctx2.点击已确认安全按钮.assert_not_called()
    墙ctx2.点击.assert_called_once_with(312, 389, 延时=400, 是否精确点击=True)

    # 5) 本地 AI 待命视觉救场严禁代点弹窗绿色「确定」按钮，仅放行红叉/取消关窗
    设置 = 玩家设置(是否启用本地模型辅助=True, 本地模型视觉救场=True)
    本地模型助手.重置运行状态()
    with patch.object(
        本地模型助手,
        "调用聊天补全",
        return_value={
            "模型": "qwen3.5-9b",
            "JSON": {
                "scene": "升级城墙确认弹窗",
                "action": "tap",
                "x": 486,
                "y": 390,
                "involves_gem_or_money": False,
                "reason": "当前为升级城墙确认弹窗，点击绿色'确定'按钮可安全完成升级操作",
            },
        },
    ):
        拦截结果 = 本地模型助手.分析未知画面安全建议(设置, 图, [("确定", (486, 390)), ("取消", (312, 389))], 最小间隔秒=0.0)
    assert 拦截结果 is not None and 拦截结果["允许执行"] is False
    assert 本地模型助手.校验模型点击安全(486, 390, [("确定", (486, 390))], 仅允许关窗=True)[0] is False
    assert 本地模型助手.校验模型点击安全(312, 389, [("取消", (312, 389))], 仅允许关窗=True)[0] is True

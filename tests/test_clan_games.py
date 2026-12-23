"""部落竞赛接任务：白名单选择、护栏禁点、活动结束跳过、超时。

用一个模拟游戏画面驱动真实流程代码：OCR 和模板匹配按模拟状态返回，
坐标和文字取自 2026-11-24 实机截图（繁体界面）的 OCR 输出。
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from 任务流程.活动 import 部落竞赛 as 模块
from 任务流程.活动.部落竞赛 import (
    任务候选,
    加载配置,
    官方API判断满分,
    含禁点文字,
    文字项,
    解析个人积分,
    解析积分,
    识别任务类型,
    识别卡片位置,
    选择任务,
    部落竞赛任务,
)
from 数据库.任务数据库 import 玩家设置, 规范化任务计划顺序

配置 = 加载配置()
核心白名单 = ["掠夺金币", "掠夺圣水", "掠夺黑油", "摧毁资源建筑"]

# 实机 OCR 原文（含识别错字）
文本_金币 = "在單場多人避門中掠200000金。"
文本_黑油 = "在單場多人門中掠5000黑重油。"
文本_夜世界 = "在建築大師载門中摧毁1個建築大師大本营。"
文本_指定兵种 = "在場多人避中赢得1颗勝利之星，至少需使用"
文本_捐兵 = "向部落成員增援總計45空間的部。"
文本_法术工厂 = "在多人戴中推毁4個間黑法術工廠"
文本_拆建筑 = "在多人遊戲中摧毀75座建築"


def ocr(文字, x1, y1, x2, y2):
    return ([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 文字, 0.95)


卡片位置 = [
    [(341, 165), (438, 165), (535, 165), (632, 165), (341, 330), (438, 330), (535, 330), (632, 330)],
    [(341, 360), (438, 360), (535, 360), (632, 360)],
]


class 模拟游戏:
    """极简状态机：home → events → panel(page, detail)。"""

    def __init__(self, 卡片=None, 有活动按钮=True, 有部落竞赛=True, 需滑动=1,
                 个人积分="3350/10000", 面板会出现=True, 开始后显示放弃=True, 已有任务=False,
                 开始后收起详情=False):
        self.状态 = "home"
        self.页 = 0
        self.详情 = None
        self.列表滑动 = 0
        self.有活动按钮 = 有活动按钮
        self.有部落竞赛 = 有部落竞赛
        self.需滑动 = 需滑动
        self.个人积分 = 个人积分
        self.面板会出现 = 面板会出现
        self.开始后显示放弃 = 开始后显示放弃
        self.开始后收起详情 = 开始后收起详情
        默认 = [dict(文本=文本_夜世界, 积分="150")] * 12
        self.卡片 = list(卡片 or 默认)
        self.点击记录 = []
        self.开始点击 = []
        self.已接 = 0 if 已有任务 else None

    # --- 输入
    def 点击(self, x, y):
        self.点击记录.append((self.状态, x, y))
        def 近(点, 半径=30):
            return abs(x - 点[0]) <= 半径 and abs(y - 点[1]) <= 半径
        if self.状态 == "home" and 近((196, 556)):
            self.状态 = "events"
        elif self.状态 == "events" and 近((660, 45)):
            self.状态 = "home"
        elif self.状态 == "events" and self.有部落竞赛 and 近((592, 492)):
            self.状态 = "panel" if self.面板会出现 else "loading"
            self.页 = 0
        elif self.状态 == "panel" and 近((709, 40)):
            self.状态, self.详情 = "home", None
        elif self.状态 == "panel" and self.详情 is not None and 近((507, 418)):
            self.开始点击.append(self.详情)
            if self.开始后显示放弃 or self.开始后收起详情:
                self.已接 = self.详情
            if self.开始后收起详情:
                self.详情 = None
        elif self.状态 == "panel" and 近((160, 500)):
            self.详情 = None
        elif self.状态 == "panel":
            for 序, 位置 in enumerate(卡片位置[self.页]):
                if 近(位置, 10):
                    self.详情 = 序 + (8 if self.页 == 1 else 0)
                    break
        return True

    def 滑动(self, 起点, 终点):
        if self.状态 == "events":
            self.列表滑动 += 1
        elif self.状态 == "panel":
            self.页 = 1 if 起点[1] > 终点[1] else 0

    # --- 识别
    def ocr结果(self):
        if self.状态 == "events":
            结果 = [ocr("活動", 380, 35, 420, 55)]
            if self.有部落竞赛 and self.列表滑动 >= self.需滑动:
                结果 += [ocr("部落競賽", 140, 368, 200, 384), ocr("開啟", 575, 484, 610, 500)]
            return 结果
        if self.状态 == "panel":
            结果 = [ocr("部落競赛", 95, 26, 216, 93), ocr(self.个人积分, 120, 532, 210, 552)]
            if self.开始后收起详情 and self.已接 is not None and self.详情 is None:
                结果.append(ocr("0/12", 329, 223, 357, 241))
            if self.详情 is not None:
                卡 = self.卡片[self.详情]
                if self.已接 == self.详情:
                    结果.append(ocr("放棄", 494, 407, 524, 430))
                elif not 卡.get("冷却"):
                    结果.append(ocr("開始", 494, 407, 524, 430))
                结果 += [ocr(卡["文本"], 358, 293, 549, 310), ocr(卡["积分"], 349, 377, 406, 410)]
                if 卡.get("附加"):
                    结果.append(ocr(卡["附加"], 360, 330, 450, 350))
            return 结果
        return []

    def 模板(self, 名称, 区域):
        点 = None
        if 名称 == "活动按钮" and self.状态 == "home" and self.有活动按钮:
            点 = (196, 556)
        elif 名称 == "活动列表关闭" and self.状态 == "events":
            点 = (660, 45)
        elif 名称 == "开启按钮" and self.状态 == "events" and self.有部落竞赛 and self.列表滑动 >= self.需滑动:
            点 = (592, 492)
        elif 名称 in ("面板标题",) and self.状态 == "panel":
            点 = (156, 60)
        elif 名称 == "关闭按钮" and self.状态 == "panel":
            点 = (709, 40)
        elif (名称 == "开始按钮" and self.状态 == "panel" and self.详情 is not None
              and self.已接 != self.详情 and not self.卡片[self.详情].get("冷却")):
            点 = (507, 418)
        elif 名称 == "宝石图标" and self.状态 == "panel" and self.详情 is not None and self.卡片[self.详情].get("宝石"):
            点 = (420, 340)
        if 点 is None:
            return None
        if 区域 is not None:
            x1, y1, x2, y2 = 区域
            if not (x1 <= 点[0] <= x2 and y1 <= 点[1] <= y2):
                return None
        return 点


class 假数据库:
    def __init__(self):
        self.状态 = {}

    def 获取最新完整状态(self):
        return SimpleNamespace(状态数据=dict(self.状态))

    def 更新状态(self, 类型, 数据):
        self.状态[类型] = 数据


def 按裁剪区平移(结果, 任务):
    """模拟 OCR 只看到裁剪区：坐标换成裁剪区内坐标，区外文字丢掉（任务再加回偏移）。"""
    dx, dy = getattr(任务, "_OCR偏移", (0, 0))
    if (dx, dy) == (0, 0):
        return 结果
    平移 = []
    for 框, 文本, 分数 in 结果:
        新框 = [[x - dx, y - dy] for x, y in 框]
        if min(x for x, _ in 新框) >= 0 and min(y for _, y in 新框) >= 0:
            平移.append((新框, 文本, 分数))
    return 平移


def 画面板(游戏):
    """接了任务：别的卡都灰，进行中的那张排第一、还是彩色（12/23 实机）。"""
    图 = np.full((600, 800, 3), (128, 128, 128) if 游戏.已接 is not None else (40, 160, 230), np.uint8)
    图[110:215, 300:383] = (40, 160, 230)
    return 图


def 构造任务(游戏, 设置=None, 数据库=None, 配置覆盖=None, 官方摘要=None):
    时间 = {"t": 0.0}
    任务 = None
    日志 = []
    # 领奖/满分/结束提醒只写日志（不再发通知），这里单独收集方便断言。
    通知 = []

    def 置脚本状态(文本, *a):
        日志.append(文本)
        if any(词 in 文本 for 词 in ("请手动去领奖励", "可以领奖了", "记得手动领奖")):
            通知.append(文本)

    设置 = 设置 or SimpleNamespace(
        是否部落竞赛接任务=True,
        部落竞赛任务白名单=list(核心白名单),
        部落竞赛检查间隔分钟=30,
        部落竞赛个人积分上限=4000,
    )

    def 延时(毫秒):
        时间["t"] += 毫秒 / 1000.0

    def 点击(x, y, 延时=None, 是否精确点击=False):
        时间["t"] += 0.5
        return 游戏.点击(x, y)

    上下文 = SimpleNamespace(
        数据库=数据库 or 假数据库(),
        设置=设置,
        # 正常卡片是彩色；接了任务后其余卡片变灰。
        op=SimpleNamespace(获取屏幕图像cv=lambda *a, **k: 画面板(游戏)),
        获取OCR引擎=lambda: (lambda 图: (按裁剪区平移(游戏.ocr结果(), 任务), None)),
        获取模板识别器=lambda: None,
        识别点击画面=lambda 强制=False: SimpleNamespace(
            页面="主世界主页" if 游戏.状态 == "home" else "未知", 世界="主世界"),
        点击=点击,
        滑动屏幕=lambda a, b: 游戏.滑动(a, b),
        脚本延时=延时,
        置脚本状态=置脚本状态,
        停止事件=None,
        页面恢复失败=False,
        待命现场目录=tempfile.mkdtemp(prefix="clan_entry_test_"),
    )
    任务配置 = dict(配置)
    if 配置覆盖:
        任务配置.update(配置覆盖)
    任务 = 部落竞赛任务(上下文, 配置=任务配置, 官方摘要=官方摘要, 时钟=lambda: 时间["t"],
                    现在=lambda: datetime(2026, 11, 24, 21, 0))
    任务._匹配模板 = lambda 图像, 名称, 区域=None: 游戏.模板(名称, 区域)
    return 任务, 上下文, 日志, 通知, 时间


class 白名单识别测试(unittest.TestCase):
    def test_按积分数字定位任务卡(self):
        # 接任务后第二页实机 OCR：只剩 5 张完整卡，第 4 行只有 1 张。
        项 = [
            文字项("1508", (335, 233, 383, 262)), 文字项("1508", (432, 234, 477, 260)),
            文字项("8008", (522, 233, 574, 261)), 文字项("6008", (619, 233, 670, 261)),
            文字项("2008", (330, 396, 382, 424)),
            文字项("0/1", (329, 223, 357, 241)),   # 进行中卡片的进度，不是积分
            文字项("3350/10000", (120, 532, 210, 552)),  # 个人积分，在卡片区外
            文字项("200", (330, 92, 380, 104)),   # 被顶栏截掉一半的卡，不点
        ]
        self.assertEqual(
            识别卡片位置(项, 配置),
            [(344, 183), (439, 184), (533, 183), (629, 183), (341, 346)],
        )
        self.assertEqual(识别卡片位置([], 配置), [])

    def test_收集器不会被全局排除词误拦(self):
        self.assertEqual(识别任务类型("在多人遊戲中摧毀10座聖水收集器", 配置), "摧毁资源建筑")
        self.assertEqual(识别任务类型("在多人對戰中摧毀8座圣水收集器", 配置), "摧毁资源建筑")
        # 夜世界/捐兵等仍按精确词排除
        self.assertIsNone(识别任务类型("在建築大師戰鬥中摧毀5座聖水收集器", 配置))

    def test_空白点不落在任何实机详情弹窗内(self):
        # 2026-11-24 实机截图量出的详情弹窗外框（800x600），覆盖三行四列各位置。
        弹窗外框 = [
            (140, 95, 390, 355),   # 第1行第2列（弹窗在左）
            (400, 95, 650, 355),   # 第1行第1列
            (470, 205, 600, 470),  # 第2行第2列（弹窗在左下）
            (330, 215, 585, 470),  # 第2行第4列
            (140, 200, 390, 470),  # 第2行第2列 / 第3行第2列（弹窗在左）
            (515, 230, 770, 470),  # 第3行第3列
        ]
        x, y = 配置["面板"]["空白点"]
        for 框 in 弹窗外框:
            self.assertFalse(框[0] <= x <= 框[2] and 框[1] <= y <= 框[3], 框)

    def test_实机OCR文本分类(self):
        self.assertEqual(识别任务类型(文本_金币, 配置), "掠夺金币")
        self.assertEqual(识别任务类型(文本_黑油, 配置), "掠夺黑油")
        self.assertEqual(识别任务类型("在單場多人遊戲戰鬥中掠奪300000聖水。", 配置), "掠夺圣水")
        self.assertEqual(识别任务类型("在多人對戰中摧毀10座金礦", 配置), "摧毁资源建筑")
        self.assertEqual(识别任务类型("在多人對戰中摧毀5座加農炮", 配置), "摧毁防御建筑")
        self.assertEqual(识别任务类型("在多人對戰中贏得3場勝利", 配置), "多人对战胜利")
        self.assertEqual(识别任务类型(文本_法术工厂, 配置), "摧毁指定建筑")
        self.assertEqual(识别任务类型(文本_拆建筑, 配置), "拆毁建筑")
        for 文本 in (文本_夜世界, 文本_指定兵种, 文本_捐兵, ""):
            self.assertIsNone(识别任务类型(文本, 配置), 文本)

    def test_2026_11_25实机任务卡全部按新规则分类(self):
        阵容 = "弓箭手x2+雷龙x11+飞龙+攻城战车+飞龙公爵"
        期望 = {
            # 建筑大师/夜世界（OCR 把 建筑 读成 建莱、对战 读成 载门）
            "狂鑫建筑大师大本誉在建筑大师载门中摧毁1个建筑大师大本营。1503小特": None,
            "在场建大师载门中赢得胜利之星，至少需使用變亡x。8100小时": None,
            "建莱大师载用摘星逢人在建筑大师门中赢得6利之星。2008小时": None,
            "推倒时光钟楼在建筑大师门中摧毁2个时光钟楼。2008小时": None,
            # 指定兵种：阵容里没有亡灵/戈仑冰人/攻城车
            "亡塞浩劫在场多人避中赢得1颗胜利之星，至少需使用亡xl。1503小时": None,
            "冰脂城下在1场多人避中赢得颗胜利之星，至少需使用戈俞冰人x。150": None,
            "在1场多人对战中赢得1颗胜利之星，至少需使用攻城车x1": None,
            # 增援部落成员
            "接助之手向部落成员增援总计45空间的部。150误": None,
            # 可完成
            "推毁x连弩在多人中摧毁12个x连弩600": "摧毁防御建筑",
            "拆毁建菜在多人避中摧毁75座建1503小时": "拆毁建筑",
            "金蒂挑号在单场多人避门中掠200000金。150b小特": "掠夺金币",
            "暴力拆墙在多人游中推毁25境城1503小时": "拆墙",
            "毁减领主在多人避中达到总计300%的摧毁率。600": "摧毁率",
            "在1场多人对战中赢得3颗胜利之星": "多人对战胜利",
            "在多人对战中摧毁10座储金罐": "摧毁资源建筑",
        }
        for 文本, 类型 in 期望.items():
            self.assertEqual(识别任务类型(文本, 配置, 阵容, {"炸弹人"}), 类型, 文本)

    def test_指定兵种只在预检确认支持单位后才接(self):
        气球任务 = "在1场多人对战中赢得1颗胜利之星，至少需使用气球兵x1"
        亡灵任务 = "在1场多人对战中赢得1颗胜利之星，至少需使用亡灵x1"
        self.assertEqual(识别任务类型(气球任务, 配置, "", {"气球兵"}), "指定兵种")
        self.assertEqual(识别任务类型(亡灵任务, 配置, "", {"苍蝇"}), "指定兵种")
        self.assertIsNone(
            识别任务类型("在建筑大师对战中赢得胜利之星，至少需使用亡灵x1", 配置, "", {"苍蝇"})
        )
        # 未确认解锁、OCR 名称不支持或没有数量时都拒接。
        self.assertIsNone(识别任务类型(气球任务, 配置, "", set()))
        self.assertIsNone(识别任务类型("在多人对战中赢得胜利之星，至少需使用神秘兵x1", 配置, "", {"神秘兵"}))
        self.assertIsNone(识别任务类型("赢得1颗胜利之星，至少需使用", 配置, "雷龙x11", {"雷龙"}))
        self.assertIsNone(识别任务类型("赢得胜利之星，至少需使用攻城车x1", 配置, "攻城战车", {"攻城飞艇"}))

    def test_需要宝石或突袭都城的不接(self):
        for 文本 in ("花费50宝石", "在突袭周末中摧毁3个都城区", "在部落战中赢得3颗星", "训练100个野蛮人"):
            self.assertIsNone(识别任务类型(文本, 配置, "野蛮人x88"), 文本)

    def test_积分解析(self):
        self.assertEqual(解析积分([文字项("1508", (0, 0, 1, 1))]), 150)
        self.assertEqual(解析积分([文字项(" 300", (0, 0, 1, 1)), 文字项("5000黑", (0, 0, 1, 1))]), 300)
        self.assertIsNone(解析积分([文字项("8小時", (0, 0, 1, 1))]))
        self.assertEqual(解析个人积分("你的分3350/10000"), (3350, 10000))
        self.assertIsNone(解析个人积分("3天18小時"))

    def test_选择按层级积分和白名单(self):
        候选 = [
            任务候选(0, (1, 1), "掠夺金币", 150),
            任务候选(0, (2, 2), "掠夺黑油", 300),
            任务候选(0, (3, 3), "多人对战胜利", 800),
            任务候选(0, (4, 4), "掠夺圣水", 600, 冷却=True),
            任务候选(0, (5, 5), "摧毁资源建筑", 1000, 禁点原因="跳过"),
            任务候选(0, (6, 6), None, 900),
        ]
        self.assertEqual(选择任务(候选, 核心白名单, 配置).类型, "掠夺黑油")
        # 积分优先：胜利任务 800 分高于掠夺黑油 300 分
        self.assertEqual(选择任务(候选, 核心白名单 + ["多人对战胜利"], 配置).类型, "多人对战胜利")
        self.assertEqual(选择任务(候选[2:3], ["多人对战胜利"], 配置).类型, "多人对战胜利")
        self.assertIsNone(选择任务(候选[2:3], 核心白名单, 配置))
        self.assertIsNone(选择任务(候选[3:5], 核心白名单, 配置))

    def test_禁点文字(self):
        for 文本 in ("立即完成", "跳過冷卻", "重置任務", "使用寶石", "購買"):
            self.assertIsNotNone(含禁点文字(文本, 配置), 文本)
        self.assertIsNone(含禁点文字(文本_黑油, 配置))


class 流程测试(unittest.TestCase):
    def 标准卡片(self):
        卡片 = [dict(文本=文本_夜世界, 积分="150")] * 12
        卡片[7] = dict(文本=文本_拆建筑, 积分="150")
        卡片[8] = dict(文本=文本_金币, 积分="150")
        卡片[11] = dict(文本=文本_黑油, 积分=" 300")
        return 卡片

    def test_按白名单接积分最高的打鱼任务(self):
        游戏 = 模拟游戏(卡片=self.标准卡片())
        任务, 上下文, 日志, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "已接任务")
        self.assertEqual(游戏.开始点击, [11])
        self.assertEqual(游戏.状态, "home")
        self.assertGreater(上下文.数据库.状态["部落竞赛检查记录"]["下次检查时间"], 0)

    def test_接任务后记录积分和当前任务供界面显示(self):
        游戏 = 模拟游戏(卡片=self.标准卡片())
        任务, 上下文, _, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        记录 = 上下文.数据库.状态["部落竞赛检查记录"]
        self.assertEqual(记录["个人积分"], [3350, 10000])
        self.assertGreater(记录["个人积分时间"], 0)
        self.assertIn("300", 记录["当前任务"])

    def test_冷却期内不操作(self):
        游戏 = 模拟游戏(卡片=self.标准卡片())
        数据库 = 假数据库()
        任务, _, _, _, _ = 构造任务(游戏, 数据库=数据库)
        任务.执行()
        点击数 = len(游戏.点击记录)
        任务2, _, _, _, _ = 构造任务(游戏, 数据库=数据库)
        self.assertTrue(任务2.执行())
        self.assertEqual(len(游戏.点击记录), 点击数)

    def test_未开启时不操作(self):
        游戏 = 模拟游戏()
        设置 = SimpleNamespace(是否部落竞赛接任务=False)
        任务, _, _, _, _ = 构造任务(游戏, 设置=设置)
        self.assertTrue(任务.执行())
        self.assertEqual(游戏.点击记录, [])

    def test_详情出现禁点文字或宝石不点开始(self):
        卡片 = self.标准卡片()
        卡片[11] = dict(文本=文本_黑油, 积分="300", 附加="跳過")
        卡片[8] = dict(文本=文本_金币, 积分="150", 宝石=True)
        游戏 = 模拟游戏(卡片=卡片)
        任务, _, _, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "无可接任务")
        self.assertEqual(游戏.开始点击, [])
        self.assertEqual(游戏.状态, "home")

    def test_冷却卡不点(self):
        卡片 = self.标准卡片()
        卡片[11] = dict(文本=文本_黑油, 积分="300", 冷却=True)
        游戏 = 模拟游戏(卡片=卡片)
        任务, _, _, _, _ = 构造任务(游戏)
        任务.执行()
        self.assertEqual(游戏.开始点击, [8])

    def test_白名单外不接(self):
        游戏 = 模拟游戏()  # 全部是夜世界任务
        任务, _, _, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "无可接任务")
        self.assertEqual(游戏.开始点击, [])

    def test_活动结束直接跳过(self):
        游戏 = 模拟游戏(有部落竞赛=False)
        任务, 上下文, _, _, 时间 = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "入口不存在")
        self.assertEqual(游戏.状态, "home")  # 关闭了活动列表
        self.assertFalse(上下文.页面恢复失败)
        self.assertLess(时间["t"], 60)
        记录 = 上下文.数据库.状态["部落竞赛检查记录"]
        self.assertEqual(记录["结果"], "入口不存在")

    def test_活动结束时提醒领奖一次(self):
        游戏 = 模拟游戏(有部落竞赛=False)
        数据库 = 假数据库()
        数据库.状态["部落竞赛检查记录"] = {"本期见过入口": "2026-11"}
        任务, _, _, 通知, _ = 构造任务(游戏, 数据库=数据库)
        任务.执行()
        self.assertEqual(len(通知), 1)
        self.assertIn("领奖", 通知[0])

    def test_没有活动按钮不点击(self):
        游戏 = 模拟游戏(有活动按钮=False)
        任务, _, _, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "入口不存在")
        self.assertEqual(游戏.点击记录, [])

    def test_不在主世界不点击(self):
        游戏 = 模拟游戏()
        游戏.状态 = "battle"
        任务, _, _, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "非主世界")
        self.assertEqual(游戏.点击记录, [])

    def test_宝箱领奖页或低置信主页不误判活动结束120分钟冷却(self):
        for 场景, 页面返回 in (
            ("宝箱领奖页", SimpleNamespace(页面="宝箱领奖页", 世界=None, 可信度=0.96)),
            ("低置信主页0.56", SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.56)),
        ):
            with self.subTest(场景=场景):
                游戏 = 模拟游戏(有活动按钮=False)
                数据库 = 假数据库()
                数据库.状态["部落竞赛检查记录"] = {"本期见过入口": "2026-11"}
                任务, 上下文, _, 通知, _ = 构造任务(游戏, 数据库=数据库)
                上下文.识别点击画面 = lambda 强制=False, _r=页面返回: _r
                self.assertTrue(任务.执行())
                self.assertEqual(任务.结果, "非主世界")
                self.assertEqual(游戏.点击记录, [])
                self.assertEqual(通知, [])
                记录 = 上下文.数据库.状态["部落竞赛检查记录"]
                self.assertEqual(记录["结果"], "非主世界")
                self.assertNotEqual(记录["结果"], "入口不存在")
                # 确认即使首帧误过但找不到活动按钮复核仍非高置信主页时，同样拒绝误判入口不存在
                任务2, 上下文2, _, 通知2, _ = 构造任务(游戏, 数据库=假数据库())
                调用 = [0]

                def _先通过后掉出(强制=False, _r=页面返回):
                    调用[0] += 1
                    return (
                        SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.92)
                        if 调用[0] == 1
                        else _r
                    )

                上下文2.识别点击画面 = _先通过后掉出
                self.assertTrue(任务2.执行())
                self.assertEqual(任务2.结果, "非主世界")
                self.assertEqual(通知2, [])

    def test_个人积分已满不接任务并提醒(self):
        游戏 = 模拟游戏(卡片=self.标准卡片(), 个人积分="10000/10000")
        任务, _, _, 通知, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "已满分")
        self.assertEqual(游戏.开始点击, [])
        self.assertEqual(游戏.状态, "home")
        self.assertEqual(len(通知), 1)

    def test_面板不出现时步骤超时(self):
        游戏 = 模拟游戏(面板会出现=False)
        任务, 上下文, _, _, 时间 = 构造任务(游戏)
        结果 = 任务.执行()
        self.assertEqual(任务.结果, "面板未确认")
        # 未知画面没有可确认的关闭按钮：不盲点，标记页面恢复失败交给主流程。
        self.assertFalse(结果)
        self.assertTrue(上下文.页面恢复失败)
        self.assertLess(时间["t"], 配置["超时"]["总流程秒"] + 60)

    def test_总流程超时会中止并关闭面板(self):
        游戏 = 模拟游戏(卡片=self.标准卡片())
        任务, _, _, _, _ = 构造任务(游戏, 配置覆盖={"超时": {"步骤秒": 8, "总流程秒": 6, "轮询毫秒": 500}})
        self.assertTrue(任务.执行())
        # 总超时太短时扫卡阶段会因预算不足先收手（扫描未完成），否则抛总超时；都不得点开始。
        self.assertIn(任务.结果, ("超时", "扫描未完成"))
        self.assertEqual(游戏.开始点击, [])
        self.assertEqual(游戏.状态, "home")

    def test_已有进行中任务直接返回(self):
        游戏 = 模拟游戏(卡片=self.标准卡片(), 已有任务=True)
        任务, _, _, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "已有任务")
        # 只许关页面，和看一眼「奖励」页签（rc371 起提前想好奖励）；任务卡一个都不能点
        self.assertFalse([记录 for 记录 in 游戏.点击记录 if 记录[0] == "panel" and 记录[1:] not in ((709, 40), 任务.奖励页签)])
        self.assertEqual(游戏.状态, "home")

    def test_开始后没有放弃按钮记为超时(self):
        游戏 = 模拟游戏(卡片=self.标准卡片(), 开始后显示放弃=False)
        任务, _, _, _, _ = 构造任务(游戏)
        任务.执行()
        self.assertEqual(任务.结果, "超时")
        self.assertEqual(游戏.开始点击, [11])  # 只点了一次，没有重复点
        self.assertEqual(游戏.状态, "home")

    def test_开始后详情收起只剩进度和灰卡也算已接(self):
        游戏 = 模拟游戏(卡片=self.标准卡片(), 开始后显示放弃=False, 开始后收起详情=True)
        任务, _, 日志, _, _ = 构造任务(游戏)
        任务.执行()
        self.assertEqual(任务.结果, "已接任务")
        self.assertEqual(游戏.开始点击, [11])
        self.assertEqual(游戏.状态, "home")

    def test_开始确认不把页码当进度(self):
        游戏 = 模拟游戏(卡片=self.标准卡片())
        任务, _, _, _, _ = 构造任务(游戏)
        任务._截图 = lambda: np.full((600, 800, 3), (40, 160, 230), np.uint8)
        任务._OCR = lambda _图, _区域=None: [文字项("1/2", (400, 440, 420, 455)), 文字项("1508", (335, 233, 383, 262))]
        self.assertFalse(任务._任务已开始())
        任务._OCR = lambda _图, _区域=None: [文字项("0/12", (329, 223, 357, 241))]
        self.assertTrue(任务._任务已开始())
        任务._OCR = lambda _图, _区域=None: [文字项("放棄", (494, 407, 524, 430))]
        self.assertTrue(任务._任务已开始())

    def test_详情仍显示开始时灰底不算已接(self):
        游戏 = 模拟游戏(卡片=self.标准卡片())
        任务, _, _, _, _ = 构造任务(游戏)
        任务._截图 = lambda: np.full((600, 800, 3), (128, 128, 128), np.uint8)
        任务._OCR = lambda _图, _区域=None: [文字项("開始", (494, 407, 524, 430))]
        self.assertFalse(任务._任务已开始())

    def test_未校准或缺模板时不点击(self):
        游戏 = 模拟游戏(卡片=self.标准卡片())
        任务, _, _, _, _ = 构造任务(游戏, 配置覆盖={"已校准": False})
        self.assertTrue(任务.执行())
        self.assertEqual(游戏.点击记录, [])
        游戏2 = 模拟游戏(卡片=self.标准卡片())
        任务2, _, _, _, _ = 构造任务(游戏2, 配置覆盖={"必需模板": ["不存在的模板"]})
        self.assertTrue(任务2.执行())
        self.assertEqual(游戏2.点击记录, [])

    def test_官方API显示满分时不打开面板(self):
        游戏 = 模拟游戏(卡片=self.标准卡片())
        数据库 = 假数据库()
        数据库.状态["部落竞赛检查记录"] = {"官方API": {"期号": "2026-11", "基线": 100000}}
        任务, _, _, _, _ = 构造任务(游戏, 数据库=数据库, 官方摘要=SimpleNamespace(部落竞赛累计积分=104000))
        self.assertTrue(任务.执行())
        self.assertEqual(游戏.点击记录, [])


class 详情超时与扫描预算测试(unittest.TestCase):
    """事项 #38：rc154 实机 12 张卡逐张点详情，冷却卡每张白等 8 秒+，7 分钟总超时耗尽前
    一次都没挑过任务，每 30 分钟重复一遍。"""

    设置 = staticmethod(lambda: SimpleNamespace(
        是否部落竞赛接任务=True,
        部落竞赛任务白名单=list(核心白名单),
        部落竞赛检查间隔分钟=30,
        部落竞赛个人积分上限=4000,
    ))

    def test_连续三张详情超时就停手关面板并冷却30分钟(self):
        卡片 = [dict(文本=文本_夜世界, 积分="150", 冷却=True)] * 3 + [dict(文本=文本_金币, 积分="300")] * 9
        游戏 = 模拟游戏(卡片=卡片)
        任务, 上下文, 日志, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "详情超时")
        self.assertEqual(游戏.开始点击, [])
        self.assertEqual(游戏.状态, "home")
        self.assertFalse(上下文.页面恢复失败)
        点卡 = [记录 for 记录 in 游戏.点击记录 if 记录[0] == "panel" and 记录[1:] not in ((160, 500), (709, 40))]
        self.assertEqual(len(点卡), 3)  # 第 4 张起不再点
        记录 = 上下文.数据库.状态["部落竞赛检查记录"]
        self.assertEqual(记录["结果"], "详情超时")
        self.assertAlmostEqual(记录["下次检查时间"] - 记录["时间"], 30 * 60, delta=1)
        self.assertEqual(记录["详情超时卡"]["日期"], "2026-11-24")
        self.assertEqual(len(记录["详情超时卡"]["卡位"]), 3)
        self.assertTrue(any("连续 3 张任务卡详情超时" in 条 for 条 in 日志), 日志)

    def test_今日详情超时过的卡位直接跳过不再点开(self):
        卡片 = [dict(文本=文本_夜世界, 积分="150", 冷却=True)] * 3 + [dict(文本=文本_夜世界, 积分="150")] * 8
        卡片.append(dict(文本=文本_金币, 积分="300"))
        游戏 = 模拟游戏(卡片=卡片)
        数据库 = 假数据库()
        数据库.状态["部落竞赛检查记录"] = {"详情超时卡": {
            "日期": "2026-11-24", "卡位": [[0, 341, 165], [0, 438, 165], [0, 535, 165]]}}
        任务, _, 日志, _, _ = 构造任务(游戏, 数据库=数据库)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "已接任务")
        self.assertEqual(游戏.开始点击, [11])
        点过 = {记录[1:] for 记录 in 游戏.点击记录 if 记录[0] == "panel"}
        for 位置 in ((341, 165), (438, 165), (535, 165)):
            self.assertNotIn(位置, 点过)
        self.assertTrue(any("跳过今日详情超时过的卡" in 条 for 条 in 日志), 日志)

    def test_昨天的详情超时卡位不再跳过(self):
        游戏 = 模拟游戏(卡片=流程测试.标准卡片(None))
        数据库 = 假数据库()
        数据库.状态["部落竞赛检查记录"] = {"详情超时卡": {"日期": "2026-11-23", "卡位": [[0, 341, 165]]}}
        任务, _, _, _, _ = 构造任务(游戏, 数据库=数据库)
        任务.执行()
        self.assertIn((341, 165), {记录[1:] for 记录 in 游戏.点击记录 if 记录[0] == "panel"})

    def test_扫描时间预算不足时用已读卡挑选而不是耗尽总超时(self):
        # 冷却卡和夜世界卡交替（不触发连续超时上限），每张冷却卡白等 8 秒+
        卡片 = [dict(文本=文本_金币, 积分="300")]
        for 序 in range(11):
            卡片.append(dict(文本=文本_夜世界, 积分="150", 冷却=序 % 2 == 0))
        游戏 = 模拟游戏(卡片=卡片)
        任务, _, 日志, _, _ = 构造任务(
            游戏, 配置覆盖={"超时": {"步骤秒": 8, "总流程秒": 60, "轮询毫秒": 500, "选择预留秒": 90}})
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "已接任务")
        self.assertEqual(游戏.开始点击, [0])
        self.assertEqual(游戏.状态, "home")
        self.assertTrue(any("停止扫描" in 条 for 条 in 日志), 日志)

    def test_预算不足且已读卡没有可接任务时返回扫描未完成(self):
        卡片 = [dict(文本=文本_夜世界, 积分="150", 冷却=序 % 2 == 0) for 序 in range(12)]
        游戏 = 模拟游戏(卡片=卡片)
        任务, 上下文, _, _, _ = 构造任务(
            游戏, 配置覆盖={"超时": {"步骤秒": 8, "总流程秒": 60, "轮询毫秒": 500}})
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "扫描未完成")
        self.assertEqual(游戏.开始点击, [])
        self.assertEqual(游戏.状态, "home")
        记录 = 上下文.数据库.状态["部落竞赛检查记录"]
        self.assertAlmostEqual(记录["下次检查时间"] - 记录["时间"], 30 * 60, delta=1)

    def test_复核时选中卡详情超时就停手不顺延点其他卡(self):
        游戏 = 模拟游戏()
        任务, _, 日志, _, _ = 构造任务(游戏)
        任务._扫描任务卡 = lambda: [
            任务候选(0, (341, 165), "掠夺金币", 300, 文本=文本_金币),
            任务候选(0, (438, 165), "掠夺黑油", 150, 文本=文本_黑油),
        ]
        任务._识别详情 = lambda: None
        游戏.状态 = "panel"
        任务._截止 = 9999.0
        结果 = 任务._处理面板({"图像": np.full((600, 800, 3), (40, 160, 230), np.uint8), "文字": []})
        self.assertEqual(结果, "详情超时")
        选中点击 = [条 for 条 in 日志 if "点击选中的任务卡" in 条]
        self.assertEqual(len(选中点击), 1, 日志)
        self.assertEqual(游戏.开始点击, [])

    def test_详情超时护栏不点宝石购买跳过重置加速(self):
        禁点 = 配置["OCR"]["禁点关键词"]
        for 词 in ("宝石", "购买", "跳过", "重置"):
            self.assertTrue(any(词 in 规 for 规 in map(模块.规范文本, 禁点)), 词)


class 点开别的活动模拟(模拟游戏):
    """点『开启』（或活动按钮）后前 N 次打开的是别的活动面板：有红 X，没有『部落竞赛』标题。"""

    def __init__(self, *参数, 错误次数=99, 错在="开启", X附近文字=None, **键参数):
        super().__init__(*参数, **键参数)
        self.剩余错误 = 错误次数
        self.错在 = 错在
        self.X附近文字 = X附近文字
        self.关错误面板次数 = 0

    def 点击(self, x, y):
        近 = lambda 点: abs(x - 点[0]) <= 30 and abs(y - 点[1]) <= 30
        if self.状态 == "other":
            self.点击记录.append((self.状态, x, y))
            if 近((709, 40)):
                self.关错误面板次数 += 1
                self.状态 = "home"
            return True
        if self.剩余错误 > 0:
            if self.错在 == "开启" and self.状态 == "events" and 近((592, 492)):
                self.点击记录.append((self.状态, x, y))
                self.剩余错误 -= 1
                self.状态 = "other"
                return True
            if self.错在 == "活动按钮" and self.状态 == "home" and 近((196, 556)):
                self.点击记录.append((self.状态, x, y))
                self.剩余错误 -= 1
                self.状态 = "other"
                return True
            if self.错在 == "无反应" and self.状态 == "home" and 近((196, 556)):
                self.点击记录.append((self.状态, x, y))
                self.剩余错误 -= 1
                return True
        return super().点击(x, y)

    def ocr结果(self):
        if self.状态 == "other":
            结果 = [ocr("鑄造大師挑戰", 140, 110, 260, 130), ocr("攻擊", 560, 290, 620, 310)]
            if self.X附近文字:
                结果.append(ocr(self.X附近文字, 620, 60, 700, 80))
            return 结果
        return super().ocr结果()

    def 模板(self, 名称, 区域):
        if self.状态 == "other":
            点 = (709, 40) if 名称 == "关闭按钮" else None
            if 点 and 区域 is not None:
                x1, y1, x2, y2 = 区域
                if not (x1 <= 点[0] <= x2 and y1 <= 点[1] <= y2):
                    return None
            return 点
        return super().模板(名称, 区域)


class 入口护栏测试(unittest.TestCase):
    """事项 #38：实机看到脚本打开的不是部落竞赛（别的活动面板）然后卡住。"""

    def 卡片(self):
        return 流程测试.标准卡片(None)

    def 识别页面(self, 游戏):
        return lambda 强制=False: SimpleNamespace(
            页面="主世界主页" if 游戏.状态 == "home" else "未知", 世界="主世界", 可信度=0.9)

    def test_点开别的活动面板时安全关X重试后放弃并冷却(self):
        游戏 = 点开别的活动模拟(卡片=self.卡片())
        任务, 上下文, 日志, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "入口异常")
        self.assertEqual(游戏.状态, "home")
        self.assertFalse(上下文.页面恢复失败)
        self.assertEqual(游戏.关错误面板次数, 2)  # 入口重试 2 次，每次都只点红 X
        self.assertEqual(游戏.开始点击, [])
        self.assertFalse([记录 for 记录 in 游戏.点击记录 if 记录[0] == "other" and 记录[1:] != (709, 40)])
        记录 = 上下文.数据库.状态["部落竞赛检查记录"]
        self.assertEqual(记录["结果"], "入口异常")
        self.assertAlmostEqual(记录["下次检查时间"] - 记录["时间"], 30 * 60, delta=1)
        现场 = sorted(Path(上下文.待命现场目录).glob("clan_entry_*.png"))
        self.assertEqual(len(现场), 2)
        self.assertTrue(any("放弃本轮" in 条 for 条 in 日志), 日志)

    def test_第一次点开别的活动第二次进入竞赛正常接任务(self):
        游戏 = 点开别的活动模拟(卡片=self.卡片(), 错误次数=1)
        任务, 上下文, _, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "已接任务")
        self.assertEqual(游戏.关错误面板次数, 1)
        self.assertEqual(游戏.开始点击, [11])
        self.assertEqual(游戏.状态, "home")

    def test_活动按钮打开的不是活动列表也安全关闭重试(self):
        游戏 = 点开别的活动模拟(卡片=self.卡片(), 错在="活动按钮")
        任务, 上下文, _, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "入口异常")
        self.assertEqual(游戏.关错误面板次数, 2)
        self.assertEqual(游戏.状态, "home")
        self.assertFalse(上下文.页面恢复失败)

    def test_点活动按钮没反应时重试后放弃不卡住(self):
        游戏 = 点开别的活动模拟(卡片=self.卡片(), 错在="无反应")
        任务, 上下文, _, _, 时间 = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "入口异常")
        self.assertEqual(游戏.状态, "home")
        self.assertLess(时间["t"], 配置["超时"]["总流程秒"])

    def test_错误面板X附近有宝石购买字样时不点X(self):
        游戏 = 点开别的活动模拟(卡片=self.卡片(), X附近文字="購買")
        任务, 上下文, 日志, _, _ = 构造任务(游戏)
        结果 = 任务.执行()
        self.assertEqual(任务.结果, "面板未确认")
        self.assertEqual(游戏.关错误面板次数, 0)
        self.assertFalse(结果)
        self.assertTrue(上下文.页面恢复失败)
        self.assertTrue(any("不点击" in 条 for 条 in 日志), 日志)

    def test_开启按钮不越过下一张活动卡(self):
        游戏 = 模拟游戏()
        任务, _, _, _, _ = 构造任务(游戏)
        任务._截止 = 9999.0
        任务._截图 = lambda: np.zeros((600, 800, 3), np.uint8)
        # 部落竞赛卡在下方露出标题和描述，『开启』按钮还在列表外；下一张卡的绿色『攻击』在标题下 100 像素
        任务._OCR = lambda _图, _区域=None: [
            文字项("部落競賽", (140, 368, 200, 384)),
            文字项("剩餘時間：", (520, 368, 580, 384)),
            文字项("泰坦衝突賽季", (140, 440, 230, 456)),
            文字项("剩餘時間：", (520, 440, 580, 456)),
        ]
        区域记录 = []
        任务._匹配模板 = lambda 图像, 名称, 区域=None: 区域记录.append(区域) or (
            (592, 500) if 名称 == "开启按钮" and 区域 and 区域[3] >= 500 else None)
        任务._滑动 = lambda *_a: None
        任务._延时 = lambda *_a: None
        self.assertIsNone(任务._找部落竞赛开启())
        self.assertTrue(区域记录)
        self.assertTrue(all(区域[3] < 440 for 区域 in 区域记录 if 区域), 区域记录)

    def test_慢识别时等待期间持续写心跳日志(self):
        游戏 = 模拟游戏(卡片=self.卡片(), 面板会出现=False)
        任务, _, 日志, _, 时间 = 构造任务(游戏, 配置覆盖={"超时": {"步骤秒": 60, "总流程秒": 420, "轮询毫秒": 500}})
        原识别 = 任务._识别竞赛面板

        def 慢识别():
            时间["t"] += 9
            return 原识别()

        任务._识别竞赛面板 = 慢识别
        任务.执行()
        self.assertTrue(any("仍在等待部落竞赛面板" in 条 for 条 in 日志), 日志)


class 心跳测试(unittest.TestCase):
    """REVISE：单次识别阻塞超过 60 秒不能被判无心跳；真正死锁超过总超时 + 宽限仍要被停。"""

    宽限 = 5  # 自动化机器人.心跳超时宽限秒数

    def 构造(self):
        游戏 = 模拟游戏(卡片=流程测试.标准卡片(None))
        任务, 上下文, _, _, 时间 = 构造任务(游戏)
        心跳 = []  # (记录时间, 下次超时)

        def 记录(文本, 超时=60, *a, **k):
            心跳.append((时间["t"], 时间["t"] + float(超时)))

        上下文.置脚本状态 = 记录
        return 游戏, 任务, 心跳, 时间

    def 已判无心跳(self, 心跳, 当前):
        return 当前 > 心跳[-1][1] + self.宽限

    def test_单次识别阻塞90秒不被判无心跳(self):
        游戏, 任务, 心跳, 时间 = self.构造()
        原识别 = 任务._活动列表已打开
        检查点 = []

        def 阻塞识别():
            if not 检查点:
                开始 = 时间["t"]
                时间["t"] += 90  # OCR/截图卡住 90 秒，期间没有任何日志
                检查点.append(self.已判无心跳([项 for 项 in 心跳 if 项[0] <= 开始], 时间["t"]))
            return 原识别()

        任务._活动列表已打开 = 阻塞识别
        self.assertTrue(任务.执行())
        self.assertEqual(检查点, [False])
        self.assertEqual(任务.结果, "已接任务")

    def test_死锁超过总超时加宽限仍会被判无心跳(self):
        游戏, 任务, 心跳, 时间 = self.构造()
        总超时 = 配置["超时"]["总流程秒"]

        class _死锁(Exception):
            pass

        def 死锁识别():
            # 用异常代表“永不返回”：此后不会再有任何日志
            raise _死锁()

        任务._活动列表已打开 = 死锁识别
        任务._截止 = 任务._时钟() + 总超时
        try:
            任务._流程()
        except _死锁:
            pass
        最后 = 心跳[-1]
        # 死锁一直不返回：总超时 + 心跳宽限之后监控必然判定无心跳
        self.assertTrue(self.已判无心跳(心跳, 最后[0] + 总超时 + 30 + self.宽限 + 1))
        # 心跳有效期不会无限延长
        self.assertLessEqual(最后[1] - 最后[0], 总超时 + 30)

    def test_流程外日志仍按默认60秒(self):
        游戏, 任务, 心跳, 时间 = self.构造()
        任务._截止 = 0.0
        任务._日志("测试")
        self.assertEqual(心跳[-1][1] - 心跳[-1][0], 60.0)

    def test_旧上下文只接受一个参数也能写日志(self):
        游戏 = 模拟游戏()
        任务, 上下文, _, _, _ = 构造任务(游戏)
        日志 = []
        上下文.置脚本状态 = lambda 文本: 日志.append(文本)
        任务._截止 = 9999.0
        任务._日志("x")
        self.assertEqual(日志, ["部落竞赛：x"])


class 辅助函数测试(unittest.TestCase):
    def test_官方API基线与满分(self):
        现在 = datetime(2026, 11, 24)
        满分, 记录 = 官方API判断满分(5000, None, 4000, 现在)
        self.assertIsNone(满分)
        self.assertEqual(记录, {"期号": "2026-11", "基线": 5000})
        self.assertFalse(官方API判断满分(8000, 记录, 4000, 现在)[0])
        self.assertTrue(官方API判断满分(9000, 记录, 4000, 现在)[0])
        # 换月重新取基线
        self.assertIsNone(官方API判断满分(9000, 记录, 4000, datetime(2026, 12, 22))[0])
        self.assertIsNone(官方API判断满分(None, 记录, 4000, 现在)[0])

    def test_旧配置把部落竞赛插到主世界刷资源之前(self):
        self.assertEqual(
            规范化任务计划顺序(["wall", "main_resource", "night_resource"])[:4],
            ["wall", "event", "main_star_bonus", "main_resource"],
        )
        self.assertEqual(规范化任务计划顺序(["night_resource"])[0], "night_resource")
        self.assertEqual(玩家设置().任务计划顺序[:4], ["event", "main_star_bonus", "ranked_battle", "main_resource"])
        self.assertFalse(玩家设置().是否部落竞赛接任务)
        self.assertEqual(玩家设置().部落竞赛个人积分上限, 0)
        self.assertEqual(玩家设置(部落竞赛任务白名单=["掠夺黑油", "瞎写"]).部落竞赛任务白名单, ["掠夺黑油"])

    def test_资源优先读EXE同级目录(self):
        with tempfile.TemporaryDirectory() as 临时:
            根 = Path(临时)
            for 子 in ("外部", "外部/_internal"):
                路径 = 根 / 子 / "资源" / "活动"
                路径.mkdir(parents=True)
                (路径 / "部落竞赛.json").write_text('{"来源": "%s"}' % 子, encoding="utf-8")
            with patch.object(sys, "frozen", True, create=True), \
                    patch.object(sys, "executable", str(根 / "外部" / "部落冲突.exe")), \
                    patch.object(sys, "_MEIPASS", str(根 / "外部" / "_internal"), create=True):
                self.assertEqual(加载配置()["来源"], "外部")
                (根 / "外部" / "资源" / "活动" / "部落竞赛.json").unlink()
                self.assertEqual(加载配置()["来源"], "外部/_internal")

    def test_真实模板能在画面中定位(self):
        import cv2
        游戏 = 模拟游戏()
        任务, _, _, _, _ = 构造任务(游戏)
        del 任务._匹配模板  # 恢复真实实现
        模板 = 任务._读模板("开始按钮")[0]
        画面 = np.full((600, 800, 3), 40, np.uint8)
        th, tw = 模板.shape[:2]
        画面[380:380 + th, 450:450 + tw] = 模板
        点 = 任务._匹配模板(画面, "开始按钮")
        self.assertIsNotNone(点)
        self.assertLessEqual(abs(点[0] - (450 + tw // 2)), 2)
        self.assertIsNone(任务._匹配模板(np.zeros((600, 800, 3), np.uint8), "开始按钮"))
        self.assertEqual(任务.缺少的模板(), [])


class 复核与拆墙及优化测试(unittest.TestCase):
    def test_拆墙OCR错字与右边界截断修复且不误判非拆墙任务(self):
        self.assertEqual(配置["面板"]["详情相对开始文字"][2], 85)
        正面用例 = (
            "暴力拆墙在多人游戏中摧毁100块城",
            "暴力拆摘在多人游戏中摧毁100块城",
            "暴力拆瘤在多人对战中摧毁50块城",
            "暴力拆牆在多人對戰中摧毀100塊城牆",
            "在多人对战中摧毁25境城",
        )
        for 文本 in 正面用例:
            self.assertEqual(识别任务类型(文本, 配置, 可用单位={"炸弹人"}), "拆墙", 文本)
        反面用例 = (
            ("在多人对战中摧毁1个部落城堡", "摧毁指定建筑"),
            ("在突袭周末中摧毁3个都城区", None),
            ("在多人对战中摧毁75座建筑", "拆毁建筑"),
        )
        for 文本, 预期 in 反面用例:
            self.assertEqual(识别任务类型(文本, 配置), 预期, 文本)

        # 验证详情框右边界放宽后，右侧 x=开始右+75 的文本仍被纳入（例如 "100块城墙"）
        游戏 = 模拟游戏()
        任务, _, _, _, _ = 构造任务(游戏)
        任务._截图 = lambda: np.full((600, 800, 3), (40, 160, 230), np.uint8)
        任务._OCR = lambda _图, _区域=None: [
            文字项("開始", (494, 407, 524, 430)),
            文字项("暴力拆墙摧毁100块", (365, 290, 560, 312)),
            文字项("城墙", (590, 290, 608, 312)),
            文字项("600", (360, 375, 405, 405)),
        ]
        详情 = 任务._识别详情()
        self.assertIsNotNone(详情)
        self.assertIn("100块城墙", 详情["文本"])

    def test_复核不一致打印原文并返回独立状态且自动顺延次优候选(self):
        # 600 分摧毁资源建筑卡复核时变成夜世界（模拟卡片错位），同面板还有 300 分掠夺金币和 150 分拆建筑
        游戏 = 模拟游戏()
        任务, _, 日志, _, _ = 构造任务(
            游戏,
            设置=SimpleNamespace(
                是否部落竞赛接任务=True,
                部落竞赛任务白名单=["摧毁资源建筑", "掠夺金币", "拆毁建筑"],
                部落竞赛检查间隔分钟=30,
                部落竞赛个人积分上限=4000,
            ),
        )
        候选列表 = [
            任务候选(0, (341, 165), "摧毁资源建筑", 600, 文本="在多人对战中摧毁5座金矿"),
            任务候选(0, (438, 165), "掠夺金币", 300, 文本=文本_金币),
            任务候选(0, (535, 165), "拆毁建筑", 150, 文本=文本_拆建筑),
        ]
        任务._扫描任务卡 = lambda: 候选列表
        复核详情队列 = [
            {"文本": "在建筑大师战斗中摧毁3个实验室", "积分": 600, "开始点": (507, 418), "禁点": None, "冷却": False},
            {"文本": 文本_金币, "积分": 300, "开始点": (507, 418), "禁点": None, "冷却": False},
        ]
        任务._识别详情 = lambda: 复核详情队列.pop(0) if 复核详情队列 else None
        任务._任务已开始 = lambda 允许弹窗=True: True

        游戏.状态 = "panel"
        任务._截止 = 9999.0
        彩色图 = np.full((600, 800, 3), (40, 160, 230), dtype=np.uint8)
        结果 = 任务._处理面板({"图像": 彩色图, "文字": []})
        self.assertEqual(结果, "已接任务")
        self.assertTrue(any("复核任务类型不一致" in 条 and "实验室" in 条 for 条 in 日志), 日志)
        self.assertFalse(any("护栏阻止" in 条 for 条 in 日志), 日志)

        # 全员复核不一致时应明确返回『复核不一致』，不得覆盖为『护栏阻止』
        任务._识别详情 = lambda: {
            "文本": "向部落成员增援部队", "积分": 300, "开始点": (507, 418), "禁点": None, "冷却": False
        }
        日志.clear()
        结果2 = 任务._处理面板({"图像": 彩色图, "文字": []})
        self.assertEqual(结果2, "复核不一致")
        self.assertTrue(any("增援部队" in 条 for 条 in 日志), 日志)

    def test_灰卡冷却跳过与翻页到底去重(self):
        游戏 = 模拟游戏()
        任务, _, 日志, _, _ = 构造任务(游戏)
        任务._截止 = 9999.0
        # 构造带纹理的高饱和彩色背景图 + 两张低饱和灰卡（第1张与第3张）
        rng = np.random.default_rng(7)
        页图0 = rng.integers(80, 210, (600, 800, 3), dtype=np.uint8)
        # 确保卡片区高饱和
        页图0[:, :, 0] = 30
        页图0[:, :, 1] = 170
        页图0[:, :, 2] = 220
        # 保留第1张和第3张灰卡（低饱和高亮度）
        for cx, cy in ((341, 165), (535, 165)):
            页图0[cy - 45:cy + 5, cx - 30:cx + 30] = (150, 150, 150)

        # 页1 完全不同（有纹理），页2 与页1 一致（模拟滑到底无新卡）
        页图1 = np.full((600, 800, 3), (40, 180, 230), dtype=np.uint8)
        页图1[120:420, 300:660:20] = (20, 220, 240)
        页图2 = 页图1.copy()

        页画面 = {0: 页图0, 1: 页图1, 2: 页图2}
        切换记录 = []
        原切页 = 任务._切换到页

        def _记录切页(当前页, 目标页):
            切换记录.append(目标页)
            任务._当前页 = 目标页
            return 目标页

        任务._切换到页 = _记录切页
        任务._截图 = lambda: 页画面[getattr(任务, "_当前页", 0)]
        # (x1+x2)//2 - 15 = cx, y1 - 50 = 165 => y1 = 215
        任务._OCR = lambda _图, _区域=None: [
            文字项("300", (336, 215, 376, 245)),
            文字项("300", (433, 215, 473, 245)),
            文字项("300", (530, 215, 570, 245)),
        ] if getattr(任务, "_当前页", 0) == 0 else []
        点开位置 = []

        def _假读详情(页, 位置):
            点开位置.append((页, 位置))
            return 任务候选(页=页, 位置=位置, 类型="掠夺金币", 积分=300, 文本=f"金币{页}{位置}")

        任务._读取详情 = _假读详情
        任务._关闭详情 = lambda: None
        任务._配置 = dict(任务.配置)
        任务._配置["面板"] = dict(任务.配置["面板"])
        任务._配置["面板"]["页"] = [
            {"滑动": None, "卡片": [(341, 165), (438, 165), (535, 165)]},
            {"滑动": [700, 420, 700, 130], "卡片": [(341, 360)]},
            {"滑动": [700, 420, 700, 130], "卡片": [(438, 360)]},
        ]

        候选 = 任务._扫描任务卡()
        # 第0页两张灰卡（341,165）与（535,165）应被跳过不点开详情；页2 与页1 指纹一致应提前结束
        self.assertEqual(切换记录, [0, 1, 2])
        self.assertNotIn((0, (341, 165)), 点开位置)
        self.assertNotIn((0, (535, 165)), 点开位置)
        self.assertIn((0, (438, 165)), 点开位置)
        self.assertIn((1, (341, 360)), 点开位置)
        self.assertNotIn((2, (438, 360)), 点开位置)
        self.assertTrue(any(c.冷却 and c.位置 == (341, 165) for c in 候选))
        self.assertTrue(any("提前结束" in 条 for 条 in 日志), 日志)

        # 验证从页2回滑到页0会循环2次
        滑动记录 = []
        任务._滑动 = lambda s: 滑动记录.append(s) or True
        任务._延时 = lambda *_a: None
        原切页(2, 0)
        self.assertEqual(len(滑动记录), 2)

    def test_回营过渡帧日志同状态节流但状态变化立即记录(self):
        from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务

        任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
        任务._可接续主世界页面可信 = lambda 结果: 结果.页面 == "主世界主页" and 结果.可信度 >= 0.7
        状态列表 = [
            SimpleNamespace(页面="战斗结算", 世界=None, 可信度=0.92),
            SimpleNamespace(页面="战斗结算", 世界=None, 可信度=0.92),
            SimpleNamespace(页面="战斗结算", 世界=None, 可信度=0.92),
            SimpleNamespace(页面="战斗过渡", 世界=None, 可信度=0.88),
            SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.95),
            SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.95),
        ]
        idx = [0]
        日志 = []
        现在时间 = [100.0]

        class 假识别器:
            def 识别(self, _图, 战斗中=False):
                结果 = 状态列表[min(idx[0], len(状态列表) - 1)]
                idx[0] += 1
                return 结果

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)),
            _获取点击页面识别器=lambda: 假识别器(),
            置脚本状态=lambda 文本: 日志.append(文本),
            脚本延时=lambda _ms: None,
        )

        def 假单调():
            现在时间[0] += 0.5
            return 现在时间[0]

        with patch("任务流程.主世界打鱼.等待战斗结束并回营.检测游戏登录状态任务._检测断线弹窗", return_value=(False, (0, 0))), \
                patch("任务流程.主世界打鱼.等待战斗结束并回营.奖励宝箱.识别宝箱页", return_value=None), \
                patch("任务流程.主世界打鱼.等待战斗结束并回营.time.monotonic", side_effect=假单调):
            self.assertTrue(任务.等待主界面就绪(上下文))

        未确认日志 = [条 for 条 in 日志 if "回营后尚未确认主世界" in 条]
        self.assertEqual(len(未确认日志), 2, 日志)
        self.assertIn("当前=战斗结算", 未确认日志[0])
        self.assertIn("当前=战斗过渡", 未确认日志[1])


if __name__ == "__main__":
    unittest.main()


class 打鱼间隙检查部落竞赛测试(unittest.TestCase):
    def _机器人(self, 结果=True):
        from 线程.自动化机器人 import 自动化机器人
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人._执行部落竞赛计划 = Mock(return_value=结果)
        return 机器人

    def test_未启用event时不检查(self):
        机器人 = self._机器人()
        上下文 = SimpleNamespace(_启用任务键集合=frozenset({"main_resource"}), 置脚本状态=Mock())
        self.assertTrue(机器人._打鱼间隙检查部落竞赛(上下文))
        机器人._执行部落竞赛计划.assert_not_called()

    def test_启用event时每场前都交给模块按冷却判断(self):
        机器人 = self._机器人()
        上下文 = SimpleNamespace(_启用任务键集合=frozenset({"event", "main_resource"}), 置脚本状态=Mock())
        self.assertTrue(机器人._打鱼间隙检查部落竞赛(上下文))
        self.assertTrue(机器人._打鱼间隙检查部落竞赛(上下文))
        self.assertEqual(机器人._执行部落竞赛计划.call_count, 2)

    def test_托管自己排了竞赛时也每场前检查(self):
        机器人 = self._机器人()
        基础 = dict(_启用任务键集合=frozenset({"account_hosting"}), 置脚本状态=Mock())
        for 在托管, 带着, 次数 in ((True, True, 1), (True, False, 1), (False, True, 1)):
            上下文 = SimpleNamespace(**基础, _当前处于托管全包调度=在托管, _托管带着竞赛=带着)
            self.assertTrue(机器人._打鱼间隙检查部落竞赛(上下文))
            self.assertEqual(机器人._执行部落竞赛计划.call_count, 次数)

    def test_检查失败时禁止进攻并标记页面恢复失败(self):
        机器人 = self._机器人(结果=False)
        上下文 = SimpleNamespace(
            _启用任务键集合=frozenset({"event"}), 置脚本状态=Mock(), 页面恢复失败=False
        )
        self.assertFalse(机器人._打鱼间隙检查部落竞赛(上下文))
        self.assertTrue(上下文.页面恢复失败)

    def test_没有启用任务集合的旧调用方不检查(self):
        机器人 = self._机器人()
        self.assertTrue(机器人._打鱼间隙检查部落竞赛(SimpleNamespace()))
        机器人._执行部落竞赛计划.assert_not_called()


class 新白名单选择测试(unittest.TestCase):
    def test_同分时选完成快的(self):
        全部 = list(模块.加载配置()["白名单"].keys())
        候选 = [
            任务候选(0, (1, 1), "摧毁率", 600),
            任务候选(0, (2, 2), "摧毁防御建筑", 600),
            任务候选(0, (3, 3), "多人对战胜利", 600),
        ]
        self.assertEqual(选择任务(候选, 全部, 配置).类型, "摧毁防御建筑")
        候选 = [
            任务候选(0, (1, 1), "拆墙", 150),
            任务候选(0, (2, 2), "摧毁资源建筑", 150),
            任务候选(0, (3, 3), "掠夺金币", 150),
            任务候选(0, (4, 4), "拆毁建筑", 150),
        ]
        self.assertEqual(选择任务(候选, 全部, 配置).类型, "掠夺金币")
        self.assertEqual(选择任务(候选[:2] + 候选[3:], 全部, 配置).类型, "摧毁资源建筑")
        # 墙类任务已拉黑：即使白名单含拆墙、同分也选拆建筑
        self.assertEqual(选择任务([候选[0], 候选[3]], 全部, 配置).类型, "拆毁建筑")

    def test_设置默认全选且旧默认四项自动升级(self):
        from 数据库.任务数据库 import 部落竞赛白名单选项
        self.assertEqual(玩家设置().部落竞赛任务白名单, list(部落竞赛白名单选项))
        旧 = ["掠夺金币", "掠夺圣水", "掠夺黑油", "摧毁资源建筑"]
        self.assertEqual(玩家设置(部落竞赛任务白名单=旧).部落竞赛任务白名单, list(部落竞赛白名单选项))
        # 用户自己选的其它组合保持不变；拆墙已不是可选项，残留项被过滤
        self.assertEqual(玩家设置(部落竞赛任务白名单=["掠夺黑油", "拆墙"]).部落竞赛任务白名单, ["掠夺黑油"])

    def test_配置白名单与设置选项一一对应(self):
        from 数据库.任务数据库 import 部落竞赛白名单选项
        # 拆墙定义保留在资源里只用于识别后拉黑，不再是设置选项
        self.assertEqual(set(模块.加载配置()["白名单"]) - {"拆墙"}, set(部落竞赛白名单选项))


class 墙类任务拉黑测试(unittest.TestCase):
    """主人令：部落竞赛拉黑所有拆墙/城墙/墙壁类任务，不论白名单；捐兵、夜世界仍不接。"""

    线上旧白名单 = [
        "掠夺金币", "掠夺圣水", "掠夺黑油", "摧毁资源建筑", "拆毁建筑",
        "摧毁防御建筑", "摧毁指定建筑", "多人对战胜利", "摧毁率",
    ]

    def test_默认白名单与可选项不含拆墙且不再迁移补拆墙(self):
        from 数据库.任务数据库 import 任务数据库, 部落竞赛白名单选项, 部落竞赛默认白名单
        import 数据库.任务数据库 as 库模块

        self.assertNotIn("拆墙", 部落竞赛默认白名单)
        self.assertNotIn("拆墙", 部落竞赛白名单选项)
        self.assertNotIn("拆墙", 玩家设置().部落竞赛任务白名单)
        self.assertFalse(hasattr(库模块, "部落竞赛补拆墙迁移键"))
        with tempfile.TemporaryDirectory() as 目录:
            路径 = os.path.join(目录, "任务系统.db")
            库 = 任务数据库(路径)
            with 库._获取连接() as conn:
                conn.execute("DELETE FROM 系统配置")
                conn.commit()
            库.保存设置(玩家设置(部落竞赛任务白名单=list(self.线上旧白名单)))
            白名单 = 任务数据库(路径).获取设置().部落竞赛任务白名单
            self.assertNotIn("拆墙", 白名单)

    def test_墙类文本识别且不误伤其他任务(self):
        for 文本 in (
            "暴力拆墙在多人游戏中摧毁100块城墙",
            "在多人对战中摧毁25块城墙",
            "摧毁墙壁50段",
            "在多人对战中摧毁 30 段墙",
            "推毁25块墙",
            "拆牆50块",
        ):
            self.assertTrue(模块.是墙类任务(文本), 文本)
        self.assertTrue(模块.是墙类任务("", "拆墙"))
        for 文本 in (
            文本_金币, 文本_拆建筑,
            "在多人对战中摧毁3座城墙炮",
            "在1场多人对战中赢得1颗胜利之星，至少需使用城墙破坏者x1",
            "在多人对战中摧毁5座金矿",
        ):
            self.assertFalse(模块.是墙类任务(文本), 文本)

    def test_墙类任务被拒且其他任务不受影响(self):
        # 旧库残留拆墙白名单项也拦得住
        白名单 = self.线上旧白名单 + ["拆墙"]
        候选 = [
            任务候选(0, (0, 0), "拆墙", 1000, 文本="暴力拆墙在多人游戏中摧毁100块城墙"),
            # 被识别成其它类型但文本是墙类，也要拉黑
            任务候选(0, (1, 1), "拆毁建筑", 900, 文本="在多人对战中摧毁25段墙"),
            任务候选(0, (2, 2), "掠夺金币", 300, 文本=文本_金币),
            任务候选(0, (3, 3), "摧毁防御建筑", 300, 文本="在多人对战中摧毁3座城墙炮"),
        ]
        选中 = 选择任务(候选, 白名单, 配置)
        self.assertEqual(选中.类型, "掠夺金币")
        self.assertEqual(选择任务(候选[3:], 白名单, 配置).类型, "摧毁防御建筑")
        self.assertIsNone(选择任务(候选[:2], 白名单, 配置))

    def test_拆墙不触发炸弹人临时配兵且不预检炸弹人(self):
        任务, 上下文, 日志, _, _ = 构造任务(模拟游戏())
        self.assertFalse(任务._同步竞赛配兵("拆墙", "暴力拆墙在多人游戏中摧毁25块城墙"))
        self.assertIsNone(getattr(上下文, "_部落竞赛配兵配置覆盖", None))
        self.assertFalse(getattr(上下文, "_竞赛配兵关键单位", {}))
        self.assertTrue(any("拉黑：墙类任务" in 条 for 条 in 日志), 日志)
        上下文.设置 = SimpleNamespace(部落竞赛任务白名单=["拆墙", "掠夺金币"])
        self.assertFalse(任务._启用了动态任务())

    def test_暴力拆墙卡不接且捐兵夜世界指定兵种仍不接(self):
        白名单 = self.线上旧白名单 + ["拆墙"]
        阵容 = "弓箭手x2+雷龙x11+飞龙+攻城战车+飞龙公爵"
        卡片 = [
            ("暴力拆墙在多人游戏中摧毁100块城墙", 600),
            (文本_捐兵, 900),
            ("接助之手向部落成员增援总计45空间的部。", 900),
            (文本_夜世界, 900),
            ("建莱大师载用摘星逢人在建筑大师门中赢得6利之星。", 900),
            ("亡塞浩劫在场多人避中赢得1颗胜利之星，至少需使用亡xl。", 900),
            ("在1场多人对战中赢得1颗胜利之星，至少需使用攻城车x1", 900),
        ]
        候选 = [
            任务候选(
                0, (序号, 序号),
                识别任务类型(文本, 配置, 阵容, {"炸弹人"}), 积分, 文本=文本,
            )
            for 序号, (文本, 积分) in enumerate(卡片)
        ]
        for 项 in 候选[1:]:
            self.assertIsNone(项.类型, 项.文本)
        self.assertIsNone(选择任务(候选, 白名单, 配置))

    def test_指定兵种迁移只补原本启用多人胜利的旧白名单(self):
        from 数据库.任务数据库 import 任务数据库

        def 迁移后白名单(原白名单):
            with tempfile.TemporaryDirectory() as 目录:
                路径 = os.path.join(目录, "任务系统.db")
                库 = 任务数据库(路径)
                with 库._获取连接() as conn:
                    conn.execute("DELETE FROM 系统配置")
                    conn.commit()
                库.保存设置(玩家设置(部落竞赛任务白名单=list(原白名单)))
                return 任务数据库(路径).获取设置().部落竞赛任务白名单

        self.assertIn("指定兵种", 迁移后白名单(self.线上旧白名单))
        self.assertNotIn("指定兵种", 迁移后白名单(["掠夺黑油"]))


class 指定兵种任务白名单测试(unittest.TestCase):
    def test_只识别已预检解锁的指定兵种和攻城机器(self):
        亡灵 = "在1场多人对战中赢得1颗胜利之星，至少需使用亡灵x1"
        攻城车 = "在1场多人对战中赢得1颗胜利之星，至少需使用攻城车x1"
        未知 = "在1场多人对战中赢得1颗胜利之星，至少需使用神秘兵x1"
        self.assertEqual(识别任务类型(亡灵, 配置, "", {"苍蝇"}), "指定兵种")
        self.assertEqual(识别任务类型(攻城车, 配置, "", {"攻城战车"}), "指定兵种")
        self.assertIsNone(识别任务类型(亡灵, 配置, "", {"气球兵"}))
        self.assertIsNone(识别任务类型(未知, 配置, "", {"神秘兵"}))

    def test_指定兵种只要可靠读到要求尾句即可容忍前半句乱码(self):
        配置 = 加载配置()
        OCR文本 = "攻城载车破脑计计在场多人逝中赢得胜利之星，至少需使用攻城车x1"
        self.assertEqual(识别任务类型(OCR文本, 配置, "", {"攻城战车"}), "指定兵种")
        self.assertEqual(识别任务类型("攻城载车破脑计计，胜利之星至少需使用攻城车x1", 配置, "", {"攻城战车"}), "指定兵种")
        self.assertEqual(识别任务类型("乱码，多人对战至少需使用气球兵x2", 配置, "", {"气球兵"}), "指定兵种")
        self.assertEqual(识别任务类型("乱码，赢得胜利至少需使用亡灵x1", 配置, "", {"苍蝇"}), "指定兵种")
        self.assertIsNone(识别任务类型("摧毁5座防空炮，至少需使用气球兵x2", 配置, "", {"气球兵"}))

    def test_捐兵和夜世界仍被排除且默认加入指定兵种白名单(self):
        白名单 = 玩家设置().部落竞赛任务白名单
        self.assertIn("指定兵种", 白名单)
        self.assertIn("指定兵种", 配置["白名单"])
        self.assertIsNone(识别任务类型(文本_捐兵, 配置, "", {"苍蝇"}))
        self.assertIsNone(识别任务类型(文本_夜世界, 配置, "", {"苍蝇"}))

    def test_动态任务每场进攻后复查以便完成后恢复(self):
        任务, _, _, _, _ = 构造任务(模拟游戏())
        任务._本次进攻前 = False
        for 类型 in ("拆墙", "指定兵种"):
            记录 = {"进攻计数": 7, "当前任务类型": 类型}
            self.assertEqual(任务._计划进攻复查(记录, "已有任务"), 8)



class 入口不存在诊断测试(unittest.TestCase):
    """rc159：底栏没找到活动按钮 → 冷却 20 分钟，日志写模板最佳分数/位置，并存当时画面。"""

    def test_入口不存在冷却20分钟且阈值不变(self):
        self.assertEqual(配置["冷却分钟"]["入口不存在"], 20)
        self.assertEqual(配置["模板"]["活动按钮"]["阈值"], 0.75)
        游戏 = 模拟游戏(有活动按钮=False)
        任务, 上下文, _, _, _ = 构造任务(游戏)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "入口不存在")
        记录 = 上下文.数据库.状态["部落竞赛检查记录"]
        self.assertAlmostEqual(记录["下次检查时间"] - 记录["时间"], 20 * 60, delta=1)

    def test_没找到活动按钮时写最佳分数位置并保存当时画面(self):
        游戏 = 模拟游戏(有活动按钮=False)
        任务, 上下文, 日志, _, _ = 构造任务(游戏)
        帧 = np.full((600, 800, 3), (40, 160, 230), np.uint8)
        任务._截图 = lambda: 帧
        任务._模板最佳 = lambda 图像, 名称, 区域=None: (0.612, (180, 560)) if 名称 == "活动按钮" else None
        self.assertTrue(任务.执行())
        self.assertEqual(任务.结果, "入口不存在")
        self.assertEqual(游戏.点击记录, [])
        诊断 = [行 for 行 in 日志 if "活动按钮模板最佳分数" in 行]
        self.assertEqual(len(诊断), 1, 日志)
        self.assertIn("0.612", 诊断[0])
        self.assertIn("(180, 560)", 诊断[0])
        self.assertIn("阈值0.75", 诊断[0])
        截图 = list(Path(上下文.待命现场目录).glob("clan_entry_*活动按钮未找到.png"))
        self.assertEqual(len(截图), 1)
        self.assertRegex(截图[0].name, r"clan_entry_\d{8}_\d{6}_")

    def test_真实模板匹配最佳分数低于阈值时仍不点(self):
        游戏 = 模拟游戏()
        任务, _, _, _, _ = 构造任务(游戏)
        图 = np.zeros((600, 800, 3), np.uint8)
        最佳 = 部落竞赛任务._模板最佳(任务, 图, "活动按钮")
        if 最佳 is not None:
            self.assertLess(最佳[0], 0.75)
        self.assertIsNone(部落竞赛任务._匹配模板(任务, 图, "活动按钮"))


class 简体竞赛面板识别测试(unittest.TestCase):
    """rc167 实机复验：简体客户端竞赛面板标题应被稳定识别，且不误判非竞赛界面。"""

    @staticmethod
    def _读取素材(文件名: str):
        import cv2

        路径 = Path(__file__).resolve().parent / "fixtures" / 文件名
        assert 路径.is_file(), f"缺少测试素材：{路径}"
        图像 = cv2.imdecode(np.fromfile(str(路径), dtype=np.uint8), cv2.IMREAD_COLOR)
        assert 图像 is not None, f"无法解码素材：{路径}"
        if 图像.shape[:2] != (600, 800):
            图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
        return 图像

    def _构造真实识别任务(self, 帧, ocr回调=None):
        游戏 = 模拟游戏()
        任务, 上下文, _, _, _ = 构造任务(游戏)
        del 任务._匹配模板  # 使用真实 OpenCV 模板匹配
        任务._截图 = lambda: 帧
        if ocr回调 is not None:
            任务._OCR = ocr回调
        return 任务

    def test_简体实机竞赛面板帧识别成功且阈值不变(self):
        self.assertEqual(配置["模板"]["面板标题"]["阈值"], 0.8)
        self.assertIn("部落竞赛/面板标题_简体.png", 配置["模板"]["面板标题"]["路径"])

        帧 = self._读取素材("clan_games_panel_sc.png")
        调用记录 = []

        def 模拟标题与内容OCR(_图像, 区域=None):
            调用记录.append(区域)
            if 区域 is not None:
                return [文字项("部落竞赛", (102, 34, 206, 86))]
            return [
                文字项("部落竞赛", (102, 34, 206, 86)),
                文字项("7600/10000", (112, 531, 210, 553)),
            ]

        任务 = self._构造真实识别任务(帧, 模拟标题与内容OCR)
        self.assertIsNotNone(任务._匹配模板(帧, "面板标题"))
        self.assertIsNotNone(任务._匹配模板(帧, "关闭按钮"))
        面板 = 任务._识别竞赛面板()
        self.assertIsNotNone(面板, "简体竞赛面板实机帧应当识别成功")
        self.assertEqual(len(调用记录), 2)
        self.assertIsNotNone(调用记录[0])
        self.assertIsNone(调用记录[1])

    def test_面板标题模板未命中时关闭X加标题区域OCR并列确认(self):
        帧 = self._读取素材("clan_games_panel_sc.png")
        任务 = self._构造真实识别任务(
            帧,
            lambda _图, 区域=None: [文字项("部落竞赛", (102, 34, 206, 86))],
        )
        原匹配 = 任务._匹配模板
        任务._匹配模板 = lambda 图, 名称, 区域=None: None if 名称 == "面板标题" else 原匹配(图, 名称, 区域)
        面板 = 任务._识别竞赛面板()
        self.assertIsNotNone(面板, "关闭按钮模板 + 标题区域 OCR 精确命中应并列确认")

    def test_非竞赛实机帧与伪造其他活动面板均不会误判通过(self):
        for 文件名 in (
            "coc_home_18_647_5.png",
            "coc_idle_disconnect_18_647_5.png",
            "coc_army_config_live_ui.png",
            "wall_selected_panel.png",
        ):
            with self.subTest(素材=文件名):
                帧 = self._读取素材(文件名)
                ocr_mock = Mock(return_value=[文字项("部落竞赛", (102, 34, 206, 86))])
                任务 = self._构造真实识别任务(帧, ocr_mock)
                self.assertIsNone(任务._识别竞赛面板())
                ocr_mock.assert_not_called()

        # 其他带相同红 X 关闭按钮的弹窗，只要标题区不是“部落竞赛/部落競賽”，绝不误判
        竞赛帧 = self._读取素材("clan_games_panel_sc.png")
        其他活动任务 = self._构造真实识别任务(
            竞赛帧,
            lambda _图, 区域=None: [文字项("每日特惠", (102, 34, 206, 86))],
        )
        self.assertIsNone(其他活动任务._识别竞赛面板())

    def test_活动列表场景部落竞赛落在y75到120或含活动标题绝不误认竞赛面板(self):
        竞赛帧 = self._读取素材("clan_games_panel_sc.png")
        列表顶y = 配置["活动列表"]["列表ROI"][1]
        self.assertEqual(列表顶y, 75)

        # 反例 1：活动列表中“部落竞赛”行落进重叠区 y=75..120（中心 y=97 >= 75），
        # 即使关闭红 X 命中且标题模板未命中，OCR 兜底也绝不能放行。
        def 模拟活动列表重叠行(_图, 区域=None):
            return [文字项("部落竞赛", (150, 82, 236, 112))]

        任务重叠 = self._构造真实识别任务(竞赛帧, 模拟活动列表重叠行)
        原匹配 = 任务重叠._匹配模板
        任务重叠._匹配模板 = (
            lambda 图, 名称, 区域=None: None if 名称 == "面板标题" else 原匹配(图, 名称, 区域)
        )
        self.assertIsNone(
            任务重叠._识别竞赛面板(),
            "活动列表 ROI 重叠区（中心 y >= 75）里的“部落竞赛”行不得被兜底放行",
        )

        # 反例 2：画面顶部出现活动列表标题“活动”或繁体“活動”，即便“部落竞赛”在 y<75 也一律拒绝
        for 活动标题 in ("活动", "活動"):
            with self.subTest(活动列表标题=活动标题, 模式="OCR兜底"):
                def 模拟活动列表带顶标(_图, 区域=None, 顶标=活动标题):
                    if 区域 == 配置["活动列表"]["标题ROI"] or 区域 == (300, 25, 500, 65):
                        return [文字项(顶标, (370, 32, 430, 58))]
                    if 区域 == 配置["面板"]["标题ROI"]:
                        return [文字项("部落竞赛", (102, 34, 206, 86))]
                    return [
                        文字项(顶标, (370, 32, 430, 58)),
                        文字项("部落竞赛", (102, 34, 206, 86)),
                    ]

                任务带顶标 = self._构造真实识别任务(竞赛帧, 模拟活动列表带顶标)
                原匹配2 = 任务带顶标._匹配模板
                任务带顶标._匹配模板 = (
                    lambda 图, 名称, 区域=None: None if 名称 == "面板标题" else 原匹配2(图, 名称, 区域)
                )
                self.assertIsNone(
                    任务带顶标._识别竞赛面板(),
                    f"顶部出现活动列表标题“{活动标题}”时不得误认成竞赛面板",
                )

            with self.subTest(活动列表标题=活动标题, 模式="整帧复核"):
                def 模拟活动列表全帧含顶标(_图, 区域=None, 顶标=活动标题):
                    if 区域 == 配置["面板"]["标题ROI"]:
                        return [文字项("部落竞赛", (102, 34, 206, 86))]
                    return [
                        文字项(顶标, (370, 32, 430, 58)),
                        文字项("部落竞赛", (102, 34, 206, 86)),
                    ]

                任务全帧 = self._构造真实识别任务(竞赛帧, 模拟活动列表全帧含顶标)
                self.assertIsNone(
                    任务全帧._识别竞赛面板(),
                    f"整帧顶部存在活动列表标题“{活动标题}”时一律拒绝放行",
                )

        # 正例：真实繁体竞赛面板标题（中心 y=60 < 75，无活动列表标题）仍稳定通过
        任务繁体 = self._构造真实识别任务(
            竞赛帧,
            lambda _图, 区域=None: (
                [文字项("部落競賽", (102, 34, 206, 86))]
                if 区域 == 配置["面板"]["标题ROI"]
                else (
                    []
                    if 区域 == 配置["活动列表"]["标题ROI"]
                    else [
                        文字项("部落競賽", (102, 34, 206, 86)),
                        文字项("剩餘時間", (350, 32, 450, 58)),
                    ]
                )
            ),
        )
        原匹配3 = 任务繁体._匹配模板
        任务繁体._匹配模板 = (
            lambda 图, 名称, 区域=None: None if 名称 == "面板标题" else 原匹配3(图, 名称, 区域)
        )
        self.assertIsNotNone(任务繁体._识别竞赛面板(), "真实繁体竞赛面板应稳定通过")

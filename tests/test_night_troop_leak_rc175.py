"""rc175 专项回归单测：夜世界漏兵根治（英雄新帧复核、选中弹起兵卡、新帧全兵栏清仓、援军回退）。"""

import pathlib
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from 任务流程.夜世界.夜世界打鱼.下兵 import 下兵


def _构造兵卡图(
    可用兵卡x列表=(),
    *,
    弹起兵卡x列表=(),
    已下场绿血条x列表=(),
    英雄状态: str = "已下场",
):
    """构造 800×600 BGR 图像，精确模拟夜世界兵栏各槽位状态。"""
    img = np.zeros((600, 800, 3), dtype=np.uint8)
    rng = np.random.default_rng(42)

    def _填充纹理(x: int):
        纹理 = rng.integers(0, 255, (45, 34, 3), dtype=np.uint8)
        纹理[:, :, 0] = 200
        纹理[:, :, 2] = 40
        img[505:550, max(0, x - 17):x + 17] = 纹理

    # 英雄槽 x=80
    if 英雄状态 != "阵亡":
        _填充纹理(80)
        if 英雄状态 == "已下场":
            # 已下场存活英雄：绿色血条在 y=474..486
            img[475:485, 62:98] = (40, 210, 60)
        elif 英雄状态 == "未下场_第一场":
            # 未下场（第一场）：顶部紫色标签
            img[499:510, 62:98] = (200, 40, 160)
        elif 英雄状态 == "未下场_第二场":
            # 未下场（第二场）：低位绿色血条 y=495..506
            img[496:505, 62:98] = (40, 210, 60)

    for x in 可用兵卡x列表:
        _填充纹理(x)
        img[499:510, max(0, x - 6):x + 22] = (200, 40, 160)

    for x in 弹起兵卡x列表:
        _填充纹理(x)
        # 选中向上弹起时，紫色头部上移至 y=488..499，y=500..510 为非紫色头像
        img[488:500, max(0, x - 6):x + 22] = (200, 40, 160)
        img[500:510, max(0, x - 6):x + 22] = (30, 120, 200)

    for x in 已下场绿血条x列表:
        _填充纹理(x)
        # 已下场存活兵种：y=498..512 为绿色血条，上方 y=478..495 为紫色技能光
        img[478:495, max(0, x - 6):x + 22] = (200, 40, 160)
        img[498:512, max(0, x - 12):x + 16] = (40, 210, 60)

    return img


def _构造上下文(帧队列, 页面列表=None):
    帧索引 = [0]
    强刷记录 = []

    def 假获取图像(*_a, **kw):
        强刷记录.append(bool(kw.get("强制刷新", False)))
        idx = min(帧索引[0], len(帧队列) - 1)
        帧索引[0] += 1
        return 帧队列[idx]

    页面索引 = [0]
    默认页面 = SimpleNamespace(页面="战斗中", 可信度=0.96, 依据=())

    def 假识别(*_a, **_kw):
        if 页面列表:
            idx = min(页面索引[0], len(页面列表) - 1)
            页面索引[0] += 1
            return 页面列表[idx]
        return 默认页面

    日志 = []
    心跳 = []
    上下文 = SimpleNamespace(
        设置=SimpleNamespace(是否启用高速下兵=True, 下兵间隔毫秒=40),
        停止事件=threading.Event(),
        鼠标=SimpleNamespace(连续点击多点=Mock(return_value=True)),
        点击=Mock(return_value=True),
        识别点击画面=Mock(side_effect=假识别),
        op=SimpleNamespace(获取屏幕图像cv=假获取图像),
        脚本延时=Mock(),
        置脚本状态=lambda 消息, *_a, **_kw: 日志.append(消息),
        保活心跳=lambda 说明, *_a, **_kw: 心跳.append(说明),
        _点击识别截图=None,
        _点击识别截图时间=0.0,
    )
    return 上下文, 日志, 心跳, 强刷记录


class 夜世界漏兵根治测试(unittest.TestCase):
    def test_选中向上弹起的兵卡不误判已用完且已下场绿血条不误判可用(self):
        图像 = _构造兵卡图(
            可用兵卡x列表=[152],
            弹起兵卡x列表=[214],
            已下场绿血条x列表=[278],
        )
        任务 = 下兵.__new__(下兵)
        self.assertTrue(任务._兵卡仍可用(图像, 152))
        self.assertTrue(任务._兵卡仍可用(图像, 214))
        self.assertFalse(任务._兵卡仍可用(图像, 278))
        self.assertEqual(下兵.识别彩色兵卡(图像), [(152, 520), (214, 520)])

    def test_英雄单点落红区后强制新帧复核并换向补下直到确认下场(self):
        # 帧0: 首格批后已空；帧1: 英雄首点后仍未下场；帧2: 英雄换向第1次后确认已下场；帧3: 清仓复核全空
        帧队列 = [
            _构造兵卡图(可用兵卡x列表=[], 英雄状态="未下场_第一场"),
            _构造兵卡图(可用兵卡x列表=[], 英雄状态="未下场_第一场"),
            _构造兵卡图(可用兵卡x列表=[], 英雄状态="已下场"),
            _构造兵卡图(可用兵卡x列表=[], 英雄状态="已下场"),
        ]
        上下文, 日志, 心跳, 强刷记录 = _构造上下文(帧队列)
        任务 = 下兵.__new__(下兵)
        任务.上下文 = 上下文
        任务.第二场 = False
        任务._战斗结算已确认 = False
        任务._英雄已随首槽下场 = False
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520)])

        with patch("任务流程.夜世界.夜世界打鱼.下兵.random.randrange", return_value=0):
            self.assertTrue(任务.执行下兵操作())

        英雄点选 = [c.args[:2] for c in 上下文.点击.call_args_list if c.args[:2] == (80, 520)]
        self.assertEqual(len(英雄点选), 2)
        self.assertTrue(任务._英雄已随首槽下场)
        self.assertTrue(上下文._夜世界本场兵栏["英雄已下场"])
        self.assertTrue(any("夜世界英雄换向补下" in h for h in 心跳))
        self.assertTrue(强刷记录 and all(强刷记录))

    def test_新帧全兵栏清仓复核自动补下残留援军槽与高本末格(self):
        # 首轮只拿到 [(152, 520)]，但新帧清仓复核扫出残留的援军槽 592 与高本第9格 654
        帧队列 = [
            _构造兵卡图(可用兵卡x列表=[592, 654], 英雄状态="已下场"),  # 第1格批后：152已空
            _构造兵卡图(可用兵卡x列表=[592, 654], 英雄状态="已下场"),  # 英雄复核：英雄已下场
            _构造兵卡图(可用兵卡x列表=[592, 654], 英雄状态="已下场"),  # 清仓第1轮：检出 592, 654
            _构造兵卡图(可用兵卡x列表=[654], 英雄状态="已下场"),       # 补下 592 批后：592 已空
            _构造兵卡图(可用兵卡x列表=[], 英雄状态="已下场"),          # 补下 654 批后：全部已空
            _构造兵卡图(可用兵卡x列表=[], 英雄状态="已下场"),          # 清仓第2轮复核：全部清空
        ]
        上下文, 日志, 心跳, 强刷记录 = _构造上下文(帧队列)
        任务 = 下兵.__new__(下兵)
        任务.上下文 = 上下文
        任务.第二场 = True
        任务._战斗结算已确认 = False
        任务._英雄已随首槽下场 = False
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520)])

        with patch("任务流程.夜世界.夜世界打鱼.下兵.random.randrange", return_value=0):
            self.assertTrue(任务.执行下兵操作())

        点击坐标 = [c.args[:2] for c in 上下文.点击.call_args_list]
        self.assertIn((592, 520), 点击坐标)
        self.assertIn((654, 520), 点击坐标)
        self.assertEqual(上下文.鼠标.连续点击多点.call_count, 3)
        self.assertTrue(any("收尾清仓新帧复核通过" in x for x in 日志))
        self.assertTrue(any("夜世界清仓补下兵卡(592,520)" in h for h in 心跳))
        self.assertTrue(强刷记录 and all(强刷记录))

    def test_清仓复核发现战斗结算立即退出不触碰结算页(self):
        帧队列 = [
            _构造兵卡图(可用兵卡x列表=[], 英雄状态="已下场"),
            _构造兵卡图(可用兵卡x列表=[], 英雄状态="已下场"),
            _构造兵卡图(可用兵卡x列表=[531], 英雄状态="已下场"),
        ]
        页面序列 = [
            SimpleNamespace(页面="战斗中", 可信度=0.96, 依据=()),
            SimpleNamespace(页面="战斗中", 可信度=0.96, 依据=()),
            SimpleNamespace(页面="战斗结算", 可信度=0.94, 依据=()),
        ]
        上下文, 日志, _心跳, _强刷 = _构造上下文(帧队列, 页面列表=页面序列)
        任务 = 下兵.__new__(下兵)
        任务.上下文 = 上下文
        任务.第二场 = False
        任务._战斗结算已确认 = False
        任务._英雄已随首槽下场 = False
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520)])

        with patch("任务流程.夜世界.夜世界打鱼.下兵.random.randrange", return_value=0):
            self.assertFalse(任务.执行下兵操作())

        self.assertTrue(任务._战斗结算已确认)
        self.assertEqual(上下文.鼠标.连续点击多点.call_count, 1)
        self.assertTrue(any("收尾清仓复核时已确认战斗结束" in x for x in 日志))

    def test_第二场首次强刷未见兵卡时短暂重试并能识别援军槽(self):
        帧队列 = [
            _构造兵卡图(可用兵卡x列表=[], 英雄状态="已下场"),
            _构造兵卡图(可用兵卡x列表=[531, 592], 英雄状态="未下场_第二场"),
        ]
        上下文, _日志, _心跳, 强刷记录 = _构造上下文(帧队列)
        任务 = 下兵.__new__(下兵)
        任务.上下文 = 上下文
        任务.第二场 = True

        兵卡 = 任务._第二场可用兵卡()
        self.assertEqual(兵卡, [(531, 520), (592, 520)])
        self.assertEqual(强刷记录, [True, True])
        上下文.脚本延时.assert_called_once_with(200)

    def test_实机样本英雄状态与第二场选中弹起兵卡判定(self):
        根 = pathlib.Path(__file__).resolve().parent
        图_已下场 = cv2.imread(str(根 / "fixtures" / "night_deploy_hp_bar_rc170.png"))
        图_第二场 = cv2.imread(str(根 / "回放样本" / "16比9" / "night_battle2_start_20261126_165249.jpg"))
        图_弹起 = cv2.imread(str(根 / "回放样本" / "night_stage2_swap_popup_20261127_152029.png"))

        self.assertFalse(下兵._英雄仍未下场(图_已下场))
        self.assertTrue(下兵._英雄仍未下场(图_第二场))
        self.assertEqual(下兵.识别彩色兵卡(图_弹起), [(531, 520), (592, 520)])


if __name__ == "__main__":
    unittest.main()

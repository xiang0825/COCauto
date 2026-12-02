"""rc174 专项回归单测：主世界与夜世界漏兵修复。"""

import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.夜世界.夜世界打鱼.下兵 import 下兵 as 夜世界下兵
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标


def _彩色图(h=40, w=40):
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:, :, 2] = 220
    img[:, :, 0] = 40
    return img


class 主世界漏兵修复测试(unittest.TestCase):
    def test_漏兵补下不再因未定义法术模板抛NameError并能清仓普通兵(self):
        任务 = 进攻任务.__new__(进攻任务)
        任务.可见兵栏格子 = [("第1格", (50, 500, 100, 580))]
        心跳记录 = []
        日志 = []
        剩余序列 = [1, 1, 0]

        上下文 = SimpleNamespace(
            机器人标志="测试",
            数据库=SimpleNamespace(获取机器人设置=lambda _标志: SimpleNamespace(漏下兵种检测格数=3)),
            当前兵栏清单=[
                {"槽位": 1, "类别": "兵种", "数量": 2, "区域": (50, 500, 100, 580), "名称": "兵种_弓箭手"},
            ],
            op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_kw: _彩色图(88, 764)),
            点击=lambda *_a, **_kw: True,
            置脚本状态=lambda 消息, *_a, **_kw: 日志.append(消息),
            保活心跳=lambda 说明, *_a, **_kw: 心跳记录.append(说明),
            停止事件=threading.Event(),
            _本场已部署槽位={1},
        )
        任务.准备可下兵区域 = lambda *_a, **_kw: None
        任务.刷新选中兵种后的下兵边界 = lambda *_a, **_kw: None
        任务.战斗是否仍在进行 = lambda _ctx: True
        任务.是否为灰色图片 = lambda _img: False
        任务.检测白色矩形框 = lambda _img: (False, [], _img)
        任务.读取槽位显示兵量 = lambda _ctx, _区域: 剩余序列.pop(0) if 剩余序列 else 0
        任务.生成可下兵候选点 = lambda _ctx, _目标: [(100, 120)]
        任务.生成外扩下兵候选点 = lambda _ctx, _目标: []
        任务.尝试下兵至可用位置 = Mock(return_value=(True, (100, 120)))

        任务.执行漏下兵种下兵流程(上下文, [{"中心坐标": 坐标(200, 200)}])

        任务.尝试下兵至可用位置.assert_called_once()
        self.assertTrue(any("主世界漏兵补下：第1格" in x for x in 心跳记录))
        self.assertTrue(any("兵种数量已归零" in x for x in 日志))

    def test_漏兵补下会恢复未部署的英雄与攻城且不触碰已部署英雄(self):
        任务 = 进攻任务.__new__(进攻任务)
        区域 = {
            1: (50, 500, 100, 580),
            4: (230, 500, 280, 580),
            5: (290, 500, 340, 580),
            6: (350, 500, 400, 580),
        }
        任务.可见兵栏格子 = [(f"第{k}格", v) for k, v in 区域.items()]
        补下槽位 = []
        技能释放 = []

        上下文 = SimpleNamespace(
            机器人标志="测试",
            数据库=SimpleNamespace(获取机器人设置=lambda _标志: SimpleNamespace(漏下兵种检测格数=3)),
            当前兵栏清单=[
                {"槽位": 1, "类别": "兵种", "数量": 11, "区域": 区域[1], "名称": "兵种_雷龙"},
                {"槽位": 4, "类别": "攻城器械", "数量": 1, "区域": 区域[4], "名称": "兵种_攻城战车"},
                {"槽位": 5, "类别": "英雄", "数量": 1, "区域": 区域[5], "名称": "英雄_亡灵王子"},
                {"槽位": 6, "类别": "英雄", "数量": 1, "区域": 区域[6], "名称": "英雄_飞龙公爵"},
            ],
            _本场已部署槽位={1, 6},
            英雄技能状态={
                "第5格/英雄_亡灵王子": "未部署",
                "第6格/英雄_飞龙公爵": "已使用/不可用",
            },
            op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_kw: _彩色图(88, 764)),
            点击=lambda *_a, **_kw: True,
            置脚本状态=lambda *_a, **_kw: None,
            停止事件=threading.Event(),
        )
        任务.准备可下兵区域 = lambda *_a, **_kw: None
        任务.刷新选中兵种后的下兵边界 = lambda *_a, **_kw: None
        任务.战斗是否仍在进行 = lambda _ctx: True
        任务.是否为灰色图片 = lambda _img: False
        任务.检测白色矩形框 = lambda _img: (False, [], _img)
        任务.读取槽位显示兵量 = lambda _ctx, _区域: 0
        任务.生成可下兵候选点 = lambda _ctx, _目标: [(100, 120)]
        任务.生成外扩下兵候选点 = lambda _ctx, _目标: []

        def 模拟下兵(_ctx, 兵栏项, *_a, **_kw):
            补下槽位.append(兵栏项["槽位"])
            return True, (100, 120)

        任务.尝试下兵至可用位置 = 模拟下兵
        任务.尝试释放英雄技能 = lambda _ctx, 兵栏项: 技能释放.append(兵栏项["槽位"])

        任务.执行漏下兵种下兵流程(上下文, [{"中心坐标": 坐标(200, 200)}])

        # 第1格已归零不补；第6格已部署不碰；第4格攻城战车与第5格亡灵王子均恢复且只下1次
        self.assertEqual(补下槽位, [4, 5])
        self.assertEqual(技能释放, [5])

    def test_闪电法术循环持续保活心跳并响应停止事件(self):
        任务 = 进攻任务.__new__(进攻任务)
        心跳记录 = []
        剩余值 = [3, 2, 1, 0]

        上下文 = SimpleNamespace(
            当前兵栏清单=[
                {
                    "槽位": 7,
                    "类别": "药水",
                    "名称": "法术_闪电法术",
                    "数量": 3,
                    "数量已确认": True,
                    "区域": (410, 500, 460, 580),
                }
            ],
            本场进攻方向=["右上"],
            点击=lambda *_a, **_kw: True,
            置脚本状态=lambda *_a, **_kw: None,
            保活心跳=lambda 说明, *_a, **_kw: 心跳记录.append(说明),
            脚本延时=lambda _ms: None,
            停止事件=threading.Event(),
        )
        任务.战斗是否仍在进行 = lambda _ctx: True
        任务.读取槽位显示兵量 = lambda _ctx, _区域, 最大数量=None: 剩余值.pop(0) if 剩余值 else 0
        任务.读取兵栏槽位图像 = lambda _ctx, _项: _彩色图(40, 40)

        self.assertTrue(任务.执行已识别闪电法术(上下文))
        self.assertEqual(len(心跳记录), 3)
        self.assertTrue(all("主世界闪电法术" in x for x in 心跳记录))

    def test_边界刷新与槽位读数强制绕过截图缓存(self):
        任务 = 进攻任务.__new__(进攻任务)
        调用记录 = []

        def 假截图(左, 上, 右, 下, *, 强制刷新=False):
            调用记录.append((左, 上, 右, 下, 强制刷新))
            return _彩色图(600, 800)

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=假截图),
            置脚本状态=lambda *_a, **_kw: None,
        )
        任务.准备可下兵区域 = lambda _ctx, _img, 强制刷新=False: {"ok": True}
        任务._识别槽位文本 = lambda _img: "x5|10"

        任务.刷新选中兵种后的下兵边界(上下文)
        任务.读取兵栏槽位图像(上下文, {"区域": (50, 500, 100, 580)})
        数量 = 任务.读取槽位显示兵量(上下文, (50, 500, 100, 580))

        self.assertEqual(数量, 5)
        self.assertEqual(len(调用记录), 3)
        self.assertTrue(all(条目[4] is True for 条目 in 调用记录))


class 夜世界漏兵收尾补下测试(unittest.TestCase):
    def test_首槽达批次上限但后续槽验证出有效方向后自动收尾补下清仓(self):
        日志 = []
        上下文 = SimpleNamespace(
            设置=SimpleNamespace(是否启用高速下兵=True, 下兵间隔毫秒=40),
            停止事件=threading.Event(),
            鼠标=SimpleNamespace(连续点击多点=Mock(return_value=True)),
            点击=Mock(return_value=True),
            识别点击画面=Mock(return_value=SimpleNamespace(页面="战斗中")),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))),
            脚本延时=lambda _ms: None,
            置脚本状态=lambda 消息, *_a, **_kw: 日志.append(消息),
            保活心跳=lambda *_a, **_kw: None,
        )
        任务 = 夜世界下兵.__new__(夜世界下兵)
        任务.上下文 = 上下文
        任务.第二场 = False
        任务._战斗结算已确认 = False
        任务._英雄已随首槽下场 = False
        任务._第二场可用兵卡 = Mock(return_value=[(152, 520), (214, 520)])

        # 第1槽前4批都未变灰（模拟红区受阻），第2槽第1批就变灰，
        # 随后收尾补下第1槽时在第1次补下即变灰清仓。
        第1槽调用 = [0]

        def 假仍可用(_帧, 槽位x):
            if 槽位x == 152:
                第1槽调用[0] += 1
                return 第1槽调用[0] <= 任务.批量下兵每槽最多批次
            return False

        任务._兵卡仍可用 = 假仍可用

        with patch("任务流程.夜世界.夜世界打鱼.下兵.random.randrange", return_value=0):
            self.assertTrue(任务.执行下兵操作())

        self.assertEqual(第1槽调用[0], 任务.批量下兵每槽最多批次 + 1)
        self.assertEqual(上下文._夜世界本场兵栏["已用完兵卡数"], 2)
        self.assertTrue(any("收尾补下" in x and "兵卡已用完" in x for x in 日志))


if __name__ == "__main__":
    unittest.main()

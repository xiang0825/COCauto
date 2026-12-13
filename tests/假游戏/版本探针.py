"""在独立进程用指定的源码快照回放两个已知停机场景。"""
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

主目录 = Path(__file__).resolve().parents[2]
版本 = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(版本))
sys.path.insert(1, str(主目录 / 'tests'))
from 假游戏.设备 import 假设备, 虚拟时钟
from 假游戏.场景 import 标准场景
from 核心.ADB屏幕 import ADB屏幕
from 模块.检测.页面识别器 import 页面识别器
from 模块.检测.模板匹配器 import 模板匹配引擎
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 任务流程.基础任务框架 import 任务上下文

场景 = 标准场景()

钟 = 虚拟时钟(10)
设备 = 假设备(场景,'战中奖励',时钟=钟)
设备.定时切换(13.4, '奖励')
屏幕 = ADB屏幕(设备)
识别 = 页面识别器(模板匹配引擎())
上下文 = 任务上下文.__new__(任务上下文)
上下文._战斗中 = True
上下文.停止事件 = threading.Event()
上下文.页面恢复失败 = False
上下文.置脚本状态 = Mock()
with patch('模块.检测.页面识别器._奖励候选单调时间', side_effect=钟.现在), patch('任务流程.基础任务框架.time.monotonic', side_effect=钟.现在):
    第一 = 识别.识别(屏幕.获取屏幕图像cv(强制刷新=True),战斗中=True)
    上下文._奖励候选挂起护栏(第一)
    钟.前进(3.4)
    第二 = 识别.识别(屏幕.获取屏幕图像cv(强制刷新=True),战斗中=True)
    上下文._奖励候选挂起护栏(第二)
奖励结果 = {'分数': 识别._奖励选择横幅分数(屏幕.获取屏幕图像cv(强制刷新=True)),
        '第一页': 第一.页面, '第二页': 第二.页面, '停止': 上下文.停止事件.is_set()}

钟 = 虚拟时钟(100)
设备 = 假设备(场景,'主页',时钟=钟)
设备.定时切换(110, '登录领奖')
屏幕 = ADB屏幕(设备)
上下文 = SimpleNamespace(op=屏幕, 设置=SimpleNamespace(部落冲突包名=设备.包名),
                   停止事件=threading.Event(), 页面恢复失败=False, 置脚本状态=Mock(),
                   脚本延时=lambda 毫秒: 钟.前进(毫秒/1000))
任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
任务.上下文 = 上下文
with patch('任务流程.检测游戏登录状态.time.monotonic', side_effect=钟.现在):
    完成 = 任务._确认首次启动稳定(页面识别器(模板匹配引擎()))
登录结果 = {'通过': 完成, '停止': 上下文.停止事件.is_set(), '回到登录检查': getattr(任务,'_稳定检查重来',False)}
print(json.dumps({'奖励':奖励结果, '登录':登录结果},ensure_ascii=False))

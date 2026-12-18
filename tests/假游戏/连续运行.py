"""用真实任务、点击护栏、OCR 和 YOLO 驱动可重复的合成战场。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from collections import deque
from contextlib import ExitStack
import queue
import random
import threading
import time
from unittest.mock import patch

from .战场 import 动态战场
from .设备 import 虚拟时钟
from .识别缓存 import 缓存单帧识别, 缓存目标检测, 缓存基地识别
from 核心.ADB屏幕 import ADB屏幕
from 核心.鼠标操作 import 鼠标控制器
from 核心.键盘操作 import 键盘控制器
from 数据库.任务数据库 import 任务数据库
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务


_截图扰动 = (
    {"名称": "无", "参数": {}},
    {"名称": "失败1次", "参数": {"失败次数": 1}},
    {"名称": "失败2次", "参数": {"失败次数": 2}},
    {"名称": "失败3次", "参数": {"失败次数": 3}},
    {"名称": "黑屏1帧", "参数": {"黑屏次数": 1}},
    {"名称": "延迟2秒", "参数": {"延迟秒": 2, "延迟帧数": 1}},
)
_弹窗扰动 = (
    {"名称": "断线", "参数": {}, "弹窗": "断线"},
    {"名称": "登录领奖", "参数": {}, "弹窗": "登录领奖"},
    {"名称": "欢迎回来", "参数": {}, "弹窗": "欢迎回来"},
)


def _分段选择(rng, 选项, 场数, 起始场次):
    if int(起始场次) < 1 or int(场数) < 0:
        raise ValueError("起始场次或场数无效")
    for _ in range(int(起始场次) - 1):
        rng.choice(选项)
    return [rng.choice(选项) for _ in range(int(场数))]


def 生成截图扰动(种子, 场数, *, 起始场次=1):
    return _分段选择(random.Random(种子), _截图扰动, 场数, 起始场次)


def 生成混合扰动(种子, 场数, *, 起始场次=1):
    return _分段选择(random.Random(种子), _截图扰动 + _弹窗扰动, 场数, 起始场次)


def 生成结算计划(种子, 场数, *, 起始场次=1):
    return _分段选择(random.Random(int(种子) ^ 0x20261213), tuple(动态战场.结算样本), 场数, 起始场次)


def 连续回放(目录, 场数, 种子, *, 进度=None, 截图扰动=False, 混合扰动=False, 多种战果=False,
         起始场次=1, 缓存相同画面=False):
    """数据库与档案写入调用者给的临时目录；失败即抛错并保留记录。"""
    目录 = Path(目录)
    目录.mkdir(parents=True, exist_ok=True)
    随机数 = random.getstate()
    random.seed(种子)
    钟 = 虚拟时钟(1000)
    设备 = 动态战场(时钟=钟, 起点="主页")
    屏幕 = ADB屏幕(设备)
    数据库 = 任务数据库(str(目录 / "任务.db"))
    继续, 停止 = threading.Event(), threading.Event()
    继续.set()
    鼠标 = 鼠标控制器(设备)
    鼠标._停止事件 = 停止
    状态 = deque(maxlen=200)
    通知 = []
    上下文 = 任务上下文(数据库, queue.Queue(), 继续, 停止, 屏幕, 设备,
                    键盘控制器(设备), 鼠标, lambda 文, *_a, **_k: 状态.append(str(文)))
    上下文.脚本延时 = lambda 毫秒: 钟.前进(max(0, 毫秒) / 1000)
    上下文.发送死亡通知 = lambda 原因: 通知.append(str(原因))
    # 排位读取属于独立任务，与这组普通对战测试无关。
    上下文._排位下次读取 = float("inf")
    结果 = []
    计时起点 = time.perf_counter()
    档案 = 目录 / "战斗档案" / "战斗档案.jsonl"
    偏移 = 0
    扰动计划 = (生成混合扰动(种子, 场数, 起始场次=起始场次) if 混合扰动 else
            生成截图扰动(种子, 场数, 起始场次=起始场次) if 截图扰动 else None)
    结算计划 = (生成结算计划(种子, 场数, 起始场次=起始场次)
            if 多种战果 else ["三星100"] * int(场数))
    环境 = {"COCAUTO_YOLO_EP": "cpu", "COC_BATTLE_ARCHIVE_DIR": str(档案.parent)}
    缓存统计 = {}
    try:
        with patch.dict(os.environ, 环境), patch("time.monotonic", new=钟.现在), \
                patch("模块.检测.页面识别器._奖励候选单调时间", new=钟.现在), \
                patch("time.time", new=lambda: 1700000000 + 钟.现在()), ExitStack() as 栈:
            if 缓存相同画面:
                缓存统计["页面"] = 栈.enter_context(缓存单帧识别())
                缓存统计["基地"] = 栈.enter_context(缓存基地识别())
                缓存统计["目标"] = 栈.enter_context(缓存目标检测(上下文.获取YOLO检测器()))
                OCR = 上下文.获取OCR引擎()
                原容量 = OCR._ROI缓存上限
                OCR._ROI缓存上限 = 256
                栈.callback(setattr, OCR, "_ROI缓存上限", 原容量)
            登录 = 检测游戏登录状态任务(上下文)
            if not 登录._确认首次启动稳定(上下文._获取点击页面识别器()):
                raise RuntimeError("启动稳定性检查失败")
            for 序号 in range(int(场数)):
                场 = int(起始场次) + 序号
                random.seed(f"{种子}:{场}")
                开始 = time.perf_counter()
                设备.操作记录.clear()
                触发前 = len(设备.故障触发记录)
                扰动 = 扰动计划[序号] if 扰动计划 is not None else {"名称": "无", "参数": {}}
                预期星数, 预期摧毁率 = 设备.设定结算样本(结算计划[序号])
                if 扰动.get("弹窗"):
                    设备.插入主页弹窗(扰动["弹窗"])
                    钟.前进(0.6)
                    重连 = 检测游戏登录状态任务(上下文)
                    if not 重连.执行(首次登录=False, 仅恢复连接=True) or 设备.当前画面 != "主页":
                        raise RuntimeError(f"第 {场} 场未能恢复{扰动['名称']}")
                if 扰动["参数"]:
                    设备.安排截图故障("模式", 正常帧数=1, **扰动["参数"])
                入口 = 打开进攻页面任务(上下文)
                if not 入口.执行() or 设备.当前画面 != "搜索":
                    raise RuntimeError(f"第 {场} 场进攻入口未到搜敌页")
                if 扰动["参数"] and len(设备.故障触发记录) != 触发前 + 1:
                    raise RuntimeError(f"第 {场} 场计划的截图扰动未触发")
                攻击 = 进攻任务(上下文)
                if not 攻击.执行():
                    raise RuntimeError(f"第 {场} 场下兵流程失败")
                下兵 = 设备.已部署
                if 下兵 <= 0:
                    raise RuntimeError(f"第 {场} 场没有任何已接受的部署")
                钟.前进(设备.战斗时长秒)
                回营 = 等待战斗结束并回营任务(上下文)
                if not 回营.执行() or 设备.当前画面 != "主页":
                    raise RuntimeError(f"第 {场} 场未能回营")
                if 停止.is_set() or 上下文.页面恢复失败 or 通知:
                    raise RuntimeError(f"第 {场} 场触发停止或恢复失败")
                禁止 = [项 for 项 in 设备.操作记录 if 项["动作"] in {"拒绝触控", "按键"}]
                if 禁止:
                    raise RuntimeError(f"第 {场} 场出现未声明输入：{禁止[0]}")
                with 档案.open(encoding="utf-8") as 文件:
                    文件.seek(偏移)
                    新行 = 文件.readlines()
                    偏移 = 文件.tell()
                if len(新行) != 1:
                    raise RuntimeError(f"第 {场} 场新增 {len(新行)} 条档案")
                记录 = json.loads(新行[0])
                if (记录.get("星数"), 记录.get("摧毁率")) != (预期星数, 预期摧毁率):
                    raise RuntimeError(f"第 {场} 场与标注结算画面不符")
                项 = {"场次": 场, "扰动": 扰动["名称"], "部署": 下兵, "操作": len(设备.操作记录),
                     "秒": round(time.perf_counter() - 开始, 2), "星数": 预期星数, "摧毁率": 预期摧毁率}
                结果.append(项)
                if 进度 is not None:
                    进度(项)
    finally:
        random.setstate(随机数)
    return {"种子": 种子, "起始场次": 起始场次, "截图扰动": 截图扰动, "混合扰动": 混合扰动,
            "多种战果": 多种战果, "识别缓存": 缓存统计,
            "场数": len(结果),
            "真实秒": round(time.perf_counter() - 计时起点, 2),
            "虚拟秒": round(钟.现在() - 1000, 2), "每场": 结果}

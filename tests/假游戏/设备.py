"""虚拟时间与白名单状态机；没有任何 ADB 或真实设备调用。"""
from __future__ import annotations

from dataclasses import dataclass
import heapq
from pathlib import Path

import cv2
import numpy as np

from 模块.ADB设备操作类 import ADB错误


class 假游戏卡住(RuntimeError):
    pass


class 虚拟时钟:
    def __init__(self, 起点=0.0):
        self._现在 = float(起点)

    def 现在(self):
        return self._现在

    def 前进(self, 秒):
        if 秒 < 0:
            raise ValueError("虚拟时间不能倒退")
        self._现在 += float(秒)


@dataclass(frozen=True)
class 按钮:
    名称: str
    区域: tuple[int, int, int, int]
    下一页: str


@dataclass(frozen=True)
class 画面:
    素材: Path
    按钮们: tuple[按钮, ...]


class 假设备:
    参考宽度, 参考高度 = 800, 600
    包名 = "com.supercell.clashofclans"

    def __init__(self, 场景, 起点, *, 时钟=None, 最大停滞秒=180):
        self.场景 = dict(场景)
        if 起点 not in self.场景:
            raise ValueError("起始画面不在清单中")
        for 页, 内容 in self.场景.items():
            for 项 in 内容.按钮们:
                x1, y1, x2, y2 = 项.区域
                if not (0 <= x1 < x2 <= 800 and 0 <= y1 < y2 <= 600):
                    raise ValueError(f"{页}的按钮区域越界")
                if 项.下一页 not in self.场景:
                    raise ValueError(f"{页}的目标画面不存在")
        self.时钟 = 时钟 or 虚拟时钟()
        self.当前画面 = 起点
        self.画面开始时间 = self.时钟.现在()
        self.最大停滞秒 = float(最大停滞秒)
        self.操作记录 = []
        self.截图次数 = 0
        self._画面缓存 = {}
        self._定时事件 = []
        self._事件序号 = 0
        self._失败次数 = 0
        self._黑屏次数 = 0
        self._截图延迟 = 0.0
        self._延迟剩余次数 = None
        self._故障计划 = None
        self.故障触发记录 = []
        self.插屏记录 = []

    def 定时切换(self, 时刻, 页):
        if 页 not in self.场景 or 时刻 < self.时钟.现在():
            raise ValueError("计划画面不存在或计划时间已过去")
        self._事件序号 += 1
        heapq.heappush(self._定时事件, (float(时刻), self._事件序号, 页))

    def 插入主页弹窗(self, 页):
        if self.当前画面 != "主页" or 页 not in {"断线", "登录领奖", "欢迎回来"} or 页 not in self.场景:
            raise ValueError("只能在主页插入已有恢复路径的弹窗")
        self.插屏记录.append({"页": 页, "时刻": self.时钟.现在()})
        self._切换(页)

    def 注入截图故障(self, *, 失败次数=0, 黑屏次数=0, 延迟秒=0, 延迟帧数=None):
        if min(失败次数, 黑屏次数, 延迟秒) < 0 or (延迟帧数 is not None and 延迟帧数 < 0):
            raise ValueError("故障参数不能为负数")
        self._失败次数 = int(失败次数)
        self._黑屏次数 = int(黑屏次数)
        self._截图延迟 = float(延迟秒)
        self._延迟剩余次数 = None if 延迟帧数 is None else int(延迟帧数)

    def 安排截图故障(self, 页, *, 正常帧数=0, **故障):
        if 页 not in self.场景 or 正常帧数 < 0:
            raise ValueError("故障目标页面不存在或正常帧数非法")
        self._故障计划 = {"页": 页, "正常帧数": int(正常帧数), "故障": dict(故障)}

    def _切换(self, 页, 时刻=None):
        if 页 != self.当前画面:
            self.当前画面 = 页
            self.画面开始时间 = self.时钟.现在() if 时刻 is None else 时刻

    def _处理时间(self):
        while self._定时事件 and self._定时事件[0][0] <= self.时钟.现在():
            时刻, _, 页 = heapq.heappop(self._定时事件)
            self._切换(页, 时刻)
        if self.时钟.现在() - self.画面开始时间 > self.最大停滞秒:
            raise 假游戏卡住(f"画面 {self.当前画面} 超过 {self.最大停滞秒:g} 秒没有变化")

    def _素材(self, 页):
        if 页 not in self._画面缓存:
            路径 = Path(self.场景[页].素材)
            图 = cv2.imdecode(np.fromfile(str(路径), dtype=np.uint8), cv2.IMREAD_COLOR)
            if 图 is None:
                raise ValueError(f"假游戏素材无法读取：{路径.name}")
            if 图.shape[:2] != (600, 800):
                图 = cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)
            self._画面缓存[页] = 图
        return self._画面缓存[页]

    def 获取屏幕图像cv(self, 左边=0, 顶边=0, 右边=2000, 底边=2000):
        self._处理时间()
        计划 = self._故障计划
        if 计划 and self.当前画面 == 计划["页"]:
            if 计划["正常帧数"]:
                计划["正常帧数"] -= 1
            else:
                self._故障计划 = None
                self.故障触发记录.append({"页": self.当前画面, "时刻": self.时钟.现在(), **计划["故障"]})
                self.注入截图故障(**计划["故障"])
        延迟 = self._截图延迟
        if self._延迟剩余次数 is not None:
            if self._延迟剩余次数 <= 0:
                延迟 = 0.0
            else:
                self._延迟剩余次数 -= 1
        self.时钟.前进(延迟)
        self._处理时间()
        self.截图次数 += 1
        if self._失败次数:
            self._失败次数 -= 1
            raise ADB错误("假游戏注入的截图失败")
        if self._黑屏次数:
            self._黑屏次数 -= 1
            图 = np.zeros((600, 800, 3), dtype=np.uint8)
        else:
            图 = self._素材(self.当前画面).copy()
        if 右边 >= 2000 or 底边 >= 2000:
            return 图
        return 图[int(顶边):int(底边), int(左边):int(右边)].copy()

    def _记录(self, 动作, **详情):
        self.操作记录.append({"时刻": self.时钟.现在(), "画面": self.当前画面, "动作": 动作, **详情})

    def 触控(self, x, y):
        self._处理时间()
        x, y = int(x), int(y)
        命中 = [项 for 项 in self.场景[self.当前画面].按钮们
              if 项.区域[0] <= x < 项.区域[2] and 项.区域[1] <= y < 项.区域[3]]
        if len(命中) != 1:
            self._记录("拒绝触控", 坐标=(x, y))
            raise ValueError(f"当前画面有 {len(命中)} 个按钮匹配；未声明或有歧义的坐标已拒绝")
        self._记录("触控", 按钮=命中[0].名称, 坐标=(x, y))
        self._切换(命中[0].下一页)
        return True

    def 连续触控(self, 位置列表, 间隔毫秒=0):
        for x, y in 位置列表:
            self.触控(x, y)
            self.时钟.前进(max(0, 间隔毫秒) / 1000)
        return True

    def 滑动(self, 起点, 终点, 时长毫秒=350):
        self._处理时间()
        self._记录("滑动", 起点=tuple(起点), 终点=tuple(终点), 毫秒=时长毫秒)
        self.时钟.前进(max(0, 时长毫秒) / 1000)
        return True

    def 按键(self, 按键码):
        self._处理时间()
        self._记录("按键", 按键码=按键码)
        return True

    def 游戏内拉远视距(self, 次数=1, **_):
        self._处理时间()
        self._记录("捏合", 次数=次数)
        return True

    def 获取当前前台包名(self):
        return self.包名

    def 取屏幕尺寸(self):
        return self.参考宽度, self.参考高度

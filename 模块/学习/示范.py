"""用户自己手动打，程序只截图记录：学用户怎么选边、什么时候下王。

这个文件里没有任何点击。每场存一个文件夹：对手基地原图、每秒一张战斗小图、结果。
截图上有别人的名字，只留在本机。
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from 模块.学习.评估 import 丢星原因, 排位杯数

目录名 = "示范"
最多场数 = 30
留图间隔秒 = 1.0
最长一场秒 = 280.0
等结果秒 = 5.0


def _写图(文件: Path, 图像, 质量: int, 尺寸=None) -> None:
    import cv2

    if 尺寸 is not None:
        图像 = cv2.resize(图像, 尺寸, interpolation=cv2.INTER_AREA)
    成功, 数据 = cv2.imencode(".jpg", 图像, [cv2.IMWRITE_JPEG_QUALITY, 质量])
    if 成功:
        文件.parent.mkdir(parents=True, exist_ok=True)
        文件.write_bytes(数据.tobytes())


class 示范记录器:
    """画面一张张喂进来，自己分出一场一场。``认页面`` 返回 (页面名, 有没有“下一个”按钮)。"""

    def __init__(self, 根目录, 认页面, 读结果, 时钟=time.monotonic, 现在=time.time):
        self.根 = Path(根目录)
        self._认页面, self._读结果, self._时钟, self._现在 = 认页面, 读结果, 时钟, 现在
        self.完成: list[dict] = []
        self._对手 = None
        self._清空()

    def _清空(self) -> None:
        self._本场 = self._起 = self._上张 = self._结算起 = None
        self._张数 = self._连续战斗 = 0
        self._最好 = (None, None)

    def 看(self, 画面, 原图=None) -> dict | None:
        """看一张画面；一场结束时返回这场的记录。"""
        页面, 有下一个 = self._认页面(画面)
        秒 = self._时钟()
        if 页面 == "战斗中" and 有下一个:
            self._放弃本场()
            self._对手 = (原图 if 原图 is not None else 画面).copy()
            return None
        if self._本场 is None:
            # 搜到对手后，“下一个”消失并连续两张都是战斗，才算开打。
            self._连续战斗 = self._连续战斗 + 1 if 页面 == "战斗中" and self._对手 is not None else 0
            if self._连续战斗 < 2:
                return None
            self._本场, self._起 = self.根 / str(int(self._现在())), 秒
            _写图(self._本场 / "对手.jpg", self._对手, 88)
        if 页面 == "战斗结算":
            self._结算起 = 秒 if self._结算起 is None else self._结算起
            星, 毁 = self._读结果(画面)
            旧星, 旧毁 = self._最好
            self._最好 = (max((值 for 值 in (星, 旧星) if 值 is not None), default=None),
                        max((值 for 值 in (毁, 旧毁) if 值 is not None), default=None))
        if self._上张 is None or 秒 - self._上张 >= 留图间隔秒:
            self._上张 = 秒
            self._张数 += 1
            _写图(self._本场 / f"{int(秒 - self._起):03d}.jpg", 画面, 75, (800, 600))
        回家了 = 页面 in {"主世界主页", "夜世界主页", "主世界战斗模式选择"}
        if 回家了 or 秒 - self._起 > 最长一场秒 or (self._结算起 is not None and 秒 - self._结算起 >= 等结果秒):
            return self._收尾(秒)
        return None

    def _放弃本场(self) -> None:
        if self._本场 is not None:
            shutil.rmtree(self._本场, ignore_errors=True)
        self._清空()

    def _收尾(self, 秒: float) -> dict:
        星, 毁 = self._最好
        记录 = {
            "时间": int(self._本场.name), "打法": "手动示范", "星数": 星, "摧毁率": 毁,
            "排位杯": 排位杯数(星, 毁), "丢星": 丢星原因(星, 毁),
            "秒数": round((self._结算起 or 秒) - self._起, 1), "图数": self._张数,
        }
        (self._本场 / "记录.json").write_text(json.dumps(记录, ensure_ascii=False), encoding="utf-8")
        self._清空()
        self._对手 = None
        self.完成.append(记录)
        for 旧 in sorted((项 for 项 in self.根.iterdir() if 项.is_dir()), key=lambda 项: 项.name)[:-最多场数]:
            shutil.rmtree(旧, ignore_errors=True)
        return 记录


def 读取全部(根目录) -> list[dict]:
    结果 = []
    根 = Path(根目录)
    for 文件 in sorted(根.glob("*/记录.json")) if 根.is_dir() else []:
        try:
            结果.append(json.loads(文件.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return 结果


def 记录(上下文) -> int:
    """一直看到用户按停止；返回记下几场。全程只截图。"""
    from 任务流程.主世界打鱼 import 战斗档案
    from 任务流程.主世界打鱼.搜索页面识别 import 搜索页面识别器
    from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务
    from 核心.核心异常们 import 图像获取失败

    目录 = 战斗档案.档案目录()
    if 目录 is None:
        上下文.置脚本状态("示范记录：没有可写的数据目录，没法记录")
        return 0
    识别器 = 上下文._获取点击页面识别器()
    结算 = 等待战斗结束并回营任务(上下文)

    def 认页面(画面):
        结果 = 识别器.识别(画面, 战斗中=False)
        页面 = 结果.页面 if float(结果.可信度 or 0) >= 0.7 else "未知"
        if 页面 != "战斗中":
            return 页面, False
        命中, _, 依据, 分数 = 搜索页面识别器.查找下一个按钮(画面, 识别器.模板识别)
        return 页面, bool(命中 and 搜索页面识别器.按钮证据可信(依据, 分数))

    def 读结果(画面):
        _, 文本, _, 毁 = 结算.识别结算帧(画面)
        return 结算.识别星数(画面, 文本), 毁

    记录器 = 示范记录器(目录 / 目录名, 认页面, 读结果)
    上下文.置脚本状态("示范记录：现在由你来打，程序只截图、不点任何东西；打完按“停止记录”", 90)
    while not 上下文.停止事件.is_set():
        上下文.保活心跳("示范记录", 超时秒=90)
        try:
            画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        except 图像获取失败:
            上下文.停止事件.wait(2.0)
            continue
        这场 = 记录器.看(画面, getattr(上下文.op, "_原始截图缓存", None))
        if 这场 is not None:
            成绩 = (f"{这场['星数']} 星 {这场['摧毁率']}%" if 这场["排位杯"] is not None else "没读到结果")
            上下文.置脚本状态(f"示范记录：第 {len(记录器.完成)} 场，{成绩}，存了 {这场['图数']} 张图", 90)
        上下文.停止事件.wait(0.4)
    return len(记录器.完成)

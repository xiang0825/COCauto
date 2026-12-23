"""主页左侧那个部落战图标：只看，不点。给「排位/部落战期间至少留 2~3 个英雄」用（用户 12/18）。

图标两种：交叉剑＝普通部落战，金色徽章＝部落联赛。下面是倒计时就是正在进行，「已结束」就是没有；
左上角红色数字是本人还剩几次进攻（准备日没有数字）。

真正打部落战是另一个任务（docs/部落战任务.md）；那边写的记录更细，这里不覆盖。
"""
from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常

状态键 = "clan_war_state"
来源名 = "主页倒计时"
图标区域 = (14, 348, 74, 400)
文字区域 = (8, 396, 80, 428)
次数区域 = (6, 350, 32, 374)
图标最低分 = 0.70          # 实机：对的 ≥0.81，别的 ≤0.35
间隔秒 = 300.0
余量秒 = 900               # 倒计时走完到下一次再看之间，先当作还在进行


@lru_cache(maxsize=1)
def _模板们() -> dict:
    目录 = Path(__file__).resolve().parents[1] / "img" / "部落战"
    return {文件.stem: cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_COLOR) for 文件 in 目录.glob("*.png")}


def _读(引擎, 图像, 区域, 倍: int) -> list[str]:
    左, 上, 右, 下 = 区域
    返回 = 引擎(cv2.resize(图像[上:下, 左:右], None, fx=倍, fy=倍, interpolation=cv2.INTER_CUBIC))
    结果 = 返回[0] if isinstance(返回, tuple) else 返回
    return [str(项[1]).replace(" ", "") for 项 in 结果 or []]


def 读主页(图像, 引擎) -> dict | None:
    """返回 {类, 剩余秒, 还能打}；没有图标返回 None；「已结束」剩余秒是 0，读不清是 None。"""
    if getattr(图像, "shape", ())[:2] != (600, 800):
        return None
    左, 上, 右, 下 = 图标区域
    块 = 图像[上:下, 左:右]
    分们 = {名: float(cv2.matchTemplate(块, 图, cv2.TM_CCOEFF_NORMED).max()) for 名, 图 in _模板们().items()}
    类 = max(分们, key=分们.get, default=None)
    if 类 is None or 分们[类] < 图标最低分:
        return None
    from 任务流程.主世界打鱼.排位状态 import 解析时长秒

    全 = "".join(_读(引擎, 图像, 文字区域, 3))
    剩余 = 0 if any(词 in 全 for 词 in ("结束", "結束")) else 解析时长秒(全)
    左, 上, 右, 下 = 次数区域
    色 = cv2.cvtColor(图像[上:下, 左:右], cv2.COLOR_BGR2HSV)
    红 = ((色[:, :, 0] <= 6) | (色[:, :, 0] >= 172)) & (色[:, :, 1] > 150) & (色[:, :, 2] > 130)
    # 实机有数字时红色占 0.16~0.19，没有是 0。数字太小读不准，只分「还有 / 没有」进攻次数。
    return {"类": 类, "剩余秒": 剩余, "还能打": bool(float(红.mean()) >= 0.08)}


def 还是观战那场(旧: dict, 新截止: float) -> bool:
    """地图上看过这场没进名单。主页图标看不出来，只看倒计时是不是同一场：准备日接着的战斗日也算。

    12/23 15:07 副号的「观战」被图标读成「准备日」盖掉，白白为它留王，首页还多一个倒计时。
    """
    截止 = float(旧.get("截止") or 0)
    if 旧.get("状态") != "观战" or not 截止 or not 新截止:
        return False
    return any(abs(新截止 - 截止 - 差) < 3600 for 差 in ((0, 86400) if 旧.get("阶段") == "准备日" else (0,)))


def 更新(上下文, 图像, 现在: float | None = None) -> dict | None:
    """主页画面上看一眼，写进 ``clan_war_state``。最多 5 分钟一次；任何失败都不影响别的事。"""
    from 任务流程.日常 import 日常公共

    数据库, 取引擎 = getattr(上下文, "数据库", None), getattr(上下文, "获取OCR引擎", None)
    if 数据库 is None or not callable(取引擎) or not isinstance(图像, np.ndarray):
        return None
    时刻 = time.monotonic()
    if 时刻 < float(getattr(上下文, "_部落战下次看", 0.0) or 0.0):
        return None
    上下文._部落战下次看 = 时刻 + 间隔秒
    现在 = time.time() if 现在 is None else float(现在)
    try:
        旧 = 日常公共.读取任务记录(数据库, 状态键)
        地图已过期 = 旧.get("来源") == "部落战地图" and 0 < float(旧.get("截止") or 0) <= 现在
        if 旧 and not 地图已过期 and 旧.get("来源") != 来源名 and 现在 - float(旧.get("时间") or 0) < 6 * 3600:
            return None                     # 部落战任务自己刚写过，比这里准
        读到 = 读主页(图像, 取引擎())
        if 读到 is not None and 读到["剩余秒"] is None:
            return None                     # 图标在、字没读清：保留上次的
        if not 读到 or not 读到["剩余秒"]:
            新 = {"状态": "无", "截止": 0, "剩余进攻": 0}
        else:
            前缀 = "联赛" if 读到["类"] == "部落联赛" else ""
            打 = 读到["还能打"]
            新 = {
                "状态": (前缀 + ("战斗" if 打 else "准备")) if 前缀 else ("战斗日" if 打 else "准备日"),
                "截止": 现在 + 读到["剩余秒"] + 余量秒, "剩余进攻": None, "有进攻提示": 打,
            }
        少了 = float(旧.get("截止") or 0) - float(新["截止"])
        if 新["截止"] and 旧.get("来源") == 来源名 and any(abs(少了 - 小时 * 3600) < 600 for 小时 in (10, 20)):
            return None                     # 「13 小时」漏读成「3 小时」：时间不会自己少正好 10 小时，留着上次的
        if 还是观战那场(旧, float(新["截止"])):
            新.update(状态="观战", 阶段=新["状态"], 剩余进攻=0, 有进攻提示=False)
        新.update(时间=现在, 来源=来源名)
        日常公共.写入任务记录(数据库, 状态键, 新)
        if 新["状态"] != 旧.get("状态") and (旧 or 新["状态"] != "无"):
            秒 = int(读到["剩余秒"] or 0) if 读到 else 0
            上下文.置脚本状态(
                "部落战：现在没有进行中的部落战" if 新["状态"] == "无" else
                f"部落战：{新['状态']}，倒计时 {秒 // 3600} 小时 {秒 % 3600 // 60} 分；期间保留英雄，程序不会自动打部落战"
            )
        return 新
    except Exception:
        记录当前异常()
        return None

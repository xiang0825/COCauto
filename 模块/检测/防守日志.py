"""「战斗记录」窗口怎么看：每一行几星、摧毁多少、丢了多少、多久以前。只看图，不点。

2026-10 改版以后，战斗记录收在「战斗」按钮里面（常规战那张卡左上角的卷轴）。上面两页：常规战、排位战；
下面两页：防守日志、进攻日志。每一行右边是红底（丢了东西）或绿底（抢到的）。坐标都是 800x600。
"""
from __future__ import annotations

import re
from typing import Any, Callable

import cv2
import numpy as np

页签 = {"常规": (291, 41), "排位": (508, 41)}
小页签 = {"防守": (329, 95), "进攻": (487, 95)}
标题区域 = (180, 20, 620, 112)
关闭位置 = (737, 34)
_底色列, _列表上, _列表下 = 638, 112, 573
_整行高 = 108                      # 一整行 117～119；露半截的不读，翻一页再读
_星列, _星行 = (649, 670, 690), (23, 32)
_时间格, _摧毁格 = (612, 3, 749, 18), (698, 17, 750, 38)
_数字格 = {"金币": (552, 29, 640, 51), "圣水": (552, 53, 640, 76), "黑油": (552, 78, 640, 101)}


def _分(图, 位置) -> float:
    x, y = 位置
    return float(图[y - 7:y + 7, x - 62:x - 38].mean())


def 在哪页(图) -> tuple[str, str]:
    """选中的页签更亮。返回（常规／排位，防守／进攻）。"""
    return max(页签, key=lambda 名: _分(图, 页签[名])), max(小页签, key=lambda 名: _分(图, 小页签[名]))


def 是战斗记录(文字们) -> bool:
    全 = "".join(str(文) for 文, _ in 文字们)
    return "防守日志" in 全 and ("常规战" in 全 or "排位战" in 全)


def 找行(图) -> list[int]:
    """每一整行最上边的 y。"""
    列 = cv2.cvtColor(图[_列表上:_列表下, _底色列:_底色列 + 1], cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(int)
    色, 浓, 亮 = 列[:, 0], 列[:, 1], 列[:, 2]
    有 = (((色 <= 6) | (色 >= 172)) & (浓 > 120) & (亮 > 110)) | ((色 >= 35) & (色 <= 70) & (浓 > 90) & (亮 > 80))
    出, 起 = [], None
    for 序, 是 in enumerate([*有, False]):
        if 是 and 起 is None:
            起 = 序
        elif not 是 and 起 is not None:
            if 序 - 起 >= _整行高:
                出.append(_列表上 + 起)
            起 = None
    return 出


def 数星(图, 顶: int) -> int:
    """亮的星是白的，没拿到的是暗红（或暗绿）的。"""
    块 = cv2.cvtColor(图[顶 + _星行[0]:顶 + _星行[1], :], cv2.COLOR_BGR2HSV)
    return sum(bool(np.median(块[:, x - 3:x + 4, 1]) < 70 and np.median(块[:, x - 3:x + 4, 2]) > 170) for x in _星列)


def 多久前(文: str) -> int | None:
    """「1天 5小时 1分钟前」→ 秒。「时」前面的「小」常读丢。"""
    文 = re.sub(r"\s+", "", str(文 or "")).replace("夭", "天")
    天, 时, 分, 秒 = (re.search(式, 文) for 式 in (r"(\d+)天", r"(\d+)小?时", r"(\d+)分", r"(\d+)秒"))
    if not (天 or 时 or 分 or 秒):
        return None
    return sum(int(中[1]) * 倍 for 中, 倍 in ((天, 86400), (时, 3600), (分, 60), (秒, 1)) if 中)


def _数(文: str) -> int | None:
    字 = re.sub(r"\D", "", str(文 or ""))
    return int(字) if 字 else None


def _放大(图, 顶: int, 格) -> np.ndarray:
    左, 上, 右, 下 = 格
    块 = 图[顶 + 上:顶 + 下, 左:右]
    return cv2.copyMakeBorder(cv2.resize(块, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC), 12, 12, 12, 12, cv2.BORDER_REPLICATE)


def _时间字(图, 顶: int) -> np.ndarray:
    """「4小时 13分钟前」字很小、又是浅字压在红底上，照原色读常丢掉前半截（4 小时 13 分读成 13 分）：转灰、拉开对比、反白再读。"""
    左, 上, 右, 下 = _时间格
    灰 = cv2.cvtColor(图[顶 + 上:顶 + 下, 左:右], cv2.COLOR_BGR2GRAY)
    低, 高 = np.percentile(灰, 2), np.percentile(灰, 99)
    灰 = np.clip((灰 - 低) * 255.0 / max(高 - 低, 1), 0, 255).astype(np.uint8)
    灰 = 255 - cv2.resize(灰, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    return cv2.cvtColor(cv2.copyMakeBorder(灰, 14, 14, 14, 14, cv2.BORDER_REPLICATE), cv2.COLOR_GRAY2BGR)


def 读一行(图, 顶: int, 认字: Callable[[Any], str]) -> dict[str, Any] | None:
    """名字不读也不留。读不出时间或摧毁率就返回 None（这一行不算）。"""
    前 = 多久前(认字(_时间字(图, 顶)))
    中 = re.search(r"(\d{1,3})\s*[%％]", 认字(_放大(图, 顶, _摧毁格)))
    星 = 数星(图, 顶)
    if 前 is None or not 中 or int(中[1]) > 100 or (星 == 3) != (int(中[1]) == 100):
        return None
    return {"多久前": 前, "星数": 星, "摧毁率": int(中[1]), **{名: _数(认字(_放大(图, 顶, 格))) for 名, 格 in _数字格.items()}}

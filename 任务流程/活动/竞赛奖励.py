"""部落竞赛的奖励：竞赛还没结束就先读出六列各有什么、照这个号缺什么想好每列选哪个（rc371）。

用户 2026-12-23：「竞赛奖励你跟着需求来选」「不要等要到了才思考」。
12/23 17:56 实机看「奖励」栏：六列、每列三样，写着「部落竞赛结束后，您可以从每一列已解锁的奖励中选择一项奖励」；
列顶绿勾＝已解锁；带「i」的是道具，点开才有名字；不带的是金币、圣水、黑油、宝石，格子里直接写数量。
点「i」弹出的窗：上面一行是名字，袋子上写着手上有几个（「2/5」），右上角红 X 关掉；点空白处关不掉。

这里只读、只想，不领：领奖页要等 12/28 竞赛结束才看得到，没看过的页面不去点。
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from typing import Any

import cv2
import numpy as np

列起, 列距, 最多列 = 310, 72, 6
行们 = (207, 284, 361)
i偏移 = (18, -26)
_绿勾, _列底 = (98, 211, 174), (89, 210, 210)          # BGR
_亿 = 1e8


@dataclass(frozen=True)
class 格:
    列: int
    行: int
    名: str = ""              # 道具先是空的，点「i」读到才有
    数: int = 1
    道具: bool = False
    有: int = 0              # 手上已经有几个
    限: int = 0              # 最多放几个；0＝不知道

    @property
    def 点(self) -> tuple[int, int]:
        return 列起 + 列距 * self.列, 行们[self.行]

    @property
    def i点(self) -> tuple[int, int]:
        x, y = self.点
        return x + i偏移[0], y + i偏移[1]

    def 说法(self) -> str:
        if self.名 in ("金币", "圣水"):
            return f"{self.名} {self.数 / 10000:.0f} 万"
        return f"{self.名 or '没读出名字的道具'}" + (f" {self.数}" if self.名 in ("黑油", "宝石") else f"×{self.数}" if self.数 > 1 else "")


def _近(图, x: int, y: int, 色, 差: int = 26) -> bool:
    return bool(np.abs(图[y - 2:y + 3, x - 2:x + 3].reshape(-1, 3).astype(int) - 色).max(axis=1).mean() < 差)


def _资源(图, x: int, y: int) -> str:
    """格子里画的是哪种钱；都不像返回空。"""
    h, s, v = np.median(cv2.cvtColor(图[y - 14:y + 8, x - 10:x + 10], cv2.COLOR_BGR2HSV).reshape(-1, 3), axis=0)
    if v < 100:
        return "黑油"
    if s < 90:
        return ""
    return "金币" if 20 <= h <= 32 and s > 150 else "圣水" if 138 <= h <= 152 and s > 150 else "宝石" if 35 <= h <= 50 else ""


def 读格子(图, 文字们: list[tuple[str, tuple[int, int]]]) -> list[list[格]]:
    """奖励栏 → 已解锁的每一列有哪些；不是这一页返回空。``文字们`` 是整页读到的字。"""
    出 = []
    for 列 in range(最多列):
        x = 列起 + 列距 * 列
        if not (_近(图, x, 170, _列底) and any(_近(图, x + 偏, 141, _绿勾) for 偏 in (-14, 14))):
            continue
        格们 = []
        for 行, y in enumerate(行们):
            角 = 图[y - 34:y - 14, x + 10:x + 28]
            道具 = float((角.min(axis=2) > 215).mean()) >= 0.04
            数字 = ["".join(re.findall(r"\d", 文)) for 文, 点 in 文字们 if abs(点[0] - x) < 34 and 6 <= 点[1] - y <= 30]
            数 = next((int(段) for 段 in 数字 if 段), 1)
            名 = "" if 道具 else _资源(图, x, y)
            if 道具 or 名:
                格们.append(格(列, 行, 名, 数, 道具))
        if 格们:
            出.append(格们)
    return 出


def 数量块(图, 一: 格) -> list:
    """格子下边写数量的那一小条，放大了再认（原大只有十来个像素高，整页识字时常漏掉）。

    给两种裁法：12/23 三帧真画面里各自都漏过一次「6」，合起来没漏。
    """
    x, y = 一.点
    全 = cv2.resize(图[y + 8:y + 32, x - 26:x + 26], None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    数 = cv2.resize(图[y + 8:y + 32, x - 4:x + 30], None, fx=5, fy=5, interpolation=cv2.INTER_CUBIC)
    return [全, cv2.copyMakeBorder(数, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=(90, 90, 90))]


def 认数量(文们: list[str]) -> int:
    """每种裁法读到的字各一段，取大的；6 会读成 B 或 G，1 常读不出来（当 1）。"""
    数们 = [文.strip().upper().translate(str.maketrans("BGSOIL", "665011")) for 文 in 文们]
    return max([int(数) for 数 in 数们 if 数.isdigit() and 1 <= int(数) <= 50], default=1)


# ------------------------------------------------------------------ 照需要打分

# 单位大约是「省下几个工人小时」。书按升一次大件算；药水按说明书上的加速量算。
# 前十一种的名字是 12/23 18:17 在副号上逐个点开看到的，其余照游戏里别处的叫法。
_道具分 = {
    "英雄之书": 170.0, "建筑工人药水": 45.0, "研究药水": 23.0, "时光钟楼药水": 9.0, "超级药水": 6.0, "英雄药水": 4.0,
    "建筑大师星瓶": 3.0, "壁垒之戒": 1.6, "移位任意铲": 0.5,
    "万能之书": 200.0, "建筑之书": 170.0, "战斗之书": 110.0, "法术之书": 90.0, "战宠药水": 12.0, "力量药水": 4.0, "资源药水": 6.0,
}
_符石币 = {"金币": "金币", "圣水": "圣水", "暗黑重油": "黑油"}


def 认名字(标题: str) -> str:
    """道具窗标题 → 名字；没见过的照原样返回（分数算 0，但日志里看得出是什么）。"""
    文 = str(标题 or "").replace(" ", "")
    for 名 in sorted(_道具分, key=len, reverse=True):
        if 名 in 文:
            return 名
    if 文.endswith(("符石", "符文")):
        for 词, 币 in _符石币.items():
            if 词 in 文:
                return f"{'夜世界' if '建筑大师' in 文 else ''}{币}符石"
    return 文[:12]


def 读窗(文字们: list[tuple[str, tuple[int, int]]]) -> tuple[str, int, int] | None:
    """道具窗 → (名字, 手上几个, 最多几个)；不是道具窗返回 None。"""
    题 = [文 for 文, (x, y) in 文字们 if 58 <= y <= 92 and 230 <= x <= 570 and len(文) >= 2]
    袋 = [配 for 文, (x, y) in 文字们 if 340 <= x <= 460 and 250 <= y <= 295 and (配 := re.fullmatch(r"(\d{1,2})/(\d{1,2})", 文.replace(" ", "")))]
    if len(题) != 1 or len(袋) != 1:
        return None
    return 认名字(题[0]), int(袋[0][1]), int(袋[0][2])


def 打分(一: 格, 情况: dict[str, Any]) -> float:
    """这个号现在拿这一样值多少。``情况``：{仓: {金币, 圣水, 黑油 → 几成}, 上限: {…}, 冲夜世界, 夜仓: {…}, 研究满了}。"""
    仓, 限 = 情况.get("仓") or {}, 情况.get("上限") or {}
    if 一.名 in ("金币", "圣水", "黑油"):
        空 = max(0.0, 1.0 - float(仓.get(一.名, 0.5))) * float(限.get(一.名) or _亿)
        装得下 = min(float(一.数), 空)
        return 装得下 / (6000.0 if 一.名 == "黑油" else 600_000.0)      # 大约打三分钟抢 200 万
    if 一.名 == "宝石":
        return 一.数 * 0.12
    if 一.限 and 一.有 >= 一.限:
        return 0.5                          # 放不下了，拿了也是换成几颗宝石
    if 一.名.endswith("符石"):
        币, 夜 = 一.名.removeprefix("夜世界").removesuffix("符石"), 一.名.startswith("夜世界")
        if 夜:                              # 冲 9 本卡的就是夜世界圣水：灌满一次顶打十几个小时
            return 150.0 * (1.0 - float((情况.get("夜仓") or {}).get(币, 0.5))) if 情况.get("冲夜世界") else 4.0
        return 打分(replace(一, 名=币, 数=int(限.get(币) or 0), 道具=False), 情况)
    分 = _道具分.get(一.名, 0.0)
    if 情况.get("冲夜世界"):
        分 = {"时光钟楼药水": 27.0, "建筑大师星瓶": 10.0}.get(一.名, 分)
    if 一.名 == "英雄之书" and 情况.get("王都满了"):
        分 = 0.0
    if 一.名 in ("研究药水", "战斗之书", "法术之书") and 情况.get("研究满了"):
        分 = 0.0
    return 分 * max(1, min(一.数, 一.限 - 一.有) if 一.限 else 一.数)


def 想好(列们: list[list[格]], 情况: dict[str, Any], 多选: int = 0) -> list[格]:
    """每列挑分最高的；个人积分打满能多选的，再从剩下的里挑最好的。同分挑靠上的。"""
    选 = [max(列, key=lambda 一: (打分(一, 情况), -一.行)) for 列 in 列们 if 列]
    剩 = sorted((一 for 列 in 列们 for 一 in 列 if 一 not in 选), key=lambda 一: -打分(一, 情况))
    return 选 + 剩[:max(0, 多选)]


def 看情况(状态: dict[str, Any], 档=None) -> dict[str, Any]:
    """从账号状态和村庄档案里取打分要用的那几样。"""
    def 几成(键: str) -> tuple[dict[str, float], dict[str, int]]:
        资 = 状态.get(键) if isinstance(状态.get(键), dict) else {}
        限 = {名: int(值) for 名, 值 in (资.get("储罐参考上限") or {}).items() if 值}
        return {名: min(1.0, int(资[名]) / 上) for 名, 上 in 限.items() if 资.get(名) is not None}, 限

    仓, 限 = 几成("家乡资源")
    情 = {"仓": 仓, "上限": 限, "夜仓": 几成("夜世界资源")[0]}
    if 档 is not None:
        情["冲夜世界"] = 0 < int(档.夜世界大本营 or 0) < 9
        for 键, 类 in (("王都满了", "英雄"), ("研究满了", "实验室")):
            项们 = [项 for 项 in 档.某类(类) if 项.上限]
            情[键] = bool(项们) and all(项.还差 <= 0 for 项 in 项们)
    return 情


def 存成(列们: list[list[格]]) -> list[list[dict[str, Any]]]:
    return [[asdict(一) for 一 in 列] for 列 in 列们]


def 取出(存: Any) -> list[list[格]]:
    """记录坏了就当没读过。"""
    try:
        return [[格(**一) for 一 in 列] for 列 in 存 or []]
    except (TypeError, ValueError):
        return []


def 说法(选: list[格]) -> str:
    return "、".join(一.说法() for 一 in 选)


__all__ = ["格", "读格子", "读窗", "认名字", "打分", "想好", "看情况", "存成", "取出", "说法", "数量块", "认数量"]

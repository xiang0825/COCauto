"""一场战斗里什么时候发生了什么：只记录，不影响进攻。

由进攻流程在确认开战时创建，挂在上下文上；各处用 ``记`` 打点，没有时间线就什么都不做。
截图是顺手收的（ADB 每来一张新画面看一眼时间），不会为了记录多截一张。
"""
from __future__ import annotations

import time

战斗总秒 = 180.0
结算延迟秒 = 5.0      # 打完到认出结算页大约这么久
倍速 = 4.0


def _还在打(图: bytes) -> bool:
    """左下角还看得见红色的「放弃」「结束战斗」。12/24 核对 22 场：还在打时那一块七成以上是红的，结算画面是 0。"""
    import cv2
    import numpy as np

    画 = cv2.imdecode(np.frombuffer(图, np.uint8), cv2.IMREAD_COLOR)
    if 画 is None or 画.shape[:2] != (600, 800):
        return False
    蓝, 绿, 红 = (画[430:466, 14:100, 道] for 道 in range(3))
    return bool(((红 > 200) & (绿 < 110) & (蓝 < 120)).mean() >= 0.4)


def _到百(值) -> bool:
    try:
        return int(值) >= 100
    except (TypeError, ValueError):
        return False


class 战斗时间线:
    def __init__(self, 时钟=time.monotonic, 留图间隔秒: float = 5.0, 最多留图: int = 45):
        self._时钟, self.留图间隔秒, self.最多留图 = 时钟, 留图间隔秒, 最多留图
        self._起 = 时钟()
        self.事件: dict[str, float] = {}
        self.投放: dict[str, list[float]] = {}
        self.进度: list[tuple[float, int]] = []
        self.奖励: list[str] = []
        self.打掉的防空: set = set()
        self.剩防空: int | None = None
        self.图: list[tuple[float, bytes]] = []
        self.帧数 = 0

    def 秒(self) -> float:
        return round(self._时钟() - self._起, 1)

    def 记事件(self, 名: str) -> None:
        self.事件.setdefault(名, self.秒())

    def 记投放(self, 名: str) -> None:
        首末 = self.投放.setdefault(名, [self.秒(), 0.0])
        首末[1] = self.秒()

    def 记打掉防空(self, 点) -> None:
        self.打掉的防空.add(tuple(点))

    def 补数打掉防空(self, 防空们, 目录) -> None:
        """闪电拆了几座，战后拿过程截图数一遍（rc384）。

        只带两个闪电时放完就赶着下兵，没人回头看，档案一直记 0 座；12/24 拿截图核对，12 场里 4 场其实拆了一两座。
        放完一秒以后连着两张都不见了才算（烟会盖住）；头一张离下兵超过六秒就不数，那可能是兵拆的。
        """
        时 = self.投放.get("法术_闪电")
        if not 时 or not 防空们:
            return
        兵 = min((值[0] for 名, 值 in self.投放.items() if 名.startswith("兵种_")), default=时[1])
        后 = [(秒, 图) for 秒, 图 in self.图 if 秒 >= 时[1] + 1.0][:2]
        if len(后) < 2 or 后[0][0] > 兵 + 6.0:
            return
        看得见 = self._看得见的(防空们)
        self.打掉的防空.update(set(看得见) - self._还站着(看得见, 目录, [图 for _, 图 in 后]))

    @staticmethod
    def _看得见的(防空们) -> list[tuple[int, int]]:
        """屏幕上面的倒计时盖着的不算，看不出还在不在（12/24 15:19 两座都还站着，却认成没了）。"""
        return [(项[0], 项[1]) for 项 in 防空们 if not (项[1] - 30 < 66 and 320 < 项[0] < 480)]

    @staticmethod
    def _还站着(点们, 目录, 图们) -> set:
        import cv2
        import numpy as np

        from 模块.检测 import 防空识别

        画们 = [cv2.imdecode(np.frombuffer(图, np.uint8), cv2.IMREAD_COLOR) for 图 in 图们]
        return {点 for 点 in 点们 if any(防空识别.防空仍在(画, 目录, 点) for 画 in 画们)}

    def 数剩下的防空(self, 防空们, 目录, 摧毁率=None) -> None:
        """打完时还站着几座（rc384）。以前拿总数减闪电拆的，兵拆的没算，三星满分也说「还有 4 座没打掉」。"""
        if not 防空们:
            return
        if _到百(摧毁率):
            self.剩防空 = 0
            return
        图们 = [图 for _, 图 in self.图[1:]]
        while 图们 and not _还在打(图们[-1]):          # 结算画面常常拍进去一两张，上面一座防空都认不出
            图们.pop()
        if 图们 and len(看得见 := self._看得见的(防空们)) == len(防空们):
            self.剩防空 = len(self._还站着(看得见, 目录, 图们[-1:]))

    def 记进度(self, 值) -> None:
        if 值 is not None and (not self.进度 or int(值) > self.进度[-1][1]):
            self.进度.append((self.秒(), int(值)))

    def 收图(self, 原图) -> None:
        """每来一张新画面调用一次；够间隔才压成小图放进内存，战后再写盘。"""
        self.帧数 += 1
        现在 = self.秒()
        if len(self.图) >= self.最多留图 or (self.图 and 现在 - self.图[-1][0] < self.留图间隔秒):
            return
        import cv2

        小图 = cv2.resize(原图, (800, 600), interpolation=cv2.INTER_AREA)
        成功, 数据 = cv2.imencode(".jpg", 小图, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if 成功:
            self.图.append((现在, 数据.tobytes()))

    def 结束原因(self, 摧毁率=None) -> str:
        """全部摧毁 / 时间到 / 兵打光。点了倍速以后，游戏里的时间走得快四倍。"""
        if 摧毁率 is not None and int(摧毁率) >= 100:
            return "全部摧毁"
        真实 = self.事件.get("结束", self.秒()) - 结算延迟秒
        点倍速 = self.事件.get("倍速")
        游戏内 = 真实 if 点倍速 is None or 真实 < 点倍速 else 点倍速 + (真实 - 点倍速) * 倍速
        return "时间到" if 游戏内 >= 战斗总秒 - 5 else "兵打光"

    def 摘要(self, 摧毁率=None) -> dict:
        return {
            "结束原因": self.结束原因(摧毁率),
            "事件": dict(self.事件),
            "投放": {名: list(值) for 名, 值 in self.投放.items()},
            "进度": [list(项) for 项 in self.进度],
            "奖励": list(self.奖励),
            "打掉防空": len(self.打掉的防空),
            "剩防空": self.剩防空,
            "每秒截图": round(self.帧数 / self.秒(), 1) if self.秒() > 0 else None,
        }


def 开始(上下文) -> 战斗时间线:
    留 = getattr(getattr(上下文, "设置", None), "保存战斗回放", True) is not False
    线 = 战斗时间线() if 留 else 战斗时间线(最多留图=0)        # 关了回放也照样记时间和投放
    上下文._战斗时间线 = 线
    op = getattr(上下文, "op", None)
    if op is not None:
        op._战斗录像 = 线
    return 线


def 停止收图(上下文) -> None:
    op = getattr(上下文, "op", None)
    if op is not None:
        op._战斗录像 = None


def 记(上下文, 方法: str, *参数) -> None:
    """打点：没有时间线、参数不对、任何异常都当没发生。"""
    线 = getattr(上下文, "_战斗时间线", None)
    if not isinstance(线, 战斗时间线):
        return
    try:
        getattr(线, 方法)(*参数)
    except Exception:
        pass

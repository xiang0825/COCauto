"""总览页最显眼的倒计时：部落战、部落竞赛还有多久结束，每个号还剩什么机会，几点回去看一轮。只读，不改。"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

from 工具包.异常记录 import 记录当前异常
from 模块 import 收尾排班
from 模块.部落战排班 import 最后半小时

图标 = {"部落战": "⚔️", "部落战开打": "⚔️", "部落竞赛": "🏆"}


@dataclass(frozen=True)
class 条:
    名: str
    截止: float
    说: str = field(compare=False, default="")
    谁: str = field(compare=False, default="")      # 哪个号的；只有一个号就空着

    def 标题(self) -> str:
        """12/23 用户：「小号也没有打部落战怎么有倒计时」——标题没写是主号的。"""
        return f"{图标.get(self.名, '⏳')} {self.谁}的{self.名}" if self.谁 else f"{图标.get(self.名, '⏳')} {self.名}"

    def 剩余(self, 现在: float) -> str:
        秒 = max(0, int(self.截止 - 现在))
        if 秒 >= 86400:
            return f"{秒 // 86400} 天 {秒 % 86400 // 3600} 小时"
        return f"{秒 // 3600}:{秒 % 3600 // 60:02d}:{秒 % 60:02d}"

    def 急(self, 现在: float) -> bool:
        return self.名 != "部落战开打" and self.截止 - 现在 <= 最后半小时


def _时刻(时刻: float, 现在: float) -> str:
    from 应用.总览数据 import 时刻文字

    return 时刻文字(时刻, 现在)


def _几点回来(截止: float, 现在: float) -> str:
    return "现在就" if 截止 - 最后半小时 <= 现在 else _时刻(截止 - 最后半小时, 现在) + " "


def _叫(槽: dict, 几个号: int) -> str:
    if 几个号 < 2:
        return ""
    return "主号" if 槽.get("主号") else f"{槽['大本营']} 本" if 槽.get("大本营") else "另一个号"


def 列(状态: dict, 设置, 现在: float | None = None) -> list[条]:
    """先结束的排前面。``状态``：现在这个号的运行时状态；别的号读它离开时存下来的那份。"""
    from 模块 import 多账号隔离

    现在 = time.time() if 现在 is None else 现在
    打战 = getattr(设置, "是否自动打部落战", False) is True
    做赛 = getattr(设置, "是否部落竞赛接任务", False) is True
    槽们, 果, 赛们, 到 = 多账号隔离.列出全部账号槽() or [{"当前": True}], [], [], 收尾排班.竞赛截止(现在)
    没参战 = []
    for 槽 in 槽们:
        try:
            自己 = 状态 if 槽.get("当前") else (多账号隔离.读快照(槽["槽键"]) or {}).get("状态") or {}
            件们 = 收尾排班.事们(自己, 现在, 打部落战=打战, 做竞赛=做赛, 竞赛到=到)
        except Exception:
            记录当前异常()
            continue
        叫 = _叫(槽, len(槽们))
        if 叫 and 收尾排班.没参战(自己, 现在):
            没参战.append(叫)
        for 件 in 件们:
            if 件.名 == "部落竞赛":
                赛们.append((槽.get("主号") is not True, 叫 + " " * bool(叫) + (件.还能做 or "已经满分")))
            elif 件.名 == "部落战开打":
                果.append(条(件.名, 件.截止, f"{件.还能做}，开打后先看对号", 叫))
            else:
                果.append(条(件.名, 件.截止, ("进攻都用完了" if not 件.还能做 else 件.还能做 + (
                    f"，{_几点回来(件.截止, 现在)}看一轮再打" if 打战 else "，没开自动打，要自己进游戏打")), 叫))
    if 没参战:
        果 = [replace(项, 说=f"{项.说}；{'、'.join(没参战)} 没参战，不用管") for 项 in 果]
    if 赛们 and 到:
        看 = f"；{_几点回来(到, 现在)}每个号再看一轮" if 做赛 and any("已经满分" not in 话 for _, 话 in 赛们) else ""
        果.append(条("部落竞赛", 到, " · ".join(话 for _, 话 in sorted(赛们)) + 看))
    return sorted(果, key=lambda 项: 项.截止)


__all__ = ["条", "列", "图标"]

"""选定对手、开战那一刻，后台把整个村子认一遍（``模块/检测/建筑模型``），不耽误下兵。

一次要一两秒（电脑忙时五六秒），挑对手时一家家认太慢，所以还是用模板挑；真要打的这一家再认清楚：
- 模板没认出大本营的，用它补上，「从大本营近的那侧打」才有得选（12/25 查 43 场，模板漏了 13 场，它一场没漏）；
- 模板漏掉的地狱之塔、投石炮、喷火器补进冰冻的目标（同一批对局多出 34 座，看图都是真的）；
- 整张表写进战斗档案，以后学挑对手、学从哪边打用。
认不了、还没认完都当没有，照旧用模板。
"""
from __future__ import annotations

import threading
import time

from 工具包.异常记录 import 记录当前异常

等大本营秒 = 8.0            # 模板没认出大本营才等；侦察时间三十秒，开战后不等
大本营偏 = (5, 0)          # 它的框中心比模板量的门口偏左 5 像素


def 开始(上下文, 图像) -> None:
    """图像是开战画面（800×600、已拉到最远）。马上返回。"""
    活 = {"完": threading.Event(), "建": [], "起": time.monotonic(), "秒": None}
    上下文._本场建筑活 = 活

    def 做() -> None:
        try:
            from 模块.检测 import 建筑模型

            活["建"] = 建筑模型.找建筑(图像)
            建筑模型.释放()                        # 几分钟才用一次，内存先让出来
        except Exception:
            记录当前异常()
        finally:
            活["秒"] = round(time.monotonic() - 活["起"], 1)
            活["完"].set()

    try:
        threading.Thread(target=做, name="认清这家", daemon=True).start()
    except RuntimeError:
        记录当前异常()
        活["完"].set()


def 建筑们(上下文, 等秒: float = 0.0) -> list:
    活 = getattr(上下文, "_本场建筑活", None)
    if not isinstance(活, dict):
        return []
    return 活["建"] if 活["完"].wait(max(0.0, 等秒)) else []


def 大本营(上下文, 等秒: float = 等大本营秒) -> tuple[int, int, float] | None:
    项 = next((项 for 项 in 建筑们(上下文, 等秒) if 项.名称 == "大本营"), None)
    return (项.x + 大本营偏[0], 项.y + 大本营偏[1], 项.分) if 项 is not None else None


__all__ = ["开始", "建筑们", "大本营"]

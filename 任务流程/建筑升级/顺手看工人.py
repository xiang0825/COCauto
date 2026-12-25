"""主页一出现就顺手看一眼右下角的工人数和实验室，不用等到下一次「检查工人」。

12/22 用户自己提早结束了一个升级，工人空出来了；程序那时在配兵、打仗、看竞赛，二十多分钟
没再读过右下角，界面上一直写着 0 个空闲。截图是现成的，只在后台读右下角那一小块，不多截图、
不点任何东西，也不让正要点的那一下等。
"""
from __future__ import annotations

import threading
import time

from 工具包.异常记录 import 记录当前异常

间隔秒 = 15.0


def _读(引擎, 小图) -> dict | None:
    from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务

    返回 = 引擎(小图)
    结果 = 返回[0] if isinstance(返回, tuple) else 返回
    try:
        空闲, 总数 = 更新工人状态任务.解析工人计数(结果, 0, None, 取最左=True)
    except ValueError:
        return None
    读到 = {"空闲工人": 空闲, "工人总数": 总数}
    实验室 = 更新工人状态任务.解析实验室计数(结果)
    if 实验室:
        读到["实验室空闲"], 读到["实验室总数"] = 实验室
    return 读到


def _写(上下文, 读到: dict, 拍的时间: float) -> None:
    from 模块 import 多账号隔离

    if 拍的时间 < 多账号隔离.上次切换时间():
        return                       # 换号之前拍的，不能算到新账号头上
    if getattr(上下文, "_还没核对是哪个号", False) is True:
        # 游戏里已经是另一个号，账本还是离开的那个：12/25 主号的「1/6」存进新号（只有 2 个工人）的快照，
        # 换号时一直以为新号工人都在忙，四个小时没去
        return
    库 = 上下文.数据库
    旧 = (getattr(库.获取最新完整状态(), "状态数据", None) or {}).get("工人状态") or {}
    if float(旧.get("更新时间") or 0.0) >= 拍的时间:
        return                       # 主流程刚读过更新的画面
    旧总 = int(旧.get("工人总数") or 0)
    if 旧总 and 读到["工人总数"] < 旧总:
        return                       # 工人只会变多；变少是认错字
    if "实验室空闲" in 读到:
        读到 = {**读到, "实验室时间": 拍的时间}
    elif "实验室空闲" in 旧:             # 这一下没读到：留着上次的，但写明是什么时候读的，别当成刚看到
        读到 = {**读到, "实验室空闲": 旧["实验室空闲"], "实验室总数": 旧.get("实验室总数"),
              "实验室时间": 旧.get("实验室时间", 旧.get("更新时间", 0.0))}
    库.更新状态("工人状态", {**读到, "更新时间": 拍的时间})
    旧闲 = 旧.get("空闲工人")
    if 旧闲 is not None and int(旧闲) != 读到["空闲工人"]:
        上下文.置脚本状态(
            f"右下角工人变成 {读到['空闲工人']}/{读到['工人总数']} 空闲（刚才 {int(旧闲)} 个）")


def 顺手看(上下文, 图像) -> threading.Thread | None:
    """图像是已经确认为主世界主页的 800×600 整屏。没到间隔、OCR 还没载好就什么都不做。"""
    try:
        现在 = time.monotonic()
        引擎 = getattr(上下文, "_共享OCR引擎", None)
        if 引擎 is None or 图像 is None or 现在 - float(getattr(上下文, "_上次顺手看工人", -1e9)) < 间隔秒:
            return None
        线 = getattr(上下文, "_顺手看工人线程", None)
        if 线 is not None and 线.is_alive():
            return None
        from 任务流程.世界跳转.新版界面坐标 import 新版工人计数OCR区域, 锚定

        x1, y1, x2, y2 = 锚定(新版工人计数OCR区域)
        小图, 拍的时间 = 图像[y1:y2, x1:x2].copy(), time.time()
        上下文._上次顺手看工人 = 现在

        def 做():
            try:
                读到 = _读(引擎, 小图)
                if 读到:
                    _写(上下文, 读到, 拍的时间)
            except Exception:
                记录当前异常()

        线 = threading.Thread(target=做, name="顺手看工人", daemon=True)
        上下文._顺手看工人线程 = 线
        线.start()
        return 线
    except Exception:
        记录当前异常()
        return None

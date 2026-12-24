"""隔几小时去「战斗 → 战斗记录」看一次：别人来打我们几次、几星、丢了多少。只看，不点「反击」「回放」。

12/24 23:09 实机：战斗记录收在「战斗」页常规战那张卡左上角的卷轴里，进去就是常规战的防守日志，
旁边是排位战的。一页看得到三行多，往上推着看；看到以前记过的就停。
"""
from __future__ import annotations

import time

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常
from 任务流程.日常 import 日常公共, 面板工具
from 任务流程.世界跳转.新版界面坐标 import 主世界战斗菜单, 锚定
from 模块.检测 import 防守日志
from 模块.学习 import 防守档案, 战斗档案

任务键 = "defense_log"
隔多久, 没成隔多久 = 8 * 3600.0, 2 * 3600.0
最多页 = 8
按钮找区 = (10, 95, 330, 185)
按钮够像 = 0.8                      # 各本数的号、排位开没开都是 1.0，别的画面最高 0.55
橙卡 = (32, 108, 86, 160)            # 可以反击时，按钮整个变橙、图标上烧着火（每帧不一样，认不了图）：看这一块是不是橙的
往上推 = ((400, 500), (400, 210))


def 找按钮(图) -> tuple[int, int] | None:
    """「战斗」页上的卷轴。"""
    左, 上, 右, 下 = 按钮找区
    try:
        模板 = cv2.imdecode(np.fromfile(str(面板工具.图片库 / "主页入口" / "战斗记录.png"), np.uint8), cv2.IMREAD_COLOR)
        _, 分, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(图[上:下, 左:右], 模板, cv2.TM_CCOEFF_NORMED))
    except (OSError, TypeError, cv2.error):
        return None
    if 分 >= 按钮够像:
        return 左 + x + 模板.shape[1] // 2, 上 + y + 模板.shape[0] // 2
    左, 上, 右, 下 = 橙卡
    色 = cv2.cvtColor(图[上:下, 左:右], cv2.COLOR_BGR2HSV)
    橙, 纸 = (色[:, :, 0] >= 8) & (色[:, :, 0] <= 27) & (色[:, :, 1] >= 170) & (色[:, :, 2] >= 215), (色[:, :, 1] <= 60) & (色[:, :, 2] >= 190)
    边 = 橙[:, :12].mean() >= 0.9                  # 左边一条全是橙的，中间有白纸
    return (71, 134) if 边 and 橙.mean() >= 0.5 and 0.04 <= 纸.mean() <= 0.35 else None


def _认字(上下文):
    引擎 = 上下文.获取OCR引擎()

    def 认(块) -> str:
        返回 = 引擎(块)
        们 = (返回[0] if isinstance(返回, tuple) else 返回) or []
        return "".join(str(项[1]) for 项 in sorted(们, key=lambda 项: min(点[0] for 点 in 项[0])))
    return 认


def _选到(上下文, 类: str) -> bool:
    """停在「类 ＋ 防守日志」这一页；页签选中的更亮，点了没换过去就不读，免得把两套布局记混。"""
    for _ in range(3):
        在 = 防守日志.在哪页(面板工具.截图(上下文))
        if 在 == (类, "防守"):
            return True
        面板工具.点击并等待(上下文, 防守日志.页签[类] if 在[0] != 类 else 防守日志.小页签["防守"], 1300)
    return False


def 读一类(上下文, 类: str, 旧们: list[dict]) -> list[dict]:
    """从最近的往回翻，翻到记过的、翻不动了就停。"""
    from 模块 import 账号档案

    if not _选到(上下文, 类):
        return []
    认, 滑动 = _认字(上下文), getattr(getattr(getattr(上下文, "鼠标", None), "_设备", None), "滑动", None)
    号, 本, 读到, 上图 = 战斗档案.当前账号键(), 账号档案.自己几本() or 0, [], None
    for _ in range(最多页):
        停 = getattr(上下文, "停止事件", None)
        if 停 is not None and 停.is_set():
            break
        保活 = getattr(上下文, "保活心跳", None)
        if callable(保活):
            保活("看防守记录")
        图, 现在 = 面板工具.截图(上下文), time.time()
        列表 = cv2.resize(图[112:573, 60:750], (69, 46), interpolation=cv2.INTER_AREA).astype(int)
        if 上图 is not None and float(np.abs(列表 - 上图).mean()) < 2.0:
            break                                    # 推不动，到底了
        上图 = 列表
        行们 = [行 for 顶 in 防守日志.找行(图) if (行 := 防守日志.读一行(图, 顶, 认))]
        这页 = [{"时间": round(现在 - 行.pop("多久前")), "账号": 号, "本": 本, "类": 类, **行} for 行 in 行们]
        读到 += 这页
        if any(防守档案.同一场(项, 有) for 项 in 这页 for 有 in 旧们[-200:]) or not callable(滑动):
            break
        滑动(*往上推, 700)
        上下文.脚本延时(1500)
    return 防守档案.新的(旧们, 读到)


def _记(上下文, 秒: float) -> None:
    日常公共.写入任务记录(上下文.数据库, 任务键, {"下次检查时间": time.time() + 秒})


def 看防守记录(上下文) -> bool:
    """由「每日领取」在主世界主页调用。"""
    from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务

    _记(上下文, 没成隔多久)
    if 上下文.点击(*锚定(主世界战斗菜单), 延时=1200, 是否精确点击=True) is False:
        return False
    try:
        钮 = None
        for _ in range(4):
            if 钮 := 找按钮(面板工具.截图(上下文)):
                break
            上下文.脚本延时(600)
        if 钮 is None:
            上下文.置脚本状态("防守记录：战斗页上没看到战斗记录的按钮，2 小时后再看")
            return False
        面板工具.点击并等待(上下文, 钮, 1800)
        if not 防守日志.是战斗记录(面板工具.读文字(上下文, 面板工具.截图(上下文), 防守日志.标题区域)):
            上下文.置脚本状态("防守记录：战斗记录没打开，2 小时后再看")
            return False
        旧们 = 防守档案.读取()
        新们 = [项 for 类 in 防守日志.页签 for 项 in 读一类(上下文, 类, 旧们)]
        防守档案.存(新们)
        _记(上下文, 隔多久)
        行们 = 防守档案.几行话([*旧们, *新们])
        上下文.置脚本状态(f"防守记录：新看到 {len(新们)} 次被打" if 新们 else "防守记录：没有新的")
        for 行 in 行们 if 新们 else ():
            上下文.置脚本状态("🛡️ " + 行)
        return True
    finally:
        try:
            图 = 面板工具.截图(上下文)
            if 防守日志.是战斗记录(面板工具.读文字(上下文, 图, 防守日志.标题区域)):
                面板工具.点击并等待(上下文, 防守日志.关闭位置, 1000)
            打开进攻页面任务._关闭军队配置页回主页(上下文)
        except Exception:
            记录当前异常()

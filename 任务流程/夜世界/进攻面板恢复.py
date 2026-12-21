"""只处理启动或待命时遗留的夜世界「开始进攻」面板，绝不发起匹配。"""
import time

import cv2
import numpy as np


def _关闭点(图):
    from 任务流程.基础任务框架 import 任务上下文

    if not isinstance(图, np.ndarray) or 图.shape != (600, 800, 3) or 图.dtype != np.uint8:
        return None
    点 = 任务上下文._检测主世界活动弹窗关闭点(图)
    if not 点 or abs(点[0] - 680) > 6 or abs(点[1] - 111) > 6:
        return None
    # 夜世界出击面板右下绿色横条。只验证布局，绝不点击这个区域。
    条 = cv2.cvtColor(图[367:422, 525:663], cv2.COLOR_BGR2HSV)
    if (cv2.inRange(条, (30, 65, 140), (65, 255, 255)) > 0).mean() < 0.55:
        return None
    return 点


def _唯一文字(引擎, 图):
    结果 = 引擎(图)
    项们 = 结果[0] if isinstance(结果, tuple) else 结果
    if not 项们 or len(项们) != 1 or len(项们[0]) < 3 or not float(项们[0][2]) >= 0.85:
        return ""
    return "".join(str(项们[0][1]).split()).rstrip("!！")


def 关闭残留进攻面板(上下文, 图):
    """候选后再强制取两张新帧，关闭后只交还原流程复核，不自行宣布回营。"""
    def 禁止():
        停止 = getattr(上下文, "停止事件", None)
        继续 = getattr(上下文, "继续事件", None)
        return (
            (停止 is not None and 停止.is_set())
            or (继续 is not None and not 继续.is_set())
            or any(getattr(上下文, 键, False) for 键 in ("_战斗中", "_宝石保护已触发", "_内存保护已触发"))
        )

    if 禁止() or _关闭点(图) is None:
        return False
    if time.monotonic() < getattr(上下文, "_夜世界进攻关闭冷却至", 0):
        return False
    上次 = None
    try:
        引擎 = 上下文.获取OCR引擎()
        for i in range(2):
            if i:
                上下文.脚本延时(300)
            if 禁止():
                return False
            帧 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            点 = _关闭点(帧)
            if not 点 or (上次 and max(abs(a - b) for a, b in zip(点, 上次)) > 3):
                return False
            if _唯一文字(引擎, 帧[81:150, 305:502]) not in ("开始进攻", "開始進攻"):
                return False
            if _唯一文字(引擎, 帧[354:439, 509:682]) not in ("立即寻找", "立即尋找"):
                return False
            上次 = 点
    except (TypeError, ValueError, AttributeError, IndexError, cv2.error):
        return False
    if 禁止():
        return False
    上下文._夜世界进攻关闭冷却至 = time.monotonic() + 30
    if not 上下文.点击已确认安全按钮(*点, 延时=500):
        return False
    上下文.置脚本状态("两帧确认夜世界开始进攻面板，已点关闭，等待复核主页")
    return True

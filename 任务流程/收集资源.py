from 工具包.异常记录 import 记录当前异常
import time

import cv2
import numpy as np

from 任务流程.基础任务框架 import 基础任务, 任务上下文
from 模块.画面几何 import 点在主页HUD内, 点在区域内, 锚点区域

# 点击采集器后，CoC 会在底部中央弹出“信息/提速/提速所有同类/升级/收集”
# 建筑操作栏（16:9 校准逻辑坐标，水平居中）。rc186 实机留证
# 20261209_235911：第二个采集器的 YOLO 坐标落在这条操作栏上，点击打开了
# 金矿“升级至17级”确认页。操作栏出现后，同一张旧检测帧里落在该区域的
# 候选一律不再点击。
建筑操作栏区域 = ((180, 395, 620, 525), "下")


def 点在建筑操作栏内(x, y, 边距: int = 6) -> bool:
    区域, 锚 = 建筑操作栏区域
    return 点在区域内(x, y, 锚点区域(区域, 锚), 边距)


def 找采集器气泡(图像, 中心x: int, 中心y: int, 类别名称: str) -> tuple[int, int] | None:
    """rc277：采集器正上方约 23 像素（800×600、最远视距）的收集气泡；白底＋金币/粉色水滴/黑色水滴。

    12/18 实机：YOLO 认的是采集器建筑本身，带气泡的金矿置信度只有 0.54~0.66；点建筑中心会选中
    建筑、弹出操作栏，点气泡则一次收走全部同类、不弹操作栏（11:07 实测 7 个金矿一起收）。
    黑油仓满时气泡是红底，不算。
    """
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return None
    h, w = 图像.shape[:2]
    最佳 = None
    最佳分 = 0.0
    for dy in range(-32, -13, 3):
        for dx in (-4, 0, 4):
            x, y = int(中心x) + dx, int(中心y) + dy
            if not (9 <= x < w - 9 and 9 <= y < h - 9):
                continue
            块 = cv2.cvtColor(图像[y - 9:y + 9, x - 9:x + 9], cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.int16)
            白 = float(((块[:, 1] < 60) & (块[:, 2] > 190)).mean())
            if 白 < 0.12:
                continue
            if 类别名称 == "金矿":
                色 = float(((块[:, 0] >= 15) & (块[:, 0] <= 35) & (块[:, 1] > 120) & (块[:, 2] > 150)).mean())
                门槛 = 0.25
            elif 类别名称 == "圣水采集器":
                色 = float(((块[:, 0] >= 140) & (块[:, 0] <= 172) & (块[:, 1] > 90) & (块[:, 2] > 120)).mean())
                门槛 = 0.20
            else:
                色 = float((块[:, 2] < 70).mean())
                门槛 = 0.20
            if 色 >= 门槛 and 白 + 色 > 最佳分:
                最佳, 最佳分 = (x, y), 白 + 色
    return 最佳


def 全图找气泡(图像, 类别名称: str) -> tuple[int, int] | None:
    """rc385：不靠认建筑，直接找收集气泡（米色方框＋黑边，里面一枚金币或一滴粉色圣水）。

    低级的金矿、收集器长得不一样，YOLO 认不出来：12/24 新号四个气泡挂着，每次都说没有。
    """
    if not isinstance(图像, np.ndarray) or 图像.shape[:2] != (600, 800) or 类别名称 not in ("金矿", "圣水采集器"):
        return None
    色 = cv2.cvtColor(图像, cv2.COLOR_BGR2HSV)
    h, s, v = 色[:, :, 0], 色[:, :, 1], 色[:, :, 2]
    里 = ((h >= 18) & (h <= 32) & (s >= 170) & (v >= 185)) if 类别名称 == "金矿" else ((h >= 142) & (h <= 160) & (s >= 120) & (v >= 170))
    米 = (h >= 20) & (h <= 40) & (s >= 20) & (s <= 85) & (v >= 160)
    黑 = v < 95
    数, _, 统, 心 = cv2.connectedComponentsWithStats(里.astype(np.uint8))
    for 序 in range(1, 数):
        x, y, 宽, 高, 积 = (int(值) for 值 in 统[序])
        if not (8 <= 宽 <= 18 and 11 <= 高 <= 24 and 积 >= 0.5 * 宽 * 高) or x < 8 or y < 8 or x + 宽 > 790 or y + 高 > 590:
            continue
        cx, cy = int(round(心[序][0])), int(round(心[序][1]))
        # 图案外一圈是米色，再往外左、右、上三边是黑框
        左列, 右列 = 米[y:y + 高, x - 3:x - 1], 米[y:y + 高, x + 宽 + 1:x + 宽 + 3]
        if min(float(左列.mean()), float(右列.mean())) < 0.3:
            continue
        边 = [max(float(黑[y:y + 高, 列].mean()) for 列 in range(x - 9, x - 2)),
             max(float(黑[y:y + 高, 列].mean()) for 列 in range(x + 宽 + 2, min(799, x + 宽 + 9))),
             max(float(黑[行, x:x + 宽].mean()) for 行 in range(y - 7, y))]
        # 操作栏上价格旁边也有一样的小图标，那一块不找
        if sorted(边)[1] >= 0.5 and not 点在主页HUD内(cx, cy) and not (150 <= cx <= 650 and cy >= 480):
            return cx, cy
    return None


class 收集资源任务(基础任务):

    # 当前 YOLO 权重支持金矿/圣水采集器，同时兼容暗黑重油钻井类别标签。
    # 每类每轮最多点击一处，因此点击次数天然不超过类别数。
    采集器类别列表 = ("金矿", "圣水采集器", "暗黑重油钻井")
    # 点击阶段预算从第一次点击开始计时：拉远视距和首次截图检测在高负载
    # 下可能就要几十秒，不能让它们吃掉点击预算导致一处都收不到。整机负载
    # 高时单次点击（含护栏截图与页面识别）可超过 10 秒；超过预算就结束本轮。
    点击阶段预算秒 = 45.0
    # 整轮（含拉远、截图、检测）的安全上限，保证任何情况下都有界。
    整轮安全上限秒 = 120.0
    心跳续期秒 = 60.0

    def __init__(self, 上下文: '任务上下文'):
        super().__init__(上下文)

    def _已停止(self) -> bool:
        停止事件 = getattr(self.上下文, "停止事件", None)
        try:
            return bool(停止事件 is not None and 停止事件.is_set())
        except Exception:
            记录当前异常()
            return False

    def _保活(self, 说明: str) -> None:
        """每次迭代由任务线程自己续期；线程真正卡在截图/OCR/ADB 时不会续期。"""
        保活 = getattr(self.上下文, "保活心跳", None)
        if not callable(保活):
            return
        try:
            保活(说明, 超时秒=self.心跳续期秒)
        except TypeError:
            保活(说明)
        except Exception:
            记录当前异常()

    def _本轮类别顺序(self) -> tuple:
        """每轮轮换类别起点。

        第一次点击会弹出底部建筑操作栏，之后同一检测帧里落在操作栏上的
        候选都要跳过。固定顺序时，若某类采集器全部位于操作栏区域，它就
        永远排在金矿之后被跳过；轮换起点保证每一类都会轮到排第一、在
        操作栏出现之前被点击。
        """
        类别 = tuple(self.采集器类别列表)
        try:
            轮次 = int(getattr(self.上下文, "_资源收集轮次", 0) or 0)
        except (TypeError, ValueError):
            轮次 = 0
        try:
            self.上下文._资源收集轮次 = 轮次 + 1
        except Exception:
            记录当前异常()
        起点 = 轮次 % len(类别)
        return 类别[起点:] + 类别[:起点]

    def _收起操作栏(self) -> bool:
        """点外围空白地形收起底部建筑操作栏；找不到纯地形就不点。"""
        上下文 = self.上下文
        找空白 = getattr(上下文, "查找外围地形空白点", None)
        安全点 = getattr(上下文, "点击已确认安全按钮", None)
        if not (callable(找空白) and callable(安全点)):
            return False
        try:
            空白 = 找空白(上下文.op.获取屏幕图像cv(0, 0, 800, 600))
            if 空白 is None:
                return False
            安全点(int(空白[0]), int(空白[1]))
            上下文.脚本延时(400)
            return True
        except Exception:
            记录当前异常()
            return False

    def 执行(self) -> bool:
        上下文 = self.上下文
        开始时间 = time.monotonic()
        self._保活("资源收集：拉远视距")
        上下文.游戏内拉远视距(次数=5)
        上下文.脚本延时(200)

        self._保活("资源收集：截图检测采集器")
        屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        检测结果 = self.检测器.检测(屏幕图像)

        已点击次数 = 0
        操作栏开着 = False
        已收集类别: list[str] = []
        未检出类别: list[str] = []
        首次点击时间 = None
        for 类别名称 in self._本轮类别顺序():
            if self._已停止():
                return True
            现在 = time.monotonic()
            整轮已用秒 = 现在 - 开始时间
            点击已用秒 = 0.0 if 首次点击时间 is None else 现在 - 首次点击时间
            if (
                点击已用秒 > self.点击阶段预算秒
                or 整轮已用秒 > self.整轮安全上限秒
            ):
                上下文.置脚本状态(
                    f"资源收集：本轮点击阶段已用时{点击已用秒:.0f}秒"
                    f"（整轮{整轮已用秒:.0f}秒）超过预算，剩余采集器留到下一轮"
                )
                break
            self._保活(f"资源收集：检查{类别名称}")
            候选列表 = [
                x for x in (检测结果 or [])
                if x.get('类别名称') == 类别名称 and float(x.get('置信度', 0.0) or 0.0) > 0.7
            ]
            目标坐标 = None
            点气泡 = False
            # rc277：先找气泡（带气泡的采集器 YOLO 分数偏低，门槛放到 0.45）；点气泡不选中建筑
            for 候选 in sorted(
                (x for x in (检测结果 or [])
                 if x.get('类别名称') == 类别名称 and float(x.get('置信度', 0.0) or 0.0) > 0.45),
                key=lambda x: -float(x.get('置信度', 0.0) or 0.0),
            ):
                坐标 = 候选["裁剪坐标"]
                中心x = (int(坐标[0]) + int(坐标[2])) // 2
                中心y = (int(坐标[1]) + int(坐标[3])) // 2
                气泡 = 找采集器气泡(屏幕图像, 中心x, 中心y, 类别名称)
                if 气泡 is None or 点在主页HUD内(*气泡):
                    continue
                if 操作栏开着 and 点在建筑操作栏内(*气泡):
                    continue
                目标坐标 = 气泡
                点气泡 = True
                break
            if 目标坐标 is None and (气泡 := 全图找气泡(屏幕图像, 类别名称)) and not (操作栏开着 and 点在建筑操作栏内(*气泡)):
                目标坐标, 点气泡 = 气泡, True
            for 候选 in ([] if 目标坐标 is not None else 候选列表):
                坐标 = 候选["裁剪坐标"]
                中心x = (int(坐标[0]) + int(坐标[2])) // 2
                中心y = (int(坐标[1]) + int(坐标[3])) // 2
                if 点在主页HUD内(中心x, 中心y):
                    上下文.置脚本状态(
                        f"资源收集：跳过位于主页HUD禁区内的 {类别名称}（{中心x},{中心y}）"
                    )
                    continue
                if 操作栏开着 and 点在建筑操作栏内(中心x, 中心y):
                    # rc275：16 本号的金矿都在画面下方，正好压在操作栏位置，以前整轮都被跳过
                    # （12/18 10:48 主页 7 个金矿都冒着气泡）。先点外围空地收起操作栏再点。
                    if self._收起操作栏():
                        操作栏开着 = False
                        上下文.置脚本状态(
                            f"资源收集：{类别名称}（{中心x},{中心y}）在建筑操作栏位置，已先点空地收起操作栏"
                        )
                    else:
                        上下文.置脚本状态(
                            f"资源收集：跳过 {类别名称}（{中心x},{中心y}）——上一次点击已弹出"
                            "建筑操作栏，该位置会误点升级/提速按钮"
                        )
                        continue
                目标坐标 = (中心x, 中心y)
                break
            if 目标坐标 is None:
                未检出类别.append(类别名称)
                continue

            中心x, 中心y = 目标坐标
            上下文.置脚本状态(
                f"资源收集：检测到 {类别名称}{'气泡' if 点气泡 else ''}（{中心x},{中心y}）, 开始收集！"
            )
            if 上下文.点击(中心x, 中心y, 1000) is False:
                if self._已停止():
                    return True
                上下文.页面恢复失败 = True
                上下文.置脚本状态(
                    f"资源收集：{类别名称}点击被安全层拒绝，停止继续收集"
                )
                try:
                    上下文._最近资源收集结果 = {
                        "状态": "失败",
                        "原因": f"{类别名称}点击被安全层拒绝",
                        "已点击次数": 已点击次数,
                        "已收集类别": list(已收集类别),
                        "未检出类别": list(未检出类别),
                    }
                except Exception:
                    记录当前异常()
                return False
            已点击次数 += 1
            if not 点气泡:
                操作栏开着 = True
            已收集类别.append(类别名称)
            if 首次点击时间 is None:
                首次点击时间 = time.monotonic()
        if 已点击次数:
            # 点完采集器后若留下底部建筑操作栏，安全点击外围空白地形取消选中，
            # 防止遮挡后续工人/研究或障碍物识别。
            try:
                找空白 = getattr(上下文, "查找外围地形空白点", None)
                安全点 = getattr(上下文, "点击已确认安全按钮", None)
                if callable(找空白) and callable(安全点):
                    空白 = 找空白(上下文.op.获取屏幕图像cv(0, 0, 800, 600))
                    if 空白 is not None:
                        上下文.置脚本状态(f"资源收集：点空地（{int(空白[0])},{int(空白[1])}）取消选中")
                        安全点(int(空白[0]), int(空白[1]))
                        上下文.脚本延时(300)
            except Exception:
                记录当前异常()
            # 真实日志本身就是心跳：后续断线复核、英雄面板收尾和资源 OCR
            # 在高负载下合计可能超过 40 秒，从这里重新起算超时窗口。
            上下文.置脚本状态(
                f"资源收集完成：本轮点击{已点击次数}处采集器，"
                f"用时{time.monotonic() - 开始时间:.0f}秒"
            )
        try:
            上下文._最近资源收集结果 = {
                "状态": "成功" if 已点击次数 else "无采集器气泡",
                "原因": (
                    f"已收集 {'、'.join(已收集类别)}"
                    if 已点击次数
                    else "当前画面未检出可点击的金矿/圣水/黑油采集器气泡"
                ),
                "已点击次数": 已点击次数,
                "已收集类别": list(已收集类别),
                "未检出类别": list(未检出类别),
                "耗时秒": round(time.monotonic() - 开始时间, 1),
            }
        except Exception:
            记录当前异常()
        return True

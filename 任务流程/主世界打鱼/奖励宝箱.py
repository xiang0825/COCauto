"""胜利之星奖励宝箱：回营后出现的敲宝箱页面。

实机流程（2026-11-24 rc135 截图校准）：
1. 点“回营”后出现宝箱页：宝箱在画面中央，下方一条深色底栏里有 4 根黄色擀面杖
   （用户说的“类似锤子”）；右下角有“跳過”。
2. 每敲一下宝箱，最左边一根黄色变暗。用户规则：黄色减少到 3 根 → 再敲 3 次 →
   等 3 秒 → 再点一次 → 确认回到主世界。
3. 宝箱打开后是奖励页（例如“4倍戰鬥糕點 / 物品已運送到臨時倉庫”），点中间没反应，
   “再点一次”要点下方绿色“繼續”按钮。

识别不到宝箱页、敲了没变化、找不到“繼續”或最后没回主世界时返回 False，
调用方照旧按原流程等待/待命。每一步都存截图到 ``数据集/奖励宝箱``。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

宝箱点击点 = (390, 300)                 # 800×600 画面中央的宝箱
擀面杖区域 = (318, 478, 478, 530)        # 左, 上, 右, 下
擀面杖槽位x = (17, 52, 88, 123)          # 区域内 4 根擀面杖的左边界
槽位容差 = 6
底栏最大平均亮度 = 95                     # 底栏是深色半透明条
目标根数 = 3
最多敲击次数 = 8
一场最多几个 = 4                          # 胜利之星、活动的会接连掉；敲不掉的也不能一直敲
敲击间隔毫秒 = 600
开箱等待毫秒 = 3000
继续按钮文字 = ("繼續", "继续")
继续按钮区域 = (280, 460, 520, 570)       # 800×600 下奖励页底部居中绿色“繼續”按钮范围（实测约 327..458, 487..543）
继续按钮等待秒 = 10.0
回主世界等待秒 = 15.0
from 工具包.商店安全词 import (
    _规范文本 as _规范危险文本,
    匹配领奖页危险词,
    领奖页商店危险词_规范,
)

危险文字 = tuple(dict.fromkeys((
    "寶石", "宝石", "購買", "购买", "商店", "立即完成",
    "充值", "儲值", "特惠", "禮包", "礼包",
    "gem", "gems", "shop", "buy", "store",
) + 领奖页商店危险词_规范))


def _数还亮着的(区域, 遮罩) -> int | None:
    """四个槽位里还亮着几个；大小、位置对不上就不是宝箱页。"""
    轮廓, _ = cv2.findContours(遮罩, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    命中槽位 = set()
    for 项 in 轮廓:
        if cv2.contourArea(项) < 25:
            continue
        x, _y, 宽, 高 = cv2.boundingRect(项)
        if not (12 <= 宽 <= 22 and 16 <= 高 <= 26):
            return None
        槽 = next((i for i, 槽x in enumerate(擀面杖槽位x) if abs(x - 槽x) <= 槽位容差), None)
        if 槽 is None:
            return None
        命中槽位.add(槽)
    # 暗下去的总是左边的：剩下的必须是连续的右侧槽位
    return len(命中槽位) if 命中槽位 and 命中槽位 == set(range(4 - len(命中槽位), 4)) else None


def _数锤子(区域, 色) -> int | None:
    """战令送的宝箱用的是白锤子（12/24 19:41 不认得，主号干等十分钟）：白锤头＋下面一截橙木柄，槽位跟擀面杖一样。"""
    几把 = _数还亮着的(区域, cv2.inRange(色, np.array([0, 0, 190], np.uint8), np.array([179, 70, 255], np.uint8)))
    if 几把 is None:
        return None
    柄 = cv2.inRange(色, np.array([5, 110, 110], np.uint8), np.array([17, 255, 255], np.uint8))
    return 几把 if all(int((柄[20:44, max(0, 槽x - 7):槽x + 12] > 0).sum()) >= 30 for 槽x in 擀面杖槽位x[4 - 几把:]) else None


def 识别宝箱页(图像) -> int | None:
    """是宝箱页时返回还剩几下可以敲（黄色擀面杖或白锤子，1–4），否则 None。"""
    看 = _看宝箱(图像)
    return None if 看 is None else 看[0]


def 是白锤子宝箱(图像) -> bool:
    看 = _看宝箱(图像)
    return 看 is not None and 看[1]


def _看宝箱(图像) -> tuple[int, bool] | None:
    """（还能敲几下，是不是白锤子）。白锤子是战令、活动送的，不算今天的胜利之星。"""
    try:
        if 图像 is None or not hasattr(图像, "shape") or 图像.ndim != 3 or 图像.shape[2] < 3:
            return None
        if 图像.size == 0 or 图像.shape[0] < 300 or 图像.shape[1] < 400:
            return None
        if 图像.shape[1] != 800 or 图像.shape[0] != 600:
            图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
        左, 上, 右, 下 = 擀面杖区域
        区域 = 图像[上:下, 左:右]
        if 区域.size == 0 or float(区域.mean()) > 底栏最大平均亮度:
            return None
        色 = cv2.cvtColor(区域, cv2.COLOR_BGR2HSV)
        黄 = cv2.inRange(色, np.array([18, 120, 150], np.uint8), np.array([35, 255, 255], np.uint8))
        for 几下, 白锤 in ((_数还亮着的(区域, 黄), False), (_数锤子(区域, 色), True)):
            if 几下 is not None:
                return 几下, 白锤
        return None
    except (cv2.error, TypeError, AttributeError, IndexError, ValueError):
        return None


奖励宝箱截图上限 = 80


def _保存截图(图像, 步骤: str, *, 目录=None, 最大留图数: int = 奖励宝箱截图上限) -> bool:
    """保存奖励宝箱现场图；达到数量上限后停写新图，绝不删除已有历史图。"""
    try:
        from pathlib import Path
        from 工具包.运行路径 import 解析数据子路径

        目标目录 = Path(目录) if 目录 else 解析数据子路径("数据集", "奖励宝箱")
        目标目录.mkdir(parents=True, exist_ok=True)
        上限 = max(1, int(最大留图数))
        if sum(1 for _ in 目标目录.glob("*.png")) >= 上限:
            return False
        成功, 数据 = cv2.imencode(".png", 图像)
        if 成功:
            (目标目录 / f"{int(time.time() * 1000)}_{步骤}.png").write_bytes(数据.tobytes())
            return True
        return False
    except Exception:
        记录当前异常()
        return False


def _OCR(上下文, 图像) -> list:
    try:
        返回 = 上下文.获取OCR引擎()(图像, use_cls=False)
    except TypeError:
        返回 = 上下文.获取OCR引擎()(图像)
    except Exception:
        记录当前异常()
        return []
    结果 = 返回[0] if isinstance(返回, tuple) else 返回
    return [项 for 项 in (结果 or []) if isinstance(项, (list, tuple)) and len(项) >= 2]


def _停止已置位(上下文) -> bool:
    事件 = getattr(上下文, "停止事件", None)
    is_set = getattr(事件, "is_set", None)
    return bool(callable(is_set) and is_set())


def _规范逻辑画布(图像):
    """将有效彩色截图规范到 800×600 逻辑画布，无效图像返回 None。"""
    if (
        not isinstance(图像, np.ndarray)
        or 图像.ndim != 3
        or 图像.shape[2] < 3
        or 图像.size == 0
    ):
        return None
    if 图像.shape[1] != 800 or 图像.shape[0] != 600:
        return cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
    return 图像


def _解析继续按钮框中心(框) -> tuple[int, int] | None:
    """解析 OCR 框中心并严格校验其落在 800×600 奖励页底部居中按钮区域内。"""
    try:
        点 = np.asarray(框, dtype=float)
    except (TypeError, ValueError):
        return None
    if 点.ndim == 2 and 点.shape[0] >= 4 and 点.shape[1] >= 2:
        xs = 点[:, 0]
        ys = 点[:, 1]
    elif 点.ndim == 1 and 点.shape[0] == 4:
        xs = np.array([点[0], 点[2]], dtype=float)
        ys = np.array([点[1], 点[3]], dtype=float)
    else:
        return None
    if not (np.all(np.isfinite(xs)) and np.all(np.isfinite(ys))):
        return None
    x_min, x_max = float(xs.min()), float(xs.max())
    y_min, y_max = float(ys.min()), float(ys.max())
    if x_max <= x_min or y_max <= y_min:
        return None
    中心x = float(xs.mean())
    中心y = float(ys.mean())
    左, 上, 右, 下 = 继续按钮区域
    if not (左 <= 中心x <= 右 and 上 <= 中心y <= 下):
        return None
    if (x_max - x_min) > (右 - 左) or (y_max - y_min) > (下 - 上):
        return None
    return int(中心x), int(中心y)


def 定位继续按钮(OCR结果) -> tuple[int, int] | None:
    """在奖励页 OCR 结果里找底部居中“繼續”按钮中心；越界、解析失败或有危险字样时返回 None。"""
    有效项 = [
        项 for 项 in (OCR结果 or [])
        if isinstance(项, (list, tuple)) and len(项) >= 2
    ]
    if any(
        any(字 in _规范危险文本(项[1]) for 字 in 危险文字)
        or 匹配领奖页危险词(项[1]) is not None
        for 项 in 有效项
    ):
        return None
    for 项 in 有效项:
        if any(字 in str(项[1]) for 字 in 继续按钮文字):
            中心 = _解析继续按钮框中心(项[0])
            if 中心 is not None:
                return 中心
    return None


def _确认是奖励领奖页(上下文, 图像) -> tuple[bool, tuple[int, int] | None, str]:
    """显式确认当前画面为宝箱领奖页，未确认时严禁 OCR 回退点击。"""
    画布 = _规范逻辑画布(图像)
    if 画布 is None:
        return False, None, "无效截图"
    if (
        getattr(上下文, "_战斗中", False)
        or getattr(上下文, "_内存保护已触发", False)
        or getattr(上下文, "_宝石保护已触发", False)
    ):
        return False, None, "运行保护状态禁止点击"

    识别器 = None
    获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
    if callable(获取识别器):
        try:
            识别器 = 获取识别器()
        except Exception:
            记录当前异常()
            识别器 = None
    if 识别器 is None:
        from 模块.检测.页面识别器 import 页面识别器
        识别器 = 页面识别器(None)

    识别方法 = getattr(识别器, "识别", None)
    if callable(识别方法):
        try:
            结果 = 识别方法(画布, 战斗中=False)
        except Exception as 异常:
            记录当前异常()
            return False, None, f"页面识别异常:{异常}"
        页面名 = str(getattr(结果, "页面", "") or "")
        if 页面名 != "宝箱领奖页":
            return False, None, f"当前画面为{页面名 or '未知'}，非宝箱领奖页"

    定位按钮 = getattr(识别器, "定位宝箱领奖继续按钮", None)
    绿色按钮点 = None
    if callable(定位按钮):
        try:
            候选点 = 定位按钮(画布)
        except Exception as 异常:
            记录当前异常()
            return False, None, f"继续按钮视觉校验异常:{异常}"
        if 候选点 is None:
            return False, None, "未确认底部居中绿色继续按钮"
        if isinstance(候选点, (tuple, list)) and len(候选点) >= 2:
            绿色按钮点 = (int(候选点[0]), int(候选点[1]))

    if not callable(识别方法) and 绿色按钮点 is None:
        return False, None, "缺少奖励领奖页识别证据"
    return True, 绿色按钮点, "已确认宝箱领奖页"


def _记一次开箱(上下文) -> None:
    """主世界星级奖励日常任务按此计数判断今日已领。"""
    try:
        上下文._主世界胜利之星宝箱次数 = int(
            getattr(上下文, "_主世界胜利之星宝箱次数", 0) or 0
        ) + 1
    except Exception:
        记录当前异常()


def 开启奖励宝箱(上下文, 等待出现秒: float = 0.0, *, 胜利之星: bool = True) -> bool:
    """敲开宝箱。``等待出现秒`` > 0 时先等宝箱页出现（领取奖励后有一段过场）。战令、活动送的不算今天的胜利之星。"""
    置状态 = getattr(上下文, "置脚本状态", lambda *_a, **_k: None)
    if _停止已置位(上下文):
        置状态("奖励宝箱：收到停止请求，取消开箱")
        return False
    if getattr(上下文, "_正在开启奖励宝箱", False):
        return False

    def 截图():
        try:
            return 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            return 上下文.op.获取屏幕图像cv(0, 0, 800, 600)

    def 敲() -> bool:
        if _停止已置位(上下文):
            return False
        return bool(上下文.点击已确认安全按钮(*宝箱点击点, 延时=敲击间隔毫秒))

    上下文._正在开启奖励宝箱 = True
    try:
        截止 = time.time() + max(0.0, 等待出现秒)
        图像 = None
        根数 = None
        while True:
            if _停止已置位(上下文):
                return False
            图像 = 截图()
            if _停止已置位(上下文):
                return False
            看 = _看宝箱(图像)
            根数 = None if 看 is None else 看[0]
            if 看 is not None and 看[1]:            # 从哪个入口进来都一样：白锤子的不是胜利之星宝箱
                胜利之星 = False
            if 根数 is not None or time.time() >= 截止:
                break
            上下文.脚本延时(500)
        if _停止已置位(上下文) or 根数 is None:
            return False
        _保存截图(图像, f"宝箱页_{根数}根")
        置状态(f"奖励宝箱：识别到宝箱页，还能敲 {根数} 下，开始敲宝箱")

        # 1. 敲到黄色擀面杖剩 3 根
        次数 = 0
        while 根数 is not None and 根数 > 目标根数:
            if _停止已置位(上下文):
                return False
            if 次数 >= 最多敲击次数:
                置状态(f"奖励宝箱：敲了 {次数} 次擀面杖仍是 {根数} 根，停止")
                return False
            if not 敲():
                return False
            if _停止已置位(上下文):
                return False
            次数 += 1
            图像 = 截图()
            if _停止已置位(上下文):
                return False
            新根数 = 识别宝箱页(图像)
            _保存截图(图像, f"敲{次数}后_{新根数}根")
            根数 = 新根数
        if _停止已置位(上下文):
            return False
        置状态(f"奖励宝箱：擀面杖剩 {根数 if 根数 is not None else '?'} 根，继续敲 3 次后等待 3 秒")

        # 2. 再敲 3 次 → 等 3 秒
        for _ in range(3):
            if _停止已置位(上下文) or not 敲():
                return False
        if _停止已置位(上下文):
            return False
        上下文.脚本延时(开箱等待毫秒)
        if _停止已置位(上下文):
            return False

        # 3. 再点一次：奖励页的“繼續”按钮（优先衔接上下文.清理宝箱领奖页，支持多张领奖页）
        清理领奖 = getattr(上下文, "清理宝箱领奖页", None)
        已通过清理领奖收起 = False
        已确认奖励页 = False
        未确认原因 = "未确认宝箱领奖页"
        截止 = time.time() + 继续按钮等待秒
        按钮 = None
        图像 = None
        while time.time() < 截止:
            if _停止已置位(上下文):
                return False
            原始图像 = 截图()
            if _停止已置位(上下文):
                return False
            图像 = _规范逻辑画布(原始图像)
            if 图像 is None:
                未确认原因 = "无效截图"
                上下文.脚本延时(800)
                continue
            if callable(清理领奖) and not getattr(上下文, "_宝石保护已触发", False):
                原页面恢复失败 = bool(getattr(上下文, "页面恢复失败", False))
                if 原页面恢复失败:
                    上下文.页面恢复失败 = False
                try:
                    if 清理领奖(图像):
                        已通过清理领奖收起 = True
                        break
                except Exception as 异常:
                    if 原页面恢复失败:
                        上下文.页面恢复失败 = True
                    置状态(f"奖励宝箱：宝箱领奖页安全清理异常，停止后续点击：{异常}")
                    return False
                新页面恢复失败 = bool(getattr(上下文, "页面恢复失败", False))
                if 原页面恢复失败 and not 新页面恢复失败:
                    上下文.页面恢复失败 = True
                if (
                    _停止已置位(上下文)
                    or 新页面恢复失败
                    or getattr(上下文, "_宝石保护已触发", False)
                ):
                    _保存截图(图像, "奖励页安全拦截")
                    return False

            是领奖页, 绿色按钮点, 未确认原因 = _确认是奖励领奖页(上下文, 图像)
            if _停止已置位(上下文):
                return False
            if 是领奖页:
                宝石检测 = getattr(上下文, "_存在中央宝石危险模板", None)
                if callable(宝石检测):
                    宝石命中, 命中说明 = 宝石检测(图像)
                    if 宝石命中:
                        置状态(f"奖励宝箱：奖励页命中中央宝石危险模板（{命中说明}），禁止点击")
                        _保存截图(图像, "奖励页宝石拦截")
                        return False
                OCR结果 = _OCR(上下文, 图像)
                if _停止已置位(上下文):
                    return False
                候选按钮 = 定位继续按钮(OCR结果)
                if (
                    候选按钮 is not None
                    and 绿色按钮点 is not None
                    and (
                        abs(候选按钮[0] - 绿色按钮点[0]) > 80
                        or abs(候选按钮[1] - 绿色按钮点[1]) > 45
                    )
                ):
                    候选按钮 = None
                    未确认原因 = "繼續OCR坐标与奖励页绿色按钮位置不一致"
                if 候选按钮 is None:
                    if 未确认原因 == "已确认宝箱领奖页":
                        未确认原因 = "未定位到底部居中有效繼續OCR按钮"
                else:
                    按钮 = 候选按钮
                    已确认奖励页 = True
                    break
            if _停止已置位(上下文):
                return False
            上下文.脚本延时(800)
        if _停止已置位(上下文):
            return False
        if 图像 is not None:
            _保存截图(图像, "奖励页")
        if not 已通过清理领奖收起:
            if not 已确认奖励页 or 按钮 is None:
                置状态(f"奖励宝箱：未执行繼續点击（{未确认原因}），交给原流程处理")
                return False
            if _停止已置位(上下文):
                return False
            if not 上下文.点击已确认安全按钮(*按钮, 延时=800):
                return False
            if _停止已置位(上下文):
                return False

        if 已通过清理领奖收起:
            最近页 = str(getattr(getattr(上下文, "_最近点击页面结果", None), "页面", "") or "")
            if 最近页 == "主世界主页":
                置状态("奖励宝箱：已开箱、收起全部奖励页并确认回到主世界")
                if 胜利之星:
                    _记一次开箱(上下文)
                return True
            if 最近页 in {"断线弹窗", "系统维护", "选择卡片弹窗", "升级详情弹窗", "圣水车弹窗", "战斗星级奖励", "多按钮弹窗"}:
                置状态(f"奖励宝箱：领奖页已收起，后续页面为{最近页}，交给主流程处理")
                return False

        # 4. 确认回到主世界（兼容多张连续宝箱领奖页）
        截止 = time.time() + 回主世界等待秒
        while time.time() < 截止:
            if _停止已置位(上下文):
                return False
            上下文.脚本延时(1000)
            if _停止已置位(上下文):
                return False
            识别 = getattr(上下文, "识别点击画面", None)
            try:
                结果 = 识别(强制=True) if callable(识别) else None
            except Exception:
                记录当前异常()
                结果 = None
            if _停止已置位(上下文):
                return False
            页面名 = getattr(结果, "页面", "")
            if 页面名 == "主世界主页":
                置状态("奖励宝箱：已开箱、点击繼續并确认回到主世界")
                if 胜利之星:
                    _记一次开箱(上下文)
                return True
            if (
                页面名 == "宝箱领奖页"
                and callable(清理领奖)
                and not getattr(上下文, "_宝石保护已触发", False)
            ):
                try:
                    if 清理领奖():
                        最近页 = str(getattr(getattr(上下文, "_最近点击页面结果", None), "页面", "") or "")
                        if 最近页 == "主世界主页":
                            置状态("奖励宝箱：已开箱、连续收起领奖页并确认回到主世界")
                            if 胜利之星:
                                _记一次开箱(上下文)
                            return True
                    else:
                        _保存截图(截图(), "连续领奖页未收起")
                        return False
                except Exception as 异常:
                    置状态(f"奖励宝箱：连续领奖页安全清理异常：{异常}")
                    return False
        if _停止已置位(上下文):
            return False
        _保存截图(截图(), "未回主世界")
        置状态("奖励宝箱：点击繼續后未确认回到主世界，交给原流程继续处理")
        return False
    finally:
        上下文._正在开启奖励宝箱 = False


# ---------------------------------------------------------------- 活动奖励里的宝箱
活动宝箱点击点 = (394, 285)


宝箱石台区域 = (268, 468, 530, 548)


@lru_cache(maxsize=1)
def _宝箱石台模板():
    文件 = Path(__file__).resolve().parents[2] / "img" / "奖励宝箱" / "宝箱石台.png"
    return cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_COLOR) if 文件.exists() else None


def 是点击宝箱页(图像) -> bool:
    """活动奖励开出的宝箱（12/18 17:35、18:42 铸造活动实机）：没有擀面杖，点一下就开。

    认宝箱下面那块石台：两次都 ≥0.998，正在打开时 0.81，别的画面 ≤0.30。不靠「点击！」「跳过」——
    「跳过」要过一会儿才出现，「点击！」会一闪一闪，读不到就又停在这里。
    """
    模板 = _宝箱石台模板()
    if 模板 is None or not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return False
    图像 = _规范逻辑画布(图像)
    左, 上, 右, 下 = 宝箱石台区域
    块 = 图像[上 - 4:下 + 4, 左 - 4:右 + 4]
    return float(cv2.matchTemplate(块, 模板, cv2.TM_CCOEFF_NORMED).max()) >= 0.90


def 收下活动宝箱(上下文, 最多空读: int = 6, 最长秒: float = 40.0) -> bool:
    """铸造活动、战令奖励里的免费宝箱：点开 → 一张张点「继续」收下。收到东西返回 True。

    以前不认识这一页，领完奖励就停在宝箱前面，整个挂机进安全待命等人
    （12/18 17:36~17:43）。``最多空读``：连续几次没看到宝箱/奖励页就放手。
    """
    if _停止已置位(上下文) or getattr(上下文, "_正在开启奖励宝箱", False):
        return False
    置状态 = getattr(上下文, "置脚本状态", lambda *_a, **_k: None)
    上下文._正在开启奖励宝箱 = True
    收了 = 开了 = 空读 = 敲了 = 0
    截止 = time.time() + 最长秒
    try:
        while time.time() < 截止 and not _停止已置位(上下文):
            try:
                图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            图像 = _规范逻辑画布(图像)
            if 图像 is None:
                break
            点 = None
            if _确认是奖励领奖页(上下文, 图像)[0]:
                点 = 定位继续按钮(_OCR(上下文, 图像))
                if 点 is not None:
                    收了 += 1
            elif 敲了 < 最多敲击次数 * 2 and 识别宝箱页(图像) is not None:
                # 要敲四下的那种（白锤子）。一下一下敲，开出来的奖励照这里的「继续」收；收完是回到活动页，
                # 不能用 开启奖励宝箱（它一定要回到主世界主页才算完，见不到就把后面的事全停了）。
                点 = 宝箱点击点
                敲了 += 1
                if 敲了 == 1:
                    置状态("奖励里送了要敲的宝箱，敲开收下（免费）")
            elif 开了 < 6 and 是点击宝箱页(图像):
                点 = 活动宝箱点击点
                开了 += 1
                if 开了 == 1:
                    置状态("活动奖励开出宝箱，点开收下（免费）")
            if 点 is None:
                空读 += 1
                if 空读 >= (min(2, 最多空读) if 收了 else max(最多空读, 9) if 敲了 else 最多空读):      # 敲完要演三四秒才开
                    break
                上下文.脚本延时(700)
                continue
            空读 = 0
            if 上下文.点击已确认安全按钮(*点, 延时=1200) is False:
                break
    finally:
        上下文._正在开启奖励宝箱 = False
    if 收了:
        置状态(f"活动宝箱：收下了 {收了} 样奖励")
    return 收了 > 0

"""主世界与夜世界刷墙共用的建造菜单公共 Mixin 及满墙 24h 记忆工具。

统一维护以下易漂移逻辑，避免主/夜两套刷墙代码各自复制产生分叉：
- 建造菜单截图刷新、ROI 裁剪、滚动惯性静止等待与帧差稳定性复核；
- 高清原始截图优先 OCR 及坐标换算回 800×600 逻辑画布；
- 建造菜单打开确认、右上角关闭 X 定位与带护栏关闭（失败走安全 ESC）；
- 共享危险词校验（含繁简规范化与右侧常驻“商店”HUD 排除）；
- 满墙 24 小时记忆的写入、有效期校验（资源/配置变化或超 24h 自动恢复）与清除。
"""

from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import re
import time
from typing import Any, Callable

import cv2
import numpy as np

from 任务流程.建筑升级.升级安全识别 import (
    _危险词_规范,
    _规范文本,
    匹配商店付费危险词,
    商店付费危险词_规范,
)

满墙记忆默认有效时长秒 = 24 * 3600.0


def 构造满墙记忆(
    *,
    原因: str = "建造菜单中未找到可升级城墙",
    大厅等级: Any = None,
    配置指纹: Any = None,
    资源上限指纹: Any = None,
    当前时间: float | None = None,
) -> dict[str, Any]:
    """生成写入运行时状态的满墙记忆快照。"""
    时间戳 = float(time.time() if 当前时间 is None else 当前时间)
    return {
        "无墙可升": True,
        "记录时间": 时间戳,
        "大厅等级": 大厅等级,
        "配置指纹": 配置指纹,
        "资源上限指纹": 资源上限指纹,
        "原因": str(原因 or "建造菜单中未找到可升级城墙"),
    }


def 满墙记忆是否有效(
    记忆: Any,
    *,
    大厅等级: Any = None,
    配置指纹: Any = None,
    资源上限指纹: Any = None,
    有效时长秒: float = 满墙记忆默认有效时长秒,
    当前时间: float | None = None,
) -> tuple[bool, str]:
    """判断满墙记忆是否仍在有效期内；超 24h 或大厅等级/配置/资源上限变化时自动失效。

    返回 ``(是否有效, 原因说明)``。
    """
    if not isinstance(记忆, dict) or not bool(记忆.get("无墙可升", False)):
        return False, "无有效满墙记忆"
    try:
        记录时间 = float(记忆.get("记录时间", 0.0) or 0.0)
    except (TypeError, ValueError):
        return False, "满墙记忆时间戳无效"
    if 记录时间 <= 0.0:
        return False, "满墙记忆时间戳为空"
    现在 = float(time.time() if 当前时间 is None else 当前时间)
    已过秒 = 现在 - 记录时间
    if 已过秒 < 0.0 or 已过秒 >= max(60.0, float(有效时长秒)):
        return False, "满墙记忆已超有效期（24小时），自动恢复检测"

    旧等级 = 记忆.get("大厅等级")
    if 旧等级 is not None and 大厅等级 is not None and 旧等级 != 大厅等级:
        return False, f"大本营/建筑大师大本营等级变化（{旧等级} -> {大厅等级}），自动恢复检测"

    旧配置 = 记忆.get("配置指纹")
    if 旧配置 is not None and 配置指纹 is not None and 旧配置 != 配置指纹:
        return False, "刷墙配置已变化，自动恢复检测"

    旧上限 = 记忆.get("资源上限指纹")
    if 旧上限 is not None and 资源上限指纹 is not None and 旧上限 != 资源上限指纹:
        return False, "资源上限/峰值已变化，自动恢复检测"

    剩余小时 = max(0.1, (float(有效时长秒) - 已过秒) / 3600.0)
    return True, f"24h满墙记忆生效中（剩余约{剩余小时:.1f}小时）"


def 读取满墙记忆(数据库: Any, 状态键: str = "夜世界满墙记忆") -> dict | None:
    """从任务数据库最新完整状态读取满墙记忆。"""
    获取状态 = getattr(数据库, "获取最新完整状态", None)
    if not callable(获取状态):
        return None
    try:
        状态 = 获取状态()
        数据 = getattr(状态, "状态数据", None)
        记忆 = 数据.get(状态键) if isinstance(数据, dict) else None
        return 记忆 if isinstance(记忆, dict) else None
    except Exception:
        记录当前异常()
        return None


def 写入满墙记忆(
    数据库: Any,
    *,
    状态键: str = "夜世界满墙记忆",
    原因: str = "建造菜单中未找到可升级城墙",
    大厅等级: Any = None,
    配置指纹: Any = None,
    资源上限指纹: Any = None,
    当前时间: float | None = None,
) -> dict[str, Any]:
    """将满墙记忆持久化到任务数据库运行时状态。"""
    快照 = 构造满墙记忆(
        原因=原因,
        大厅等级=大厅等级,
        配置指纹=配置指纹,
        资源上限指纹=资源上限指纹,
        当前时间=当前时间,
    )
    更新状态 = getattr(数据库, "更新状态", None)
    if callable(更新状态):
        try:
            更新状态(状态键, 快照)
        except Exception:
            记录当前异常()
    return 快照


def 清除满墙记忆(数据库: Any, *, 状态键: str = "夜世界满墙记忆") -> None:
    """当检测到可升级城墙或用户配置变化时清除满墙记忆。"""
    更新状态 = getattr(数据库, "更新状态", None)
    if callable(更新状态):
        try:
            更新状态(状态键, {"无墙可升": False, "记录时间": 0.0})
        except Exception:
            记录当前异常()


# 复位前允许的页面：只有主/夜世界主页（城墙选中时的底部操作条仍属主页）。
_复位允许页面 = frozenset({"主世界主页", "夜世界主页"})
_复位主页最低可信度 = 0.60
# 已由专用检测确认、可用一次受限 ESC 关闭的游戏内面板。
_复位可ESC关闭面板 = frozenset({
    "升级详情弹窗", "建造菜单展开", "多按钮弹窗", "活动弹窗",
    "联赛概况弹窗", "圣水车弹窗", "更换部队弹窗", "选择卡片弹窗",
})


_操作条关键词 = ("信息", "資訊", "选择整行", "選擇整行", "升级更多", "升級更多", "旋转", "旋轉")      # 直接点中一排城墙时只有「整排旋转」「升级」
# 选中建筑后底部操作条（信息/选择整行/升级更多/升级）所在横条，800×600 逻辑坐标。
_操作条区域 = (150, 400, 650, 540)


def 存在建筑选中操作条(上下文, 图像=None) -> bool | None:
    """新帧 OCR 底部横条：True=有选中建筑操作条，False=确认没有，None=无法判断。"""
    if 图像 is None:
        图像 = _取复位新帧(上下文)
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return None
    获取引擎 = getattr(上下文, "获取OCR引擎", None)
    if not callable(获取引擎):
        return None
    try:
        图 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
        x1, y1, x2, y2 = _操作条区域
        结果 = 获取引擎()(np.ascontiguousarray(图[y1:y2, x1:x2]))
        结果 = 结果[0] if isinstance(结果, tuple) else 结果
    except Exception:
        记录当前异常()
        return None
    for 项 in 结果 or []:
        if isinstance(项, (list, tuple)) and len(项) >= 2:
            文本 = str(项[1] or "").replace(" ", "")
            if any(词 in 文本 for 词 in _操作条关键词):
                return True
    return False


def 清除城墙选中标记(上下文, 原因: str) -> None:
    if bool(getattr(上下文, "_城墙选中未取消", False)):
        上下文._城墙选中未取消 = False
        置状态 = getattr(上下文, "置脚本状态", None)
        if callable(置状态):
            置状态(f"已清除城墙选中未取消标记（{原因}）")


def _取复位新帧(上下文):
    获取图 = getattr(getattr(上下文, "op", None), "获取屏幕图像cv", None)
    if not callable(获取图):
        return None
    try:
        try:
            return 获取图(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            return 获取图(0, 0, 800, 600)
    except Exception:
        记录当前异常()
        return None


def _复位前确认主页(上下文, 场景: str, 日志) -> bool:
    """新帧确认当前是主/夜世界主页且没有宝石/建筑工人提示等弹窗；否则只做受限 ESC。"""
    识别 = getattr(上下文, "识别点击画面", None)
    if not callable(识别):
        日志(f"{场景}后无法识别当前页面，不做视距复位手势")
        return False
    try:
        try:
            结果 = 识别(强制=True)
        except TypeError:
            结果 = 识别()
    except Exception as 异常:
        日志(f"{场景}后页面识别失败（{异常}），不做视距复位手势")
        return False
    页面 = str(getattr(结果, "页面", "") or "")
    try:
        可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
    except (TypeError, ValueError):
        可信度 = 0.0
    宝石命中, 宝石详情 = False, ""
    检测宝石 = getattr(上下文, "_存在中央宝石危险模板", None)
    if callable(检测宝石):
        图像 = _取复位新帧(上下文)
        if 图像 is not None:
            try:
                宝石命中, 宝石详情 = 检测宝石(图像)
            except Exception:
                记录当前异常()
                宝石命中 = False
        if 宝石命中:
            # 选墙镜头拉近过渡帧可能单帧误匹配中央宝石模板：先暂缓操作并延时
            # 380ms 强制抓取新帧复核，只有连续 2 帧确认命中才升级为宝石保护。
            复核延时毫秒 = int(getattr(上下文, "过渡帧宝石复核延时毫秒", 380) or 380)
            复核延时毫秒 = max(350, min(500, 复核延时毫秒))
            延时函数 = getattr(上下文, "脚本延时", None)
            if callable(延时函数):
                try:
                    延时函数(复核延时毫秒)
                except Exception:
                    记录当前异常()
            复核图像 = _取复位新帧(上下文)
            if 复核图像 is not None:
                try:
                    复核命中, 复核详情 = 检测宝石(复核图像)
                except Exception:
                    记录当前异常()
                    复核命中, 复核详情 = True, 宝石详情
                if not 复核命中:
                    日志(
                        f"{场景}后选墙过渡帧中央宝石模板仅单帧命中（{宝石详情}），"
                        f"延时{复核延时毫秒}ms复核新帧已消失；继续主页确认"
                    )
                    宝石命中 = False
                    宝石详情 = ""
                    try:
                        try:
                            复核结果 = 识别(强制=True)
                        except TypeError:
                            复核结果 = 识别()
                        if 复核结果 is not None:
                            页面 = str(getattr(复核结果, "页面", "") or "")
                            try:
                                可信度 = float(getattr(复核结果, "可信度", 0.0) or 0.0)
                            except (TypeError, ValueError):
                                可信度 = 0.0
                    except Exception:
                        记录当前异常()
                else:
                    宝石详情 = 复核详情 or 宝石详情
    if 页面 in _复位允许页面 and 可信度 >= _复位主页最低可信度 and not 宝石命中:
        return True

    日志(
        f"{场景}后新帧不是干净主页（页面={页面 or '未知'}，置信度={可信度:.2f}"
        f"{'，中央宝石模板=' + str(宝石详情) if 宝石命中 else ''}），"
        "不做缩放/取消选中手势"
    )
    if 宝石命中 or 页面 == "哥布林宝石提示":
        检查危险页 = getattr(上下文, "检查宝石商店危险页面", None)
        if callable(检查危险页):
            try:
                检查危险页(强制=True)  # 只做护栏内的安全 ESC，不点击任何按钮
            except Exception as 异常:
                日志(f"{场景}后宝石提示安全退出失败：{异常}")
    elif 页面 == "升级详情弹窗":
        关闭详情 = getattr(上下文, "关闭升级详情弹窗", None)
        if callable(关闭详情):
            try:
                if "夜世界" in str(场景):
                    try:
                        已关闭 = bool(关闭详情(允许目标世界="夜世界"))
                    except TypeError:
                        已关闭 = bool(关闭详情())
                else:
                    已关闭 = bool(关闭详情())
                if 已关闭 and not bool(getattr(上下文, "页面恢复失败", False)):
                    return True
            except Exception as 异常:
                日志(f"{场景}后关闭升级详情弹窗失败：{异常}")
        else:
            返回 = getattr(上下文, "安全返回键", None)
            if callable(返回):
                try:
                    返回(f"{场景}后关闭{页面}", 已确认可关闭面板=True)
                except Exception as 异常:
                    日志(f"{场景}后关闭{页面}失败：{异常}")
    elif 页面 in _复位可ESC关闭面板:
        返回 = getattr(上下文, "安全返回键", None)
        if callable(返回):
            try:
                返回(f"{场景}后关闭{页面}", 已确认可关闭面板=True)
            except Exception as 异常:
                日志(f"{场景}后关闭{页面}失败：{异常}")
    # 未知/断线/战斗等页面一律不发 ESC，交给恢复流程。
    上下文.页面恢复失败 = True
    return False


def 选墙后复位视距并取消选中(
    上下文, 场景: str = "刷墙", *, 额外中止原因: str = "", 检查刷墙中止: bool = True
) -> bool:
    """建造菜单选墙后：确认干净主页 → 拉回最远视距 → 点外围地形取消选中。

    宝石保护、刷墙安全中止、页面恢复失败、调用方中止或停止事件任一成立时，
    不发送任何缩放（sendevent 捏合不经过点击护栏）或点击。取消选中失败时置
    ``_城墙选中未取消``，世界跳转在此之前拒绝点击入口。
    """
    置状态 = getattr(上下文, "置脚本状态", None)
    日志 = 置状态 if callable(置状态) else (lambda *_a, **_k: None)
    中止原因 = 额外中止原因
    if not 中止原因:
        if bool(getattr(上下文, "_宝石保护已触发", False)):
            中止原因 = "宝石保护已触发"
        elif 检查刷墙中止 and bool(getattr(上下文, "刷墙安全中止", False)):
            中止原因 = "刷墙已安全中止"
        elif bool(getattr(上下文, "页面恢复失败", False)):
            中止原因 = "页面恢复失败"
    if 中止原因:
        # 墙已选中但本次不复位：标记选中未取消，世界跳转前必须先确认/取消。
        上下文._城墙选中未取消 = True
        日志(f"{场景}后不做视距复位：{中止原因}，不发送任何手势，交给恢复流程")
        return False
    停止 = getattr(上下文, "停止事件", None)
    try:
        if 停止 is not None and 停止.is_set():
            上下文._城墙选中未取消 = True
            return False
    except Exception:
        记录当前异常()
    if not _复位前确认主页(上下文, 场景, 日志):
        上下文._城墙选中未取消 = True
        return False
    拉远 = getattr(上下文, "游戏内拉远视距", None)
    if not callable(拉远):
        return False
    try:
        已复位 = bool(拉远(次数=5))
    except Exception as 异常:
        日志(f"{场景}后视距复位失败：{异常}")
        return False
    日志(
        f"{场景}后已拉回最远视距（新帧确认）" if 已复位
        else f"{场景}后视距复位未确认（游戏内拉远视距未确认生效）"
    )
    if not 已复位:
        # rc184：夜世界/主世界选墙后若双指拉远未生效（疑似触控卡住），走统一受控
        # 触控重置入口（带会话上限、按来源冷却及停止/宝石/内存保护）尝试恢复一次。
        触控重试 = getattr(上下文, "尝试触控重置后复核主页拉远", None)
        if callable(触控重试):
            try:
                已复位 = bool(
                    触控重试(
                        f"{场景}视距复位",
                        期望世界="夜世界" if "夜世界" in 场景 else "主世界",
                        拉远次数=5,
                    )
                )
            except Exception as 异常:
                日志(f"{场景}后触控重置拉远异常：{异常}")
    if not 已复位:
        # 拉远未确认（如镜头已在最远但被平移到角落）：仍允许在已确认的纯外围地形上取消选中，
        # 否则选中标记永远清不掉，世界跳转每轮都被拒。
        上下文._城墙选中未取消 = not _点外围地形取消选中(上下文, 场景, 日志, 仅角落=True)
        return False
    # 选中墙后底部的“信息/升级”操作条一直留着，会盖住船/世界入口；
    # 实机 r3 中世界跳转点到了操作条上的“升级”，打开了升级详情窗。
    已取消 = _点外围地形取消选中(上下文, 场景, 日志)
    上下文._城墙选中未取消 = not 已取消
    if not 已取消:
        返回 = getattr(上下文, "安全返回键", None)
        if callable(返回):
            try:
                # 护栏在主页会拒绝 ESC（防止退出游戏），这里只是按要求尝试关闭。
                返回(f"{场景}后取消城墙选中", 已确认可关闭面板=True)
            except Exception:
                记录当前异常()
        # 复核主页：若 ESC 后不再是干净主页，会置页面恢复失败，世界跳转直接拒绝。
        _复位前确认主页(上下文, 场景, 日志)
        日志(f"{场景}后城墙仍可能处于选中状态：世界跳转前会再次尝试取消选中，失败则不点击入口")
    return 已复位


def _镜头位于地图左上角外围(详情: str) -> bool:
    from 任务流程.基础任务框架 import 任务上下文

    return 任务上下文.镜头位于地图左上角外围(详情)


def _查找夜世界二阶段山洞岩空白点(图像) -> tuple[int, int] | None:
    """在夜世界二阶段（奥仔哨站/山洞灰蓝岩地貌）严格避开 HUD 与建筑寻找纯岩石空白点。

    仅在整图中心区确认为夜世界二阶段灰蓝岩地貌时启用；候选 24×24 块必须同时满足：
    1. 灰蓝岩像素占比 >= 0.95；
    2. 灰度标准差 <= 18.0（纯平滑空地，排除建筑/边缘/按钮）；
    3. 高饱和像素(S>=150)占比 <= 0.01（排除宝石/资源/特效）。
    未命中返回 None（fail-closed），绝不缩小 HUD/宝石禁区或盲点建筑。
    """
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3 or 图像.shape[2] < 3:
        return None
    try:
        图 = 图像
        if 图.shape[1] != 800 or 图.shape[0] != 600:
            图 = cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)
        中心区 = 图[100:460, 120:680]
        if 中心区.size == 0:
            return None
        中心hsv = cv2.cvtColor(中心区, cv2.COLOR_BGR2HSV)
        ch, cs, cv_ = 中心hsv[:, :, 0], 中心hsv[:, :, 1], 中心hsv[:, :, 2]
        绿草 = float(((ch >= 42) & (ch <= 92) & (cs >= 40) & (cv_ >= 45) & (cv_ <= 175)).mean())
        山洞岩 = float(
            ((ch >= 96) & (ch <= 128) & (cs >= 25) & (cs <= 140) & (cv_ >= 40) & (cv_ <= 165)).mean()
        )
        if not (山洞岩 >= 0.30 and 绿草 <= 0.12 and 山洞岩 >= 绿草 * 3.0):
            return None

        hsv = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
        灰度 = cv2.cvtColor(图, cv2.COLOR_BGR2GRAY)
        h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
        岩掩码 = (h >= 96) & (h <= 128) & (s >= 25) & (s <= 140) & (v >= 40) & (v <= 165)
        高饱和 = s >= 150

        # 严格避开左侧 HUD(x<115)、右上资源/宝石栏(x>500,y<140)、右侧功能栏(x>=700)与底部操作条(y>350)
        安全窗口 = ((120, 12, 340, 140), (120, 140, 250, 240), (560, 200, 690, 340))
        最佳: tuple[float, tuple[int, int]] | None = None
        for x1, y1, x2, y2 in 安全窗口:
            for y in range(y1, y2 - 24, 12):
                for x in range(x1, x2 - 24, 12):
                    岩占比 = float(岩掩码[y : y + 24, x : x + 24].mean())
                    if 岩占比 < 0.95:
                        continue
                    if float(高饱和[y : y + 24, x : x + 24].mean()) > 0.01:
                        continue
                    标准差 = float(灰度[y : y + 24, x : x + 24].std())
                    if 标准差 > 18.0:
                        continue
                    得分 = 岩占比 - 标准差 / 100.0
                    if 最佳 is None or 得分 > 最佳[0]:
                        最佳 = (得分, (x + 12, y + 12))
        return 最佳[1] if 最佳 is not None else None
    except Exception:
        记录当前异常()
        return None


def _点外围地形取消选中(上下文, 场景: str, 日志, *, 仅角落: bool = False) -> bool:
    点击 = getattr(上下文, "点击", None)
    if not callable(点击):
        return False
    图像 = _取复位新帧(上下文)
    if 图像 is None:
        return False
    from 任务流程.基础任务框架 import 任务上下文

    def _寻安全空白点(当前图):
        已达最远, 详情 = 任务上下文.评估最远视距外围地形(当前图)
        if 已达最远 and not 仅角落:
            点 = 任务上下文.查找外围地形空白点(当前图)
        else:
            角落窗口 = 任务上下文.镜头位于地图角落外围窗口(详情, 已最远视距=not 仅角落)
            if 角落窗口:
                # rc182/rc184/rc185：最远视距但镜头被平移到地图角落（左上/右上/顶部/右侧外围），
                # “左右两侧都见地形”的最远视距判据不成立，允许在已确认高占比外围窗口内
                # 找 ≥98%/93% 纯外围地形块取消选中，绝不触碰基地内或 HUD。
                点 = 任务上下文.查找外围地形空白点(当前图, 窗口=角落窗口)
                if 点 is not None:
                    日志(f"{场景}后镜头位于地图角落（{详情}），仅在外围地形窗口{角落窗口}取消选中")
            else:
                点 = None
        if 点 is None and "夜世界" in str(场景 or ""):
            点 = _查找夜世界二阶段山洞岩空白点(当前图)
            if 点 is not None:
                日志(f"{场景}后处于夜世界二阶段灰蓝岩地貌，在安全外围山洞岩空白点{点}取消选中")
        if 点 is None and not 仅角落:
            # rc281：镜头偏到一侧或被拉近时，画面里只要有大片纯树林就点那里取消选中
            点 = 任务上下文.查找大片树林空白点(当前图)
            if 点 is not None:
                日志(f"{场景}后在画面内的大片纯树林{点}取消选中（{详情}）")
        return 点, 详情

    点, 详情 = _寻安全空白点(图像)
    if 点 is None:
        日志(f"{场景}后未找到确认是外围地形的空白点（{详情}），复核底部选中操作条")
        有操作条 = 存在建筑选中操作条(上下文, 图像=图像)
        if 有操作条 is False:
            日志(f"{场景}后未找到外围空白点，但新帧确认底部已无选中操作条，视为已取消选中")
            return True
        滑动 = getattr(上下文, "滑动屏幕", None)
        if "夜世界" in str(场景 or "") and callable(滑动):
            允许轻滑 = True
            if callable(getattr(上下文, "识别点击画面", None)):
                允许轻滑 = _复位前确认主页(上下文, f"{场景}轻滑露外围前", 日志)
            if 允许轻滑:
                日志(f"{场景}后仍有选中操作条（{详情}），沿安全边缘轻滑一次以露出顶部外围地形")
                try:
                    滑动((660, 160), (660, 360))
                    延时 = getattr(上下文, "脚本延时", None)
                    if callable(延时):
                        延时(500)
                except Exception as 异常:
                    日志(f"{场景}后安全边缘轻滑失败：{异常}")
                else:
                    新图 = _取复位新帧(上下文)
                    if 新图 is not None:
                        点, 详情 = _寻安全空白点(新图)
        if 点 is None:
            日志(f"{场景}后未找到确认是外围地形的空白点（{详情}），不发送取消选中点击")
            return False
    try:
        结果 = 点击(点[0], 点[1], 延时=300, 是否精确点击=True)
    except Exception as 异常:
        日志(f"{场景}后取消选中点击失败：{异常}")
        return False
    if 结果 is False:
        日志(f"{场景}后取消选中点击未被输入护栏接受")
        return False
    日志(f"{场景}后已点外围地形{点}取消城墙选中，避免操作条遮挡世界入口")
    return True


def 菜单文字(结果) -> tuple[str, ...]:
    """这一屏菜单上的字，用来看有没有翻到底：两屏一样就是到底了。

    正在升的那行有个每秒在跳的倒计时，带着它比，两屏永远不一样，两三行的菜单也要空滑 18 次、花 52 秒（12/25 12:38）。
    """
    字们 = (str(项[1] or "").strip() for 项 in (结果 or []) if isinstance(项, (list, tuple)) and len(项) >= 2)
    return tuple(字 for 字 in 字们 if 字 and not re.search(r"\d\s*(天|小时|小時|分|秒)", 字))


class 建造菜单公共Mixin:
    """主世界与夜世界刷墙任务复用的建造菜单公共方法集合。"""

    建造菜单区域 = (585, 0, 800, 540)
    建造菜单关闭按钮 = (786, 18)
    建造菜单最大滑动次数 = 18
    建造菜单确认最小文本数 = 3
    建造菜单确认标题词 = (
        "建筑和英雄",
        "建築和英雄",
        "建筑大师",
        "建築大師",
        "建筑升级",
        "建築升級",
        "建议升级",
        "建議升級",
    )
    建造菜单标签标题词表 = {
        "建筑和英雄": (
            "建筑和英雄",
            "建築和英雄",
            "建筑大师",
            "建築大師",
            "建筑升级",
            "建築升級",
        ),
        "军队升级": ("军队升级", "軍隊升級", "部队升级", "部隊升級"),
        "英雄装备": ("英雄装备", "英雄裝備"),
        "英雄战宠": ("英雄战宠", "英雄戰寵", "战宠", "戰寵"),
    }
    建造菜单非建筑标签标题词 = (
        "军队升级",
        "軍隊升級",
        "部队升级",
        "部隊升級",
        "英雄装备",
        "英雄裝備",
        "英雄战宠",
        "英雄戰寵",
    )
    建造菜单过滤器弹出词 = ("最低花费", "最低花費", "仅显示", "僅顯示", "筛选", "篩選")
    建造菜单确认词 = ("升级", "升級", "建筑", "建築", "金", "圣水", "聖水", "x", "×")
    建造菜单危险词 = tuple(dict.fromkeys((
        "宝石",
        "寶石",
        "补足",
        "補足",
        "不足",
        "缺少",
        "重置",
        "购买",
        "購買",
        "立即",
        "马上",
        "馬上",
        "跳过",
        "跳過",
        "加速",
        "礼包",
        "禮包",
        "特惠",
        "月卡",
        "通行证",
        "通行證",
        "商店",
        "shop",
        "reset",
        "boost",
        "gem",
        "gems",
        "skip",
        "finish",
    ) + 商店付费危险词_规范))
    # 建造菜单扫描期间出现这些页面时必须立即中止：继续滑动/OCR 只会对着
    # 断线弹窗空转数分钟（实机 15:42 一次扫了约 5.5 分钟），而且滑动走设备
    # 直连通道，不经过点击护栏。中止后不关闭菜单、不发 ESC，交给断线恢复。
    建造菜单中断页面 = frozenset({"断线弹窗", "系统维护"})
    建造菜单中断最低可信度 = 0.80
    _建造菜单中断原因: str = ""

    def _公共_重置建造菜单中断(self) -> None:
        self._建造菜单中断原因 = ""

    def _公共_检测建造菜单中断弹窗(self, 上下文) -> str | None:
        """用一张新帧做页面识别；命中断线/维护弹窗时记录原因并返回页面名。"""
        if getattr(self, "_建造菜单中断原因", ""):
            return self._建造菜单中断原因
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return None
        try:
            结果 = 识别(强制=True)
        except TypeError:
            try:
                结果 = 识别()
            except Exception:
                记录当前异常()
                return None
        except Exception:
            记录当前异常()
            return None
        页面 = str(getattr(结果, "页面", "") or "")
        if 页面 not in self.建造菜单中断页面:
            return None
        try:
            可信度 = float(getattr(结果, "可信度", 1.0) or 0.0)
        except (TypeError, ValueError):
            可信度 = 0.0
        if 可信度 < float(self.建造菜单中断最低可信度):
            return None
        self._建造菜单中断原因 = 页面
        置状态 = getattr(上下文, "置脚本状态", None)
        if callable(置状态):
            置状态(
                f"建造菜单扫描期间检测到{页面}（置信度{可信度:.2f}），立即中止扫描："
                "不再滑动、不点击、不关闭菜单，交给断线恢复流程"
            )
        return 页面

    def _公共_选墙后复位视距(self, 上下文, 场景: str = "刷墙") -> bool:
        """从建造菜单选墙后游戏会把镜头拉近到该墙；结束后拉回最远视距并取消选中。"""
        中止原因 = ""
        if getattr(self, "_建造菜单中断原因", ""):
            中止原因 = f"建造菜单中断（{self._建造菜单中断原因}）"
        elif bool(getattr(self, "安全中止", False)):
            中止原因 = "本任务已安全中止"
        return 选墙后复位视距并取消选中(上下文, 场景, 额外中止原因=中止原因)

    def _公共_获取建造菜单最新画面(self, 上下文):
        op = getattr(上下文, "op", None)
        获取图 = getattr(op, "获取屏幕图像cv", None)
        if not callable(获取图):
            return None
        try:
            return 获取图(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            return 获取图(0, 0, 800, 600)

    def _提取建造菜单ROI(self, 图像):
        """默认实现；城墙等子类可覆盖。研究/战宠用的独立菜单助手依赖它。"""
        return self._公共_提取建造菜单ROI(图像)

    def _公共_提取建造菜单ROI(self, 图像):
        if not isinstance(图像, np.ndarray) or 图像.ndim < 2:
            return None
        左, 上, 右, 下 = self.建造菜单区域
        高, 宽 = 图像.shape[:2]
        if 高 < 下 or 宽 < 右:
            return None
        return np.ascontiguousarray(图像[上:下, 左:右])

    @staticmethod
    def _建造菜单ROI帧差(帧1, 帧2) -> float:
        if (
            not isinstance(帧1, np.ndarray)
            or not isinstance(帧2, np.ndarray)
            or 帧1.shape != 帧2.shape
            or 帧1.size == 0
        ):
            return 0.0
        return float(np.mean(cv2.absdiff(帧1, 帧2)))

    def _公共_等待建造菜单静止(
        self,
        上下文,
        *,
        初始等待毫秒: int = 350,
        最大复检次数: int = 4,
        复检间隔毫秒: int = 180,
        静止阈值: float = 1.5,
        保活说明: str = "刷墙建造菜单等待静止",
    ) -> bool:
        """滚动后等待建造菜单列表惯性完全停止，避免 OCR 与点击之间列表继续位移。"""
        延时函数 = getattr(上下文, "脚本延时", None)
        停止事件 = getattr(上下文, "停止事件", None)
        保活 = getattr(上下文, "保活心跳", None)
        if callable(延时函数) and 初始等待毫秒 > 0:
            延时函数(int(初始等待毫秒))
        try:
            上一帧ROI = self._提取建造菜单ROI(self._公共_取最新画面兼容(上下文))
        except Exception:
            记录当前异常()
            return True
        if 上一帧ROI is None:
            return True
        for _ in range(max(1, int(最大复检次数))):
            if 停止事件 is not None and 停止事件.is_set():
                return False
            if callable(延时函数) and 复检间隔毫秒 > 0:
                延时函数(int(复检间隔毫秒))
            if callable(保活):
                保活(保活说明)
            try:
                当前帧ROI = self._提取建造菜单ROI(self._公共_取最新画面兼容(上下文))
            except Exception:
                记录当前异常()
                return True
            if 当前帧ROI is None:
                return True
            if self._建造菜单ROI帧差(上一帧ROI, 当前帧ROI) <= 静止阈值:
                return True
            上一帧ROI = 当前帧ROI
        return False

    def _公共_取最新画面兼容(self, 上下文):
        """优先调用子类可能被测试 monkeypatch 过的 ``_获取建造菜单最新画面``。"""
        取图 = getattr(self, "_获取建造菜单最新画面", None)
        if callable(取图):
            try:
                return 取图(上下文)
            except TypeError:
                return 取图()
        return self._公共_获取建造菜单最新画面(上下文)

    def _公共_识别建造菜单(
        self,
        上下文,
        *,
        屏幕图像=None,
        失败日志前缀: str = "建造菜单OCR失败",
    ) -> list:
        左, 上, 右, 下 = self.建造菜单区域
        图像 = 屏幕图像 if 屏幕图像 is not None else self._公共_取最新画面兼容(上下文)
        if 图像 is None:
            self._最近建造菜单帧ROI = None
            return []
        roi = self._提取建造菜单ROI(图像)
        if roi is None:
            roi = np.ascontiguousarray(图像[上:下, 左:右])
        self._最近建造菜单帧ROI = roi.copy()

        # 优先使用刚刷新的高清原始截图做建造菜单 OCR，避免缩放导致“城墙”小字误识。
        识别图像 = roi
        原图左, 原图上 = float(左), float(上)
        缩放x, 缩放y = 1.0, 1.0
        if 屏幕图像 is None:
            原始帧 = getattr(getattr(上下文, "op", None), "_原始截图缓存", None)
            if (
                isinstance(原始帧, np.ndarray)
                and 原始帧.ndim == 3
                and 原始帧.shape[1] > 800
                and 原始帧.shape[0] > 600
            ):
                原高, 原宽 = 原始帧.shape[:2]
                hd_左 = max(0, min(原宽 - 1, round(左 * 原宽 / 800.0)))
                hd_上 = max(0, min(原高 - 1, round(上 * 原高 / 600.0)))
                hd_右 = max(hd_左 + 1, min(原宽, round(右 * 原宽 / 800.0)))
                hd_下 = max(hd_上 + 1, min(原高, round(下 * 原高 / 600.0)))
                识别图像 = np.ascontiguousarray(原始帧[hd_上:hd_下, hd_左:hd_右])
                原图左, 原图上 = float(hd_左), float(hd_上)
                缩放x, 缩放y = 800.0 / 原宽, 600.0 / 原高

        try:
            引擎 = getattr(self, "ocr引擎", None)
            if not callable(引擎):
                获取ocr = getattr(上下文, "获取OCR引擎", None)
                引擎 = 获取ocr() if callable(获取ocr) else None
            if not callable(引擎):
                raise AttributeError("未找到可用的 OCR 引擎")
            # 研究页仅复用像素完全一致的名称列和价格。其他任务（含刷墙）每次照常识别。
            键 = None
            if getattr(type(self), "复用研究页文字", False):
                设备 = getattr(getattr(上下文, "op", None), "设备", None)
                键 = (id(上下文), id(设备), getattr(设备, "设备序列号", None),
                      id(引擎), 识别图像.shape, 识别图像.dtype, 原图左, 原图上, 缩放x, 缩放y,
                      识别图像.tobytes())
                缓存 = getattr(self, "_菜单文字缓存", None)
                if 缓存 is not None and 缓存[0] == 键:
                    return [[[点.copy() for 点 in 框], 文, 分] for 框, 文, 分 in 缓存[1]]
                self._菜单文字缓存 = None
            读高清 = getattr(type(引擎), "读高清", None) if 识别图像 is not roi else None
            返回 = 读高清(引擎, 识别图像) if 读高清 is not None else 引擎(识别图像)
            结果 = 返回[0] if isinstance(返回, tuple) else 返回
        except Exception as 异常:
            上下文.置脚本状态(f"{失败日志前缀}：{异常}")
            return []
        from 模块.检测 import 进度条倒计时
        结果 = 进度条倒计时.补开头数字(结果, 识别图像, 引擎)
        恢复 = []
        for 项 in 结果 or []:
            try:
                恢复.append(
                    [
                        [
                            [(float(点[0]) + 原图左) * 缩放x, (float(点[1]) + 原图上) * 缩放y]
                            for 点 in 项[0]
                        ],
                        项[1],
                        项[2],
                    ]
                )
            except (TypeError, ValueError, IndexError):
                continue
        恢复 = self._重读顶部倒计时(恢复, 识别图像, 引擎, 原图左, 原图上, 缩放x, 缩放y)
        if 键 is not None and 恢复:
            self._菜单文字缓存 = (键, [[[点.copy() for 点 in 框], 文, 分] for 框, 文, 分 in 恢复])
        return 恢复

    @staticmethod
    def _重读顶部倒计时(项们: list, 图, 引擎, 左: float, 上: float, 缩放x: float, 缩放y: float) -> list:
        """最上面正在升级、研究的那几行，绿条快走满时倒计时会读花：放大再读（只有高清截图才读得准）。"""
        from 模块.检测 import 进度条倒计时

        try:
            return 进度条倒计时.重读顶部(项们, 图, 引擎, 左, 上, 缩放x, 缩放y)
        except Exception:
            记录当前异常()
            return 项们

    @classmethod
    def _识别建造菜单当前标签(cls, ocr结果) -> str | None:
        """从建造菜单顶部标题 OCR 识别当前所在标签。"""
        顶部文本 = []
        全部文本 = []
        for 项 in (ocr结果 or []):
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            # 「升」常被读成「开」（rc206 刷墙「开级」、12/17「军队开级」），先还原再比。
            文本 = str(项[1] or "").replace(" ", "").strip().replace("开级", "升级").replace("開級", "升級")
            if not 文本:
                continue
            全部文本.append(文本)
            try:
                框 = 项[0]
                ys = [float(点[1]) for 点 in 框]
                # 页名在第一行（实测 y≈20）；列表小标题「建议升级/其他升级」在 y≈54 以下，
                # 它和「建筑升级」重合 3 个字，混进来会把「军队升级」页认成「建筑和英雄」。
                if ys and (min(ys) + max(ys)) / 2.0 <= 40.0:
                    顶部文本.append(文本)
            except (TypeError, ValueError, IndexError):
                顶部文本.append(文本)
        for 标签名, 关键词组 in cls.建造菜单标签标题词表.items():
            if any(词 in 文本 for 文本 in 顶部文本 for 词 in 关键词组):
                return 标签名
        # 800×600 低清 OCR 常把标题读花（实测「建筑和英雄」→「建明和英择」）。
        # 顶部标题按字重合度容错：至少 3 个字重合且唯一最高才认。
        最佳标签, 最佳分, 并列 = None, 0, False
        for 文本 in 顶部文本:
            for 标签名, 关键词组 in cls.建造菜单标签标题词表.items():
                分 = max(len(set(文本) & set(词)) for 词 in 关键词组 if len(词) >= 4)
                if 分 > 最佳分:
                    最佳标签, 最佳分, 并列 = 标签名, 分, False
                elif 分 == 最佳分 and 标签名 != 最佳标签:
                    并列 = True
        if 最佳标签 is not None and 最佳分 >= 3 and not 并列:
            return 最佳标签
        # 全文兜底只认完整标题（≥4 字）。2026-12-11 实测：建筑列表里的
        # 「战宠小屋」含「战宠」，曾被当成已在「英雄战宠」标签，跳过了切换。
        for 标签名, 关键词组 in cls.建造菜单标签标题词表.items():
            if any(词 in 文本 for 文本 in 全部文本 for 词 in 关键词组 if len(词) >= 4):
                return 标签名
        return None

    @classmethod
    def _确认建造菜单目标标签(cls, ocr结果, 预期标签: str = "建筑和英雄") -> bool:
        """确认建造菜单正停在指定目标标签，绝不把军队升级/英雄装备/战宠误当建筑列表。"""
        当前标签 = cls._识别建造菜单当前标签(ocr结果)
        if 当前标签 is not None:
            return 当前标签 == 预期标签
        if 预期标签 != "建筑和英雄":
            return False
        return cls.建造菜单已确认打开(ocr结果)

    @classmethod
    def _建造菜单过滤器已激活(cls, 屏幕图像=None, ocr结果=None) -> bool:
        """检测建造菜单过滤器是否处于激活态或弹出筛选框（S04 灰态 S≈22，S05 橙金态 orange≈0.67）。"""
        for 项 in (ocr结果 or []):
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            文本 = str(项[1] or "").replace(" ", "")
            if any(词 in 文本 for 词 in cls.建造菜单过滤器弹出词):
                return True
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 3 or 屏幕图像.size == 0:
            return False
        高, 宽 = 屏幕图像.shape[:2]
        if 高 < 40 or 宽 < 635:
            return False
        from 任务流程.世界跳转.新版界面坐标 import 建造菜单过滤器按钮区域, 锚定

        左, 上, 右, 下 = 锚定(建造菜单过滤器按钮区域)
        左 = max(0, min(宽 - 1, int(左)))
        上 = max(0, min(高 - 1, int(上)))
        右 = max(左 + 1, min(宽, int(右)))
        下 = max(上 + 1, min(高, int(下)))
        roi = 屏幕图像[上:下, 左:右]
        if roi.size == 0:
            return False
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        橙金占比 = float(((hsv[:, :, 0] <= 28) & (hsv[:, :, 1] >= 100) & (hsv[:, :, 2] >= 100)).mean())
        return 橙金占比 >= 0.25

    @classmethod
    def _建造菜单任意标签已打开(cls, ocr结果) -> bool:
        """任一建造菜单标签（含建筑/军队升级/英雄装备/英雄战宠）已打开即返回 True。"""
        if cls._识别建造菜单当前标签(ocr结果) is not None:
            return True
        return cls.建造菜单已确认打开(ocr结果)

    @classmethod
    def 建造菜单已确认打开(cls, ocr结果, *, 预期标签: str = "建筑和英雄") -> bool:
        """确认右侧建造菜单已打开且停在目标标签（默认“建筑和英雄”）。"""
        文本列表 = [
            str(项[1] or "").replace(" ", "")
            for 项 in (ocr结果 or [])
            if isinstance(项, (list, tuple)) and len(项) >= 2
        ]
        if not 文本列表:
            return False
        当前标签 = cls._识别建造菜单当前标签(ocr结果)
        if 当前标签 is not None:
            return 当前标签 == 预期标签
        if 预期标签 != "建筑和英雄":
            return False
        if any(
            非建筑词 in 文本
            for 文本 in 文本列表
            for 非建筑词 in cls.建造菜单非建筑标签标题词
        ):
            return False
        if any(
            标题 in 文本
            for 文本 in 文本列表
            for 标题 in cls.建造菜单确认标题词
        ):
            return True
        最小文本数 = int(getattr(cls, "建造菜单确认最小文本数", 3) or 3)
        if len(文本列表) < 最小文本数:
            return False
        return any(
            关键词 in 文本.lower()
            for 文本 in 文本列表
            for 关键词 in cls.建造菜单确认词
        )

    def _公共_打开建造菜单并切换标签(
        self,
        上下文,
        目标标签: str,
        *,
        夜世界: bool = False,
        识别函数=None,
    ) -> tuple[bool, list]:
        """共享入口：打开建造菜单、排除中断/危险词并切换至指定标签。"""
        from 任务流程.世界跳转.新版界面坐标 import 主世界建造菜单, 获取建造菜单标签坐标, 锚定

        self._公共_重置建造菜单中断()
        读取 = 识别函数 if callable(识别函数) else (lambda: self._公共_识别建造菜单(上下文))
        # M03（2026-12-21 12:35 实机）：若建造菜单本就处于展开态，盲点右下「建造」入口会把它点关，
        # 导致紧接着的标签识别失败。先只读检测是否已展开；已展开则直接复用不再点入口。
        结果 = None
        try:
            获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
            识别器 = 获取识别器() if callable(获取识别器) else None
            最新图 = self._公共_取最新画面兼容(上下文)
            if 识别器 is not None and 最新图 is not None and 识别器.定位建造菜单关闭按钮(最新图) is not None:
                试读 = 读取()
                if self._建造菜单任意标签已打开(试读):
                    结果 = 试读
        except Exception:
            结果 = None
        if 结果 is None:
            按钮点 = 锚定(主世界建造菜单)
            if 上下文.点击(按钮点[0], 按钮点[1], 延时=900, 是否精确点击=True) is False:
                return False, []
            if self._公共_检测建造菜单中断弹窗(上下文):
                return False, []
            try:
                结果 = 读取()
            except Exception:
                记录当前异常()
                self._公共_关闭建造菜单(上下文)
                return False, []
        if not self._建造菜单任意标签已打开(结果):
            # 动画慢帧时稍等 350ms 复读一帧，避免已展开但首帧文字未稳定就误关退出
            try:
                延时 = getattr(上下文, "脚本延时", None)
                if callable(延时):
                    延时(350)
                结果 = 读取()
            except Exception:
                记录当前异常()
                结果 = []
        if not self._建造菜单任意标签已打开(结果):
            # 防止 OCR 失败/读花时建造菜单实际已经展开却直接返回导致抽屉悬空
            try:
                获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
                识别器 = 获取识别器() if callable(获取识别器) else None
                最新图 = self._公共_取最新画面兼容(上下文)
                if 识别器 is not None and 最新图 is not None and 识别器.定位建造菜单关闭按钮(最新图) is not None:
                    self._公共_关闭建造菜单(上下文, ESC说明="关闭未识别标签的建造菜单")
            except Exception:
                记录当前异常()
            return False, []
        命中危险词 = self._公共_包含危险词(结果)
        if 命中危险词:
            置状态 = getattr(上下文, "置脚本状态", None)
            if callable(置状态):
                置状态(f"建造菜单检测到危险词「{命中危险词}」，已安全关闭")
            self._公共_关闭建造菜单(上下文)
            return False, []
        if self._确认建造菜单目标标签(结果, 目标标签):
            return True, list(结果 or [])
        标签点 = 获取建造菜单标签坐标(目标标签, 夜世界=夜世界)
        if 标签点 is None:
            self._公共_关闭建造菜单(上下文)
            return False, []
        原菜单点击 = bool(getattr(上下文, "_建造菜单内安全点击中", False))
        上下文._建造菜单内安全点击中 = True
        try:
            切换点击成功 = 上下文.点击(标签点[0], 标签点[1], 延时=700, 是否精确点击=True) is not False
        finally:
            上下文._建造菜单内安全点击中 = 原菜单点击
        if not 切换点击成功:
            self._公共_关闭建造菜单(上下文)
            return False, []
        if self._公共_检测建造菜单中断弹窗(上下文):
            return False, []
        try:
            结果 = 读取()
        except Exception:
            记录当前异常()
            self._公共_关闭建造菜单(上下文)
            return False, []
        if not self._公共_包含危险词(结果) and not self._确认建造菜单目标标签(结果, 目标标签):
            try:
                延时 = getattr(上下文, "脚本延时", None)
                if callable(延时):
                    延时(350)
                结果 = 读取()
            except Exception:
                记录当前异常()
        命中危险词 = self._公共_包含危险词(结果)
        if 命中危险词 or not self._确认建造菜单目标标签(结果, 目标标签):
            if 命中危险词:
                置状态 = getattr(上下文, "置脚本状态", None)
                if callable(置状态):
                    置状态(f"建造菜单切标签后检测到危险词「{命中危险词}」，已安全关闭")
            self._公共_关闭建造菜单(上下文)
            return False, []
        return True, list(结果 or [])

    @staticmethod
    def _查找建造菜单关闭X(ocr结果) -> tuple[int, int] | None:
        """从建造菜单右上角 OCR 结果中定位关闭 X 按钮。"""
        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            文本 = str(项[1] or "").replace(" ", "").strip().lower()
            if 文本 not in {"x", "×", "✕", "✖", "关闭", "關閉"}:
                continue
            try:
                框 = 项[0]
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                if not xs or not ys:
                    continue
                cx = round((min(xs) + max(xs)) / 2)
                cy = round((min(ys) + max(ys)) / 2)
            except (TypeError, ValueError, IndexError):
                continue
            if cx >= 740 and cy <= 60:
                return cx, cy
        return None

    def _公共_点击建造菜单安全点(self, 上下文, x: int, y: int, 延时: int = 700) -> bool:
        """仅用于点击经 OCR 明确确认的城墙条目，禁止用于关闭菜单盲点。"""
        安全点击 = getattr(上下文, "点击已确认安全按钮", None)
        if callable(安全点击):
            return bool(安全点击(int(x), int(y), 延时=延时))
        return bool(上下文.点击(int(x), int(y), 延时=延时, 是否精确点击=True))

    def _公共_定位建造菜单关闭点(self, 上下文, ocr结果) -> tuple[int, int] | None:
        关闭点 = self._查找建造菜单关闭X(ocr结果)
        if 关闭点 is not None:
            return 关闭点
        获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
        if not callable(获取识别器):
            return None
        try:
            图像 = self._公共_取最新画面兼容(上下文)
            if 图像 is None:
                return None
            框 = 获取识别器().定位建造菜单关闭按钮(图像)
            if 框 is None:
                return None
            高, 宽 = 图像.shape[:2]
            cx = int(round((框[0] + 框[2]) / 2.0 * 800.0 / 宽))
            cy = int(round((框[1] + 框[3]) / 2.0 * 600.0 / 高))
            if cx >= 740 and cy <= 60:
                return cx, cy
        except Exception:
            记录当前异常()
            return None
        return None

    def _公共_确认建造菜单面板可关闭(self, 上下文) -> str:
        """驱动页面识别器以连续两张新帧确认建造菜单展开，供普通带护栏点击关闭 X 放行。"""
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return ""
        for _ in range(2):
            try:
                页面 = 识别(强制=True)
            except Exception:
                记录当前异常()
                return ""
            页面名 = str(getattr(页面, "页面", "") or "")
            if 页面名 in {"建造菜单展开", "主世界主页", "夜世界主页"}:
                return 页面名
        return ""

    @staticmethod
    def _公共_建造菜单已回主页(上下文, *, 允许短暂复核: bool = False) -> str:
        """发送安全返回键前复核是否已回到主/夜世界主页，避免菜单已关闭时误发 ESC。"""
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return ""
        try:
            页面 = 识别(强制=True)
            页面名 = str(getattr(页面, "页面", "") or "")
        except Exception:
            记录当前异常()
            return ""
        if 页面名 in {"主世界主页", "夜世界主页"}:
            return 页面名
        if 允许短暂复核 and 页面名 == "未知":
            延时 = getattr(上下文, "脚本延时", None)
            if callable(延时):
                try:
                    延时(300)
                except Exception:
                    记录当前异常()
            try:
                页面 = 识别(强制=True)
                页面名 = str(getattr(页面, "页面", "") or "")
            except Exception:
                记录当前异常()
                return ""
            if 页面名 in {"主世界主页", "夜世界主页"}:
                return 页面名
        return ""

    def _公共_关闭建造菜单(
        self,
        上下文,
        *,
        关闭延时: int = 700,
        ESC说明: str = "关闭建造菜单",
    ) -> None:
        """关闭前先用新帧复核菜单是否仍开着，走正常带护栏点击关闭 X，失败再走安全 ESC。"""
        if getattr(self, "_建造菜单中断原因", ""):
            # 断线/维护弹窗遮挡时不能点 X 也不能发 ESC（ESC 会触发退出游戏确认）。
            return
        try:
            识别菜单 = getattr(self, "_识别建造菜单", None)
            if callable(识别菜单):
                try:
                    结果 = 识别菜单(上下文)
                except TypeError:
                    结果 = 识别菜单()
            else:
                结果 = self._公共_识别建造菜单(上下文)
        except Exception as 异常:
            置状态 = getattr(上下文, "置脚本状态", None)
            if callable(置状态):
                置状态(f"{ESC说明}：识别建造菜单异常，未关闭（{type(异常).__name__}: {异常}）")
            return
        if not self._建造菜单任意标签已打开(结果):
            # OCR 为空或读花时，再做一次视觉红 X 复核：若抽屉实际仍展开，直接点右上红 X 关闭
            try:
                获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
                识别器 = 获取识别器() if callable(获取识别器) else None
                最新图 = self._公共_取最新画面兼容(上下文)
                关闭框 = (
                    识别器.定位建造菜单关闭按钮(最新图)
                    if 识别器 is not None and 最新图 is not None
                    else None
                )
                if 关闭框 is not None:
                    cx = round((关闭框[0] + 关闭框[2]) / 2.0)
                    cy = round((关闭框[1] + 关闭框[3]) / 2.0)
                    上下文.点击(cx, cy, 延时=关闭延时, 是否精确点击=True)
            except Exception:
                记录当前异常()
            return
        定位关闭点 = getattr(self, "_定位建造菜单关闭点", None)
        if callable(定位关闭点):
            try:
                关闭点 = 定位关闭点(上下文, 结果)
            except TypeError:
                关闭点 = 定位关闭点(结果)
        else:
            关闭点 = self._公共_定位建造菜单关闭点(上下文, 结果)
        if 关闭点 is not None:
            确认页面 = self._公共_确认建造菜单面板可关闭(上下文)
            if 确认页面 in {"主世界主页", "夜世界主页"}:
                置状态 = getattr(上下文, "置脚本状态", None)
                if callable(置状态):
                    置状态(f"建造菜单已关闭并回到{确认页面}，无需点击关闭按钮")
                return
            if 上下文.点击(关闭点[0], 关闭点[1], 延时=关闭延时, 是否精确点击=True) is not False:
                return
            # rc186（16:11:44）：关闭 X 点击在关抽屉过渡帧被护栏阻断后，抽屉往往已自动
            # 收起回到主/夜世界主页；此时再兜底调用安全返回键会被拒绝并置 页面恢复失败=True。
            # 仅在点击关闭 X 未放行后复核当前页面：若已回到主/夜世界主页则直接安全返回。
            已回主页 = self._公共_建造菜单已回主页(上下文, 允许短暂复核=True)
            if 已回主页:
                置状态 = getattr(上下文, "置脚本状态", None)
                if callable(置状态):
                    置状态(f"建造菜单已关闭并回到{已回主页}，无需发送安全返回键")
                return
        else:
            已回主页 = self._公共_建造菜单已回主页(上下文, 允许短暂复核=True)
            if 已回主页:
                置状态 = getattr(上下文, "置脚本状态", None)
                if callable(置状态):
                    置状态(f"建造菜单已关闭并回到{已回主页}，无需发送安全返回键")
                return
        安全返回键 = getattr(上下文, "安全返回键", None)
        if callable(安全返回键):
            安全返回键(ESC说明, 已确认可关闭面板=True)
            return
        if 关闭点 is None:
            上下文.点击(*self.建造菜单关闭按钮, 延时=关闭延时, 是否精确点击=True)

    def _公共_快速滑动建造菜单(
        self,
        上下文,
        起点坐标: tuple[int, int],
        终点坐标: tuple[int, int],
        时长毫秒: int = 420,
        *,
        保活说明: str = "刷墙建造菜单等待静止",
    ) -> None:
        """建造菜单滑动并等待惯性完全停止，避免因列表滑行导致点击偏移。"""
        停止事件 = getattr(上下文, "停止事件", None)
        if 停止事件 is not None and 停止事件.is_set():
            return
        # 设备直连滑动不经过点击护栏；滑动前必须先排除断线/维护弹窗。
        if self._公共_检测建造菜单中断弹窗(上下文):
            return
        鼠标 = getattr(上下文, "鼠标", None)
        设备 = getattr(鼠标, "_设备", None) if 鼠标 is not None else None
        滑动 = getattr(设备, "滑动", None)
        if callable(滑动):
            获取锁 = getattr(鼠标, "_获取锁", None)
            锁 = 获取锁() if callable(获取锁) else None
            if 锁 is not None:
                锁.acquire()
            try:
                if 停止事件 is None or not 停止事件.is_set():
                    滑动(
                        (int(起点坐标[0]), int(起点坐标[1])),
                        (int(终点坐标[0]), int(终点坐标[1])),
                        int(时长毫秒),
                    )
            finally:
                if 锁 is not None:
                    锁.release()
            self._公共_等待建造菜单静止(上下文, 初始等待毫秒=350, 保活说明=保活说明)
            return
        上下文.滑动屏幕(起点坐标, 终点坐标)
        self._公共_等待建造菜单静止(上下文, 初始等待毫秒=350, 保活说明=保活说明)

    def _公共_确认建造菜单条目稳定(
        self,
        上下文,
        条目列表: list[dict],
        *,
        解析函数: Callable[[list], list[dict]],
        静止阈值: float = 1.5,
        保活说明: str = "刷墙建造菜单等待静止",
    ) -> list[dict]:
        """点击前复核建造菜单是否仍与 OCR 帧一致；若仍在移动则等静止后重 OCR。"""
        当前条目 = list(条目列表 or [])
        for _ in range(2):
            if not 当前条目:
                return []
            参考ROI = getattr(self, "_最近建造菜单帧ROI", None)
            if 参考ROI is None:
                return 当前条目
            try:
                最新帧 = self._公共_取最新画面兼容(上下文)
                最新ROI = self._提取建造菜单ROI(最新帧)
            except Exception:
                记录当前异常()
                return 当前条目
            if 最新ROI is None:
                return 当前条目
            if self._建造菜单ROI帧差(参考ROI, 最新ROI) <= 静止阈值:
                return 当前条目
            # 列表仍在位移：等待彻底静止并用最新鲜一帧重新 OCR，绝不沿用旧坐标
            self._公共_等待建造菜单静止(上下文, 初始等待毫秒=220, 保活说明=保活说明)
            识别菜单 = getattr(self, "_识别建造菜单", None)
            if callable(识别菜单):
                try:
                    新结果 = 识别菜单(上下文)
                except TypeError:
                    新结果 = 识别菜单()
            else:
                新结果 = self._公共_识别建造菜单(上下文)
            当前条目 = 解析函数(新结果)
        return 当前条目

    @classmethod
    def _公共_文本包含危险词(cls, 文本) -> str | None:
        规范 = _规范文本(文本)
        if not 规范:
            return None
        for 词 in cls.建造菜单危险词:
            规范词 = _规范文本(词)
            if 规范词 and 规范词 in 规范:
                return 词
        for 规范词 in _危险词_规范:
            if 规范词 and 规范词 in 规范:
                return 规范词
        return 匹配商店付费危险词(文本)

    # rc268：英雄装备里有三件名字带「宝石」（狂暴宝石、皇家宝石、生命宝石），「英雄装备」页
    # 一打开就被当成宝石危险页关掉，装备升级从来没成功过（12/18 06:33 OCR 读成「星家宝石」）。
    # 只放过列表名字那一栏里、后三个字和这三件对得上的短文字；「使用宝石」这类照拦。
    _装备名宝石尾 = ("暴宝石", "家宝石", "命宝石", "暴寶石", "家寶石", "命寶石")

    @classmethod
    def _是装备名里的宝石(cls, 项) -> bool:
        文 = _规范文本(项[1])
        if not (3 <= len(文) <= 5) or not any(文.endswith(尾) for 尾 in cls._装备名宝石尾):
            return False
        try:
            框 = 项[0]
            xs = [float(点[0]) for 点 in 框]
            cx = (min(xs) + max(xs)) / 2.0
        except (TypeError, ValueError, IndexError):
            return False
        return 600 <= cx <= 730

    _安全建筑宝石名 = ("宝石矿井", "寶石礦井", "gemmine")

    @classmethod
    def _是安全建筑名里的宝石(cls, 项) -> bool:
        """rc317：夜世界 6 本建造菜单首屏会出现正常建筑「宝石矿井」，不能因含「宝石」把整个抽屉当危险页关掉。

        严格限定为抽屉左侧名称列（585<=cx<=735）中的精确建筑名「宝石矿井/gemmine」；
        「使用宝石」「购买宝石」「宝石」等消费词一律继续拦截。
        """
        文 = _规范文本(项[1])
        if 文 not in cls._安全建筑宝石名:
            return False
        try:
            框 = 项[0]
            xs = [float(点[0]) for 点 in 框]
            cx = (min(xs) + max(xs)) / 2.0
        except (TypeError, ValueError, IndexError):
            return False
        return 585 <= cx <= 735

    @classmethod
    def _是待摆放的免费(cls, 项) -> bool:
        """蓝色「[新] 城墙×10　免费」：还没摆出来的墙，价格栏写「免费」，不是促销。

        12/22 夜世界 6 本：菜单第 2 屏有这一行，整个扫描当场中止，后面的时光钟楼、普通城墙、
        最底下 180 万金币就能升的建筑大师大本营全翻不到，大师闲着、金币满了 11 个小时。
        只放过价格栏里单独的「免费」两个字；这一行本身仍然不点（见「新」角标过滤）。
        """
        if _规范文本(项[1]) not in ("免费", "免費"):
            return False
        try:
            框 = 项[0]
            xs = [float(点[0]) for 点 in 框]
            ys = [float(点[1]) for 点 in 框]
            cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
        except (TypeError, ValueError, IndexError):
            return False
        return 755 <= cx <= 795 and 42 <= cy <= 545

    @classmethod
    def _公共_包含危险词(cls, ocr结果, *, 排除右侧商店HUD: bool = True) -> str | None:
        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            命中 = cls._公共_文本包含危险词(项[1])
            if 命中 is not None and (
                cls._是装备名里的宝石(项) or cls._是安全建筑名里的宝石(项) or cls._是待摆放的免费(项)
            ):
                continue
            if 命中 is not None:
                if 排除右侧商店HUD and _规范文本(项[1]) == "商店":
                    try:
                        框 = 项[0]
                        xs = [float(点[0]) for 点 in 框]
                        ys = [float(点[1]) for 点 in 框]
                        cx = (min(xs) + max(xs)) / 2.0
                        cy = (min(ys) + max(ys)) / 2.0
                        if cx >= 715 and 280 <= cy <= 365:
                            continue
                    except (TypeError, ValueError, IndexError):
                        pass
                return 命中
        return None


class 建造菜单助手(建造菜单公共Mixin):
    """给不继承 Mixin 的任务（研究、战宠）用的建造菜单助手。

    Mixin 里的识别/关闭需要 ``ocr引擎``；裸的 ``建造菜单公共Mixin()`` 没有，
    关闭菜单时会抛异常被吞掉，菜单就一直开着（2026-12-11 实测：战宠忙碌
    跳过后菜单没关，下一个任务找不到主页进入安全待命）。这里借用宿主任务
    的 OCR 引擎。
    """

    def __init__(self, 宿主任务=None):
        self._宿主任务 = 宿主任务

    @property
    def ocr引擎(self):
        宿主 = self._宿主任务
        if 宿主 is None:
            raise AttributeError("建造菜单助手没有宿主任务，无法 OCR")
        引擎 = getattr(宿主, "ocr引擎", None)
        if callable(引擎):
            return 引擎
        获取ocr = getattr(宿主, "获取OCR引擎", None)
        if callable(获取ocr):
            return 获取ocr()
        上下文 = getattr(宿主, "上下文", None)
        if 上下文 is not None:
            引擎 = getattr(上下文, "ocr引擎", None)
            if callable(引擎):
                return 引擎
            获取ocr = getattr(上下文, "获取OCR引擎", None)
            if callable(获取ocr):
                return 获取ocr()
        raise AttributeError(f"{type(宿主).__name__} 没有可用的 ocr引擎 / 获取OCR引擎()")


"""夜世界资源满仓时通过建造菜单自动升级夜世界城墙。

严守游戏安全红线：
- 只在已确认夜世界主页时操作；
- 升级按钮与二次确认按钮全部经 ``升级安全识别.定位安全升级按钮`` 校验，
  绝不点击任何宝石、立即完成、购买、跳过、加速、礼包或商店按钮；
- 建造菜单每轮滚动调用 ``上下文.保活心跳``，避免触及 60 秒心跳上限。
"""

from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import re
import time

import cv2
import numpy as np

from 任务流程.世界跳转.新版界面坐标 import (
    主世界建造菜单,
    新版工人计数OCR区域,
    锚定,
)
from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.建造菜单公共 import (
    建造菜单公共Mixin,
    写入满墙记忆,
    清除满墙记忆,
)
from 任务流程.基础任务框架 import 基础任务, 任务上下文
from 任务流程.建筑升级.升级安全识别 import (
    _规范文本,
    _货币词_规范,
    定位安全升级按钮,
)
from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
from 任务流程.夜世界.更新夜世界账号资源状态 import 更新夜世界资源状态任务
from 工具包.工具函数 import 夜世界资源满仓状态


from 任务流程.建筑升级.升级安全识别 import _危险词_规范 as _危险词_规范  # noqa: F401  # 兼容旧模块导入路径
class 升级夜世界城墙任务(建造菜单公共Mixin, 基础任务):
    """夜世界满仓时通过建筑大师建造菜单安全升级夜世界城墙。"""

    建造按钮 = 主世界建造菜单
    建造菜单确认最小文本数 = 2
    墙体关键词 = ("城墙", "城牆", "围墙", "围牆", "wall", "walls")
    升级按钮标签 = frozenset({"升级", "升級", "金币", "金幣", "圣水", "聖水"})
    确认按钮标签 = frozenset({"升级", "升級", "确认", "確認", "金币", "金幣", "圣水", "聖水"})

    # 800×600 逻辑画布上，底部双货币升级卡片（左金币、右圣水）与单卡兜底区域。
    金币按钮区域 = (390, 455, 528, 575)
    金币费用区域 = (385, 390, 528, 535)
    圣水按钮区域 = (528, 455, 670, 575)
    圣水费用区域 = (528, 390, 675, 535)
    单卡按钮区域 = (420, 455, 580, 575)
    单卡费用区域 = (395, 390, 585, 535)
    二次确认按钮区域 = (440, 455, 660, 585)
    二次确认费用区域 = (380, 360, 670, 555)

    def __init__(
        self,
        上下文: 任务上下文,
        *,
        最大升级块数: int = 0,
        优先货币: str | None = None,
        历史峰值: dict | None = None,
        大厅等级=None,
        满仓阈值比例: int = 98,
        停止阈值比例: int | None = None,
    ):
        super().__init__(上下文)
        try:
            原始块数 = int(最大升级块数)
        except (TypeError, ValueError):
            原始块数 = 0
        # 0 表示不限块数，一直刷到资源不足/无墙/无建筑大师为止（单轮硬安全上限 200 防死循环）
        self.最大升级块数 = 200 if 原始块数 <= 0 else max(1, min(200, 原始块数))
        self.优先货币 = 优先货币  # "金币" / "圣水" / None
        self.历史峰值 = 历史峰值
        self.大厅等级 = 大厅等级
        self.满仓阈值比例 = 满仓阈值比例
        self.停止阈值比例 = self._解析停止阈值比例(上下文, 停止阈值比例, 满仓阈值比例)

        self.已升级块数 = 0
        self.无可用建筑大师 = False
        self.未找到城墙 = False
        self.安全中止 = False

    def _保活(self, 说明: str) -> None:
        保活 = getattr(self.上下文, "保活心跳", None)
        if callable(保活):
            保活(说明)

    def _是否已停止(self) -> bool:
        停止事件 = getattr(self.上下文, "停止事件", None)
        return bool(停止事件 is not None and 停止事件.is_set())

    def _确认夜世界主页(self) -> bool:
        识别 = getattr(self.上下文, "识别点击画面", None)
        if not callable(识别):
            return True
        try:
            页面 = 识别(强制=True)
        except Exception as 异常:
            self.上下文.置脚本状态(f"夜世界刷墙页面确认失败：{异常}")
            return False
        页面名 = str(getattr(页面, "页面", "") or "")
        世界名 = str(getattr(页面, "世界", "") or "")
        if 页面名 == "夜世界主页" or 世界名 == "夜世界":
            return True
        self.上下文.置脚本状态(
            f"夜世界刷墙前未确认夜世界主页（当前：{页面名 or '未知'}/{世界名 or '未知'}），安全跳过"
        )
        return False

    def _检查建筑大师空闲(self) -> bool | None:
        """快速读取右下角建筑大师计数；返回 False 表示确认全忙，None 表示无法确认。"""
        try:
            区域 = 锚定(新版工人计数OCR区域)
            结果 = self.执行OCR识别(区域)
            空闲, 总数 = 更新工人状态任务.解析工人计数(结果, 区域[0], None, 取最左=True)
            if 0 <= 空闲 <= 总数 <= 2 and 总数 > 0:
                if 空闲 <= 0:
                    self.上下文.置脚本状态(
                        f"夜世界建筑大师全部忙碌（{空闲}/{总数}），跳过刷墙"
                    )
                    self.无可用建筑大师 = True
                    return False
                return True
        except Exception:
            记录当前异常()
        return None

    def _获取建造菜单最新画面(self):
        return self._公共_获取建造菜单最新画面(self.上下文)

    def _提取建造菜单ROI(self, 图像):
        return self._公共_提取建造菜单ROI(图像)

    def _等待建造菜单静止(
        self,
        *,
        初始等待毫秒: int = 350,
        最大复检次数: int = 4,
        复检间隔毫秒: int = 180,
        静止阈值: float = 1.5,
    ) -> bool:
        return self._公共_等待建造菜单静止(
            self.上下文,
            初始等待毫秒=初始等待毫秒,
            最大复检次数=最大复检次数,
            复检间隔毫秒=复检间隔毫秒,
            静止阈值=静止阈值,
            保活说明="夜世界刷墙建造菜单等待静止",
        )

    def _识别建造菜单(self, *, 屏幕图像=None) -> list:
        return self._公共_识别建造菜单(
            self.上下文,
            屏幕图像=屏幕图像,
            失败日志前缀="夜世界建造菜单OCR失败",
        )

    @classmethod
    def _解析夜世界城墙条目(cls, ocr结果) -> list[dict]:
        """仅接受 OCR 明确识别为城墙/城牆/围墙/wall 且坐标在建造菜单内的条目。"""
        左, 上, 右, 下 = cls.建造菜单区域
        候选 = 城墙升级任务.解析建造菜单城墙条目(ocr结果, 仅限明确城墙词=True)
        return [
            项
            for 项 in 候选
            if 左 <= 项["坐标"][0] <= 右 and 上 <= 项["坐标"][1] <= 下
        ]

    def _点击建造菜单安全点(self, x: int, y: int, 延时: int = 700) -> bool:
        return self._公共_点击建造菜单安全点(self.上下文, x, y, 延时=延时)

    def _定位建造菜单关闭点(self, ocr结果) -> tuple[int, int] | None:
        return self._公共_定位建造菜单关闭点(self.上下文, ocr结果)

    def _确认建造菜单面板可关闭(self) -> None:
        self._公共_确认建造菜单面板可关闭(self.上下文)

    def _关闭建造菜单(self) -> None:
        self._公共_关闭建造菜单(
            self.上下文,
            关闭延时=600,
            ESC说明="关闭夜世界建造菜单",
        )

    def _快速滑动建造菜单(
        self,
        起点坐标: tuple[int, int],
        终点坐标: tuple[int, int],
        时长毫秒: int = 420,
    ) -> None:
        self._公共_快速滑动建造菜单(
            self.上下文,
            起点坐标,
            终点坐标,
            时长毫秒=时长毫秒,
            保活说明="夜世界刷墙建造菜单等待静止",
        )

    def _确认建造菜单条目稳定(
        self,
        条目列表: list[dict],
        *,
        静止阈值: float = 1.5,
    ) -> list[dict]:
        return self._公共_确认建造菜单条目稳定(
            self.上下文,
            条目列表,
            解析函数=self._解析夜世界城墙条目,
            静止阈值=静止阈值,
            保活说明="夜世界刷墙建造菜单等待静止",
        )

    def _挑一组墙(self, 条目: list[dict]) -> dict:
        """满了才来刷，一块要 20 秒：买得起的里面挑最贵的，别拿两千一块的去消耗一百多万。"""
        余额 = 0
        try:
            资源 = self._读取最新夜世界资源() or {}
            余额 = max(int(资源.get("金币") or 0), int(资源.get("圣水") or 0))
        except Exception:
            记录当前异常()
        买得起 = [项 for 项 in 条目 if 项.get("费用") and int(项["费用"]) <= 余额]
        return max(买得起, key=lambda 项: int(项["费用"])) if 买得起 else 条目[0]

    def 通过建造菜单选中夜世界城墙(self) -> bool:
        """打开夜世界建造菜单，滚动查找并点击最便宜的城墙分组。"""
        self.上下文.置脚本状态("夜世界满仓刷墙：打开建造菜单查找城墙")
        self._本次选中分组 = None
        self._已跳过拒绝分组 = False
        self._公共_重置建造菜单中断()
        按钮点 = 锚定(self.建造按钮)
        if self.上下文.点击(按钮点[0], 按钮点[1], 延时=900, 是否精确点击=True) is False:
            return False
        try:
            结果 = self._识别建造菜单()
        except Exception as 异常:
            self.上下文.置脚本状态(f"夜世界建造菜单识别异常，取消写入满墙记忆：{异常}")
            self._关闭建造菜单()
            return False
        if not self._建造菜单任意标签已打开(结果):
            self.上下文.置脚本状态("夜世界建造菜单未确认打开，安全停止刷墙")
            return False
        if not self._确认建造菜单目标标签(结果, "建筑和英雄"):
            from 任务流程.世界跳转.新版界面坐标 import 获取建造菜单标签坐标

            建筑标签 = 获取建造菜单标签坐标("建筑和英雄", 夜世界=True)
            if 建筑标签 is not None and self.上下文.点击(建筑标签[0], 建筑标签[1], 延时=700, 是否精确点击=True) is not False:
                try:
                    结果 = self._识别建造菜单()
                except Exception:
                    记录当前异常()
                    结果 = []
            if not self._确认建造菜单目标标签(结果, "建筑和英雄"):
                self.上下文.置脚本状态("夜世界建造菜单未停在建筑和英雄标签，安全关闭且不写入满墙记忆")
                self._关闭建造菜单()
                return False
        最新帧 = self._公共_获取建造菜单最新画面(self.上下文)
        if self._建造菜单过滤器已激活(最新帧, 结果):
            self.上下文.置脚本状态("检测到夜世界建造菜单过滤器处于激活态，拒绝扫描与写入24h满墙记忆")
            self._关闭建造菜单()
            return False

        上次文本 = None
        已扫完列表 = False
        for _ in range(self.建造菜单最大滑动次数 + 1):
            if self._是否已停止():
                self._关闭建造菜单()
                return False
            self._保活("夜世界刷墙建造菜单搜索")
            # 断线弹窗下 OCR 文本可能“不再变化”，若继续会被误判为已扫完
            # 列表并写入 24h 满墙记忆；必须先排除并立即中止。
            if self._公共_检测建造菜单中断弹窗(self.上下文):
                return False
            当前文本 = tuple(
                str(项[1]).strip()
                for 项 in (结果 or [])
                if isinstance(项, (list, tuple)) and len(项) >= 2 and str(项[1] or "").strip()
            )
            if not 当前文本:
                self.上下文.置脚本状态("夜世界建造菜单 OCR 结果为空，中止扫描且不写入满墙记忆")
                break
            条目 = self._解析夜世界城墙条目(结果)
            if 条目:
                if max(项["坐标"][1] for 项 in 条目) > 470:
                    self._快速滑动建造菜单((692, 420), (692, 280), 时长毫秒=350)
                    self._保活("夜世界刷墙建造菜单微调")
                    try:
                        结果 = self._识别建造菜单()
                    except Exception as 异常:
                        self.上下文.置脚本状态(f"夜世界建造菜单微调后识别异常，中止扫描：{异常}")
                        break
                    条目 = self._解析夜世界城墙条目(结果)
                    if not 条目:
                        # 严禁沿用滚动前的旧坐标（旧坐标此时可能已对应下方建筑如弹射陷阱）
                        当前文本 = tuple(
                            str(项[1]).strip()
                            for 项 in (结果 or [])
                            if isinstance(项, (list, tuple)) and len(项) >= 2 and str(项[1] or "").strip()
                        )
                        if not 当前文本:
                            self.上下文.置脚本状态("夜世界建造菜单微调后 OCR 为空，中止扫描且不写入满墙记忆")
                            break
                        上次文本 = 当前文本
                        continue
                条目 = self._确认建造菜单条目稳定(条目)
                if not 条目:
                    上次文本 = 当前文本
                    continue
                可选条目 = self._过滤已拒绝分组(条目)
                if not 可选条目:
                    # 本屏城墙分组 24h 内都被面板安全识别拒绝过：不点，继续向下找。
                    self._已跳过拒绝分组 = True
                    if 当前文本 == 上次文本:
                        已扫完列表 = True
                        break
                    上次文本 = 当前文本
                    self._快速滑动建造菜单((692, 500), (692, 140), 时长毫秒=420)
                    try:
                        结果 = self._识别建造菜单()
                    except Exception as 异常:
                        self.上下文.置脚本状态(f"夜世界建造菜单滚动后识别异常，中止扫描且不写入满墙记忆：{异常}")
                        break
                    continue
                目标 = self._挑一组墙(可选条目)
                目标文本 = str(目标.get("文本", ""))
                if self._文本包含危险词(目标文本) is not None:
                    self._触发安全中止并退出危险弹窗("夜世界建造菜单候选命中危险词，取消点击")
                    self._关闭建造菜单()
                    return False
                self.上下文.置脚本状态(
                    f"夜世界建造菜单找到城墙：{目标文本}（费用 {目标.get('费用') or '未知'}，坐标={目标['坐标']}）"
                )
                # rc185：跨山洞飞行到二区城墙动画需 1.2~1.5s，延时提高至 1600ms，
                # 关闭抽屉后最多复核 2 次确认抽屉彻底收起。
                if not self._点击建造菜单安全点(*目标["坐标"], 延时=1600):
                    return False
                self._本次选中分组 = self._分组记忆键(目标)
                for 关闭尝试 in range(2):
                    self._关闭建造菜单()
                    if self._是否已停止() or getattr(self.上下文, "页面恢复失败", False):
                        return False
                    try:
                        复核图 = self._获取建造菜单最新画面()
                        if 复核图 is None:
                            break
                        if self._建造菜单任意标签已打开(self._识别建造菜单(屏幕图像=复核图)):
                            if 关闭尝试 == 0:
                                self.上下文.脚本延时(600)
                                continue
                    except Exception:
                        记录当前异常()
                        break
                    break
                return True
            if 当前文本 == 上次文本:
                已扫完列表 = True
                break
            上次文本 = 当前文本
            self._快速滑动建造菜单((692, 500), (692, 140), 时长毫秒=420)
            try:
                结果 = self._识别建造菜单()
            except Exception as 异常:
                self.上下文.置脚本状态(f"夜世界建造菜单滚动后识别异常，中止扫描且不写入满墙记忆：{异常}")
                break

        if 已扫完列表 and getattr(self, "_已跳过拒绝分组", False):
            # 剩下的分组都在拒绝记忆里：不是“满墙”，不写 24h 满墙记忆。
            self.上下文.置脚本状态("夜世界建造菜单剩余城墙分组 24h 内均被安全识别拒绝过，本轮跳过刷墙")
        elif 已扫完列表:
            self.上下文.置脚本状态("夜世界建造菜单中未找到可升级城墙（可能已全部满级）")
            self.未找到城墙 = True
        self._关闭建造菜单()
        return False

    # rc183：面板安全识别拒绝过的城墙分组（建造菜单文本+费用）记 24h，下次扫描跳过，
    # 避免每轮都点开同一组再被拒（实机每轮白耗约 40-80 秒）。记忆只会让机器人“少点”，
    # 绝不放宽任何点击护栏：未记忆的分组仍走完整的面板安全识别。
    拒绝分组记忆状态键 = "夜世界拒绝城墙分组记忆"
    拒绝分组记忆有效秒 = 24 * 3600.0
    未确认城墙冷却秒 = 60 * 60.0
    未确认城墙本轮阈值 = 2
    未确认城墙跨轮阈值 = 3
    拒绝分组记忆上限 = 20
    本轮临时跳过最大重试次数 = 3
    _本次选中分组: str | None = None
    _拒绝原因为临时 = False
    _刚记住拒绝分组 = False
    _刚临时跳过分组 = False
    _已跳过拒绝分组 = False
    _需要二区原地重选城墙 = False

    @staticmethod
    def _分组记忆键(条目: dict) -> str | None:
        文本 = re.sub(r"\s+", "", str(条目.get("文本", "") or ""))
        费用 = 条目.get("费用")
        if not 文本 or 费用 in (None, "", 0):
            return None
        return f"{文本}|{费用}"

    def _读取拒绝分组记忆(self) -> dict[str, float | dict]:
        数据库 = getattr(self.上下文, "数据库", None)
        获取状态 = getattr(数据库, "获取最新完整状态", None)
        if not callable(获取状态):
            return {}
        try:
            数据 = getattr(获取状态(), "状态数据", None)
            记忆 = 数据.get(self.拒绝分组记忆状态键) if isinstance(数据, dict) else None
            条目 = 记忆.get("条目") if isinstance(记忆, dict) else None
            if not isinstance(条目, dict):
                return {}
            现在 = time.time()
            有效表: dict[str, float | dict] = {}
            for 键, 值 in 条目.items():
                if isinstance(值, dict):
                    时间戳 = 值.get("时间")
                    有效秒 = float(值.get("有效秒", self.拒绝分组记忆有效秒) or self.拒绝分组记忆有效秒)
                    if isinstance(时间戳, (int, float)) and 0 <= 现在 - float(时间戳) < 有效秒:
                        有效表[str(键)] = {"时间": float(时间戳), "有效秒": 有效秒}
                elif isinstance(值, (int, float)) and 0 <= 现在 - float(值) < self.拒绝分组记忆有效秒:
                    有效表[str(键)] = float(值)
            return 有效表
        except Exception:
            记录当前异常()
            return {}

    def _记住拒绝分组(self, 键: str | None, *, 有效秒: float | None = None, 原因说明: str = "") -> None:
        if not 键:
            return
        数据库 = getattr(self.上下文, "数据库", None)
        更新状态 = getattr(数据库, "更新状态", None)
        if not callable(更新状态):
            return
        记忆 = self._读取拒绝分组记忆()
        现在 = time.time()
        if 有效秒 is None:
            记忆[键] = 现在
            时长文案 = "24 小时"
        else:
            实际有效秒 = max(60.0, float(有效秒))
            记忆[键] = {"时间": 现在, "有效秒": 实际有效秒}
            时长文案 = f"{max(1, int(round(实际有效秒 / 60.0)))} 分钟"
        if len(记忆) > self.拒绝分组记忆上限:
            def _取时间戳(项):
                值 = 项[1]
                return float(值.get("时间", 0.0)) if isinstance(值, dict) else float(值)
            记忆 = dict(sorted(记忆.items(), key=_取时间戳)[-self.拒绝分组记忆上限:])
        try:
            更新状态(self.拒绝分组记忆状态键, {"条目": 记忆})
            self._刚记住拒绝分组 = True
            前缀 = 原因说明 or "被安全识别拒绝的夜世界城墙分组"
            self.上下文.置脚本状态(f"已记住{前缀}『{键}』，{时长文案}内扫描时跳过")
        except Exception:
            记录当前异常()

    @staticmethod
    def _提取底部操作条OCR摘要(ocr结果) -> str:
        """提取 y>=360 底部操作条区 OCR 摘要，便于实机确认未命中城墙标题的真实原因。"""
        片段: list[str] = []
        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            文本 = str(项[1] or "").strip()
            if not 文本:
                continue
            try:
                框 = 项[0]
                ys = [float(点[1]) for 点 in 框]
                cy = (min(ys) + max(ys)) / 2.0 if ys else 0.0
            except (TypeError, ValueError, IndexError):
                cy = 0.0
            if cy >= 360:
                片段.append(f"{文本}@{int(round(cy))}")
        return "|".join(片段[:12]) if 片段 else "无"

    def _记录未确认城墙失败(self, 键: str | None) -> bool:
        """累计本轮/跨轮未确认是城墙的失败次数；达阈值自动写入 60 分钟短期冷却记忆。"""
        if not 键:
            return False
        本轮表 = getattr(self, "_本轮未确认城墙计数", None)
        if not isinstance(本轮表, dict):
            本轮表 = {}
            self._本轮未确认城墙计数 = 本轮表
        本轮次数 = int(本轮表.get(键, 0) or 0) + 1
        本轮表[键] = 本轮次数

        跨轮表 = getattr(self.上下文, "_夜世界城墙未确认跨轮计数", None)
        if not isinstance(跨轮表, dict):
            跨轮表 = {}
            try:
                self.上下文._夜世界城墙未确认跨轮计数 = 跨轮表
            except Exception:
                记录当前异常()
        跨轮次数 = int(跨轮表.get(键, 0) or 0) + 1
        跨轮表[键] = 跨轮次数

        if 本轮次数 >= self.未确认城墙本轮阈值 or 跨轮次数 >= self.未确认城墙跨轮阈值:
            跨轮表[键] = 0
            self._记住拒绝分组(
                键,
                有效秒=self.未确认城墙冷却秒,
                原因说明=f"连续未确认是城墙的夜世界分组（本轮{本轮次数}次/跨轮{跨轮次数}次）",
            )
            return True
        return False

    def _过滤已拒绝分组(self, 条目列表: list[dict]) -> list[dict]:
        记忆 = self._读取拒绝分组记忆()
        本轮临时跳过 = getattr(self, "_本轮临时跳过分组", None) or set()
        if not 记忆 and not 本轮临时跳过:
            return list(条目列表)
        保留 = []
        for 项 in 条目列表:
            键 = self._分组记忆键(项)
            if 键 is not None and 键 in 记忆:
                self.上下文.置脚本状态(f"夜世界城墙分组『{键}』24h 内被安全识别拒绝过，跳过")
                continue
            if 键 is not None and 键 in 本轮临时跳过:
                self.上下文.置脚本状态(f"夜世界城墙分组『{键}』本轮因余额/满仓货币不匹配临时跳过")
                continue
            保留.append(项)
        return 保留

    @classmethod
    def _文本包含危险词(cls, 文本) -> str | None:
        return cls._公共_文本包含危险词(文本)

    @classmethod
    def _包含危险词(cls, ocr结果) -> str | None:
        return cls._公共_包含危险词(ocr结果, 排除右侧商店HUD=True)

    def _触发安全中止并退出危险弹窗(self, 原因: str) -> None:
        """命中危险词时安全退出弹窗并锁住本轮刷墙，禁止额外点击。"""
        self.安全中止 = True
        self.上下文.刷墙安全中止 = True
        self.上下文.置脚本状态(原因)
        检查危险页 = getattr(self.上下文, "检查宝石商店危险页面", None)
        已拦截 = False
        if callable(检查危险页):
            原确认中 = getattr(self.上下文, "_城墙升级确认中", False)
            try:
                self.上下文._城墙升级确认中 = False
                已拦截 = bool(检查危险页(强制=True))
            except Exception as 异常:
                self.上下文.置脚本状态(f"夜世界刷墙安全退出危险弹窗异常，保留当前画面：{异常}")
            finally:
                self.上下文._城墙升级确认中 = 原确认中
        if not 已拦截:
            安全返回键 = getattr(self.上下文, "安全返回键", None)
            if callable(安全返回键):
                try:
                    安全返回键("夜世界刷墙危险弹窗安全退出", 已确认可关闭面板=True)
                except Exception as 异常:
                    self.上下文.置脚本状态(f"夜世界刷墙安全返回键退出失败：{异常}")

    @staticmethod
    def _解析城墙等级(ocr结果) -> int | None:
        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            文本 = str(项[1] or "").replace(" ", "")
            if not 城墙升级任务.文本是否城墙(文本):
                continue
            匹配 = re.search(
                r"(?:第)?(\d{1,2})\s*[级級]|lv\.?\s*(\d{1,2})|level\s*(\d{1,2})",
                文本,
                re.IGNORECASE,
            )
            if 匹配:
                for 组 in 匹配.groups():
                    if 组 is not None:
                        return int(组)
        return None

    @staticmethod
    def _是确认弹窗文本(ocr结果) -> bool:
        合并文本 = "".join(
            _规范文本(项[1])
            for 项 in (ocr结果 or [])
            if isinstance(项, (list, tuple)) and len(项) >= 2
        )
        if any(词 in 合并文本 for 词 in ("将城墙升至", "城墙升至", "upgradewall")):
            return True
        return "确定升至" in 合并文本 and ("城墙" in 合并文本 or "围墙" in 合并文本 or "wall" in 合并文本)

    @staticmethod
    def _解析费用区域货币与金额(
        ocr结果,
        费用区域: tuple[int, int, int, int],
    ) -> tuple[str | None, int | None]:
        货币映射 = {"gold": "金币", "elixir": "圣水"}
        命中货币: set[str] = set()
        金额列表: list[int] = []
        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            try:
                框 = 项[0]
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                if not xs or not ys:
                    continue
                cx = (min(xs) + max(xs)) / 2
                cy = (min(ys) + max(ys)) / 2
            except (TypeError, ValueError, IndexError):
                continue
            if not (费用区域[0] <= cx <= 费用区域[2] and 费用区域[1] <= cy <= 费用区域[3]):
                continue
            规范 = _规范文本(项[1])
            for 类型, 词组 in _货币词_规范.items():
                if 类型 in 货币映射 and any(词 in 规范 for 词 in 词组):
                    命中货币.add(货币映射[类型])
            数字 = re.sub(r"\D", "", 规范)
            if len(数字) >= 3:
                try:
                    金额列表.append(int(数字))
                except ValueError:
                    pass
        货币 = next(iter(命中货币)) if len(命中货币) == 1 else None
        金额 = max(金额列表) if 金额列表 else None
        return 货币, 金额

    def _已确认升级变化(
        self,
        验证OCR,
        升级前等级: int | None = None,
        升级前资源: dict | None = None,
    ) -> bool:
        升级后等级 = self._解析城墙等级(验证OCR)
        if (
            升级前等级 is not None
            and 升级后等级 is not None
            and 升级后等级 > 升级前等级
        ):
            return True
        if isinstance(升级前资源, dict):
            升级后资源 = self._读取最新夜世界资源()
            if isinstance(升级后资源, dict):
                for 键 in ("金币", "圣水"):
                    前值 = 升级前资源.get(键)
                    后值 = 升级后资源.get(键)
                    if (
                        isinstance(前值, (int, float))
                        and isinstance(后值, (int, float))
                        and 前值 > 0
                        and 后值 < 前值
                    ):
                        return True
        return False

    @classmethod
    def _建筑大师不可用(cls, ocr结果) -> bool:
        if 城墙升级任务._建筑工人不可用(ocr结果):
            return True
        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            文本 = str(项[1] or "").replace(" ", "").lower()
            if ("建筑大师" in 文本 or "建築大師" in 文本 or "奥仔" in 文本 or "奧仔" in 文本) and any(
                词 in 文本 for 词 in ("忙", "占用", "不可用", "busy", "无", "無")
            ):
                return True
        return False

    @staticmethod
    def _鉴定费用图标货币(
        屏幕图像,
        数字框: tuple[float, float, float, float],
    ) -> str | None:
        """对费用数字右侧紧邻图标做 HSV 颜色安全鉴定；见绿色宝石立即拒绝。"""
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim != 3:
            return None
        高, 宽 = 屏幕图像.shape[:2]
        if 高 < 400 or 宽 < 700:
            return None
        _x1, y1, x2, y2 = 数字框
        rx1 = max(0, min(宽 - 1, round(x2 - 4)))
        rx2 = max(rx1 + 1, min(宽, round(x2 + 24)))
        ry1 = max(0, min(高 - 1, round(y1 - 4)))
        ry2 = max(ry1 + 1, min(高, round(y2 + 4)))
        roi = 屏幕图像[ry1:ry2, rx1:rx2]
        if roi.size == 0:
            return None
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
        宝石占比 = float(((h >= 42) & (h <= 85) & (s >= 100) & (v >= 110)).mean())
        if 宝石占比 >= 0.06:
            return None
        金币占比 = float(((h >= 15) & (h <= 38) & (s >= 110) & (v >= 140)).mean())
        圣水占比 = float(((h >= 130) & (h <= 170) & (s >= 90) & (v >= 100)).mean())
        if 金币占比 >= 0.08 and 圣水占比 < 0.05:
            return "金币"
        if 圣水占比 >= 0.08 and 金币占比 < 0.05:
            return "圣水"
        # rc182：二次确认框的大按钮是黄绿色，按钮底色会落进“金币”色相区间，
        # 圣水图标框里因此总混入大量“金币”像素而被拒。紫色只可能来自圣水图标
        # （按钮与金币图标都不含紫色），宝石已在上面先行拒绝，故紫色明显占优即判圣水。
        if 圣水占比 >= 0.20:
            return "圣水"
        return None

    def _通过图标定位安全升级按钮(
        self,
        ocr结果,
        屏幕图像,
        *,
        按钮区域: tuple[int, int, int, int],
        费用区域: tuple[int, int, int, int],
    ) -> tuple[tuple[int, int], str, int] | None:
        """实机升级卡片无“金币/圣水”汉字时，用唯一升级按钮+金额+右侧HSV图标安全鉴定。"""
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim != 3:
            return None
        标签集 = {_规范文本(t) for t in self.升级按钮标签}
        按钮候选 = []
        金额候选 = []
        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            try:
                框 = 项[0]
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                if not xs or not ys:
                    continue
                x1, x2 = min(xs), max(xs)
                y1, y2 = min(ys), max(ys)
                cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            except (TypeError, ValueError, IndexError):
                continue
            规范 = _规范文本(项[1])
            在按钮区 = 按钮区域[0] <= cx <= 按钮区域[2] and 按钮区域[1] <= cy <= 按钮区域[3]
            在费用区 = 费用区域[0] <= cx <= 费用区域[2] and 费用区域[1] <= cy <= 费用区域[3]
            if (在按钮区 or 在费用区) and self._文本包含危险词(项[1]) is not None:
                return None
            if 在按钮区 and 规范 in 标签集:
                按钮候选.append((cx, cy))
            if 在费用区:
                数字 = re.sub(r"\D", "", 规范)
                if len(数字) >= 4:
                    try:
                        金额候选.append((cx, cy, int(数字), (x1, y1, x2, y2)))
                    except ValueError:
                        pass
        if len(按钮候选) != 1:
            return None
        bx, by = 按钮候选[0]
        匹配金额 = [
            项 for 项 in 金额候选
            if abs(项[0] - bx) <= 75 and 0 < (by - 项[1]) <= 125
        ]
        if len(匹配金额) != 1:
            return None
        _mx, _my, 费用金额, 数字框 = 匹配金额[0]
        图标货币 = self._鉴定费用图标货币(屏幕图像, 数字框)
        if 图标货币 not in ("金币", "圣水"):
            return None
        return (round(bx), round(by)), 图标货币, 费用金额

    def _定位夜世界城墙安全升级按钮(
        self,
        ocr结果,
        优先货币: str | None = None,
        当前资源: dict | None = None,
        屏幕图像=None,
    ) -> tuple[tuple[int, int], str] | None:
        """通过 ``定位安全升级按钮`` 在允许的满仓货币卡中定位唯一安全按钮。

        当 ``优先货币`` 不为空（单边满仓）时，绝不回退到未满仓的另一种货币；
        若卡片不含货币汉字（实机仅显示金币/圣水图标），则用 HSV 图标安全鉴定
        （严格拒绝绿色宝石图标）；若当前余额已知，费用超过余额时拒绝点击。
        """
        金卡 = ("金币", self.金币按钮区域, self.金币费用区域)
        水卡 = ("圣水", self.圣水按钮区域, self.圣水费用区域)
        单卡 = ("单货币", self.单卡按钮区域, self.单卡费用区域)
        if 优先货币 == "金币":
            候选顺序 = (金卡, 单卡)
        elif 优先货币 == "圣水":
            候选顺序 = (水卡, 单卡)
        else:
            候选顺序 = (金卡, 水卡, 单卡)

        资源快照 = 当前资源 if isinstance(当前资源, dict) else self._读取最新夜世界资源()

        for 货币名, 按钮区域, 费用区域 in 候选顺序:
            坐标 = 定位安全升级按钮(
                ocr结果,
                按钮区域=按钮区域,
                费用区域=费用区域,
                按钮标签=self.升级按钮标签,
            )
            识别货币 = None
            识别费用 = None
            if 坐标 is not None:
                识别货币, 识别费用 = self._解析费用区域货币与金额(ocr结果, 费用区域)
            else:
                图标命中 = self._通过图标定位安全升级按钮(
                    ocr结果,
                    屏幕图像,
                    按钮区域=按钮区域,
                    费用区域=费用区域,
                )
                if 图标命中 is None:
                    continue
                坐标, 识别货币, 识别费用 = 图标命中

            if 货币名 in ("金币", "圣水") and 识别货币 is not None and 识别货币 != 货币名:
                continue
            目标货币 = 识别货币 or (货币名 if 货币名 in ("金币", "圣水") else None)
            if 优先货币 in ("金币", "圣水") and 目标货币 != 优先货币:
                self._拒绝原因为临时 = True
                continue
            if isinstance(资源快照, dict) and 目标货币 in ("金币", "圣水") and 识别费用 is not None:
                当前余额 = 资源快照.get(目标货币)
                if isinstance(当前余额, (int, float)) and 当前余额 >= 0 and 识别费用 > 当前余额:
                    self._拒绝原因为临时 = True
                    self.上下文.置脚本状态(
                        f"夜世界城墙{目标货币}升级费用（{识别费用}）高于当前余额（{int(当前余额)}），拒绝点击避免触发宝石补足"
                    )
                    continue
            return 坐标, (目标货币 or 货币名)
        return None

    def _定位二次确认图标按钮(
        self,
        ocr结果,
        屏幕图像,
        *,
        当前资源: dict | None = None,
        优先货币: str | None = None,
    ) -> tuple[int, int] | None:
        """二次确认框底部中央绿色大按钮仅含金额数字+货币图标时，经 HSV 图标鉴定安全定位。"""
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim != 3:
            return None
        按钮区 = (280, 450, 520, 580)
        金额候选 = []
        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            try:
                框 = 项[0]
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                if not xs or not ys:
                    continue
                x1, x2 = min(xs), max(xs)
                y1, y2 = min(ys), max(ys)
                cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            except (TypeError, ValueError, IndexError):
                continue
            if not (按钮区[0] <= cx <= 按钮区[2] and 按钮区[1] <= cy <= 按钮区[3]):
                continue
            if self._文本包含危险词(项[1]) is not None:
                return None
            数字 = re.sub(r"\D", "", _规范文本(项[1]))
            if len(数字) >= 4:
                try:
                    金额候选.append((cx, cy, int(数字), (x1, y1, x2, y2)))
                except ValueError:
                    pass
        if len(金额候选) != 1:
            return None
        cx, cy, 费用金额, 数字框 = 金额候选[0]
        图标货币 = self._鉴定费用图标货币(屏幕图像, 数字框)
        if 图标货币 not in ("金币", "圣水"):
            return None
        if 优先货币 in ("金币", "圣水") and 图标货币 != 优先货币:
            self.上下文.置脚本状态(
                f"夜世界城墙二次确认货币（{图标货币}）与满仓优先货币（{优先货币}）不一致，拒绝点击"
            )
            return None
        if isinstance(当前资源, dict):
            余额 = 当前资源.get(图标货币)
            if isinstance(余额, (int, float)) and 余额 >= 0 and 费用金额 > 余额:
                self.上下文.置脚本状态(
                    f"夜世界城墙二次确认{图标货币}费用（{费用金额}）高于当前余额（{int(余额)}），拒绝点击"
                )
                return None
        return round(cx), round(cy)

    def _处理二次确认弹窗(
        self,
        升级前等级: int | None = None,
        升级前资源: dict | None = None,
        优先货币: str | None = None,
    ) -> bool:
        """若点击升级按钮后弹出二次确认框，经安全识别校验并确认升级生效后才返回 True。"""
        self._保活("夜世界刷墙二次确认OCR")
        确认图像 = self._获取建造菜单最新画面()
        确认OCR = self.执行OCR识别((0, 0, 800, 600))
        if not 确认OCR:
            self.上下文.置脚本状态("夜世界刷墙二次确认OCR为空，未确认升级成功")
            return False

        危险词 = self._包含危险词(确认OCR)
        if 危险词 is not None:
            self._触发安全中止并退出危险弹窗(
                f"[安全拦截] 夜世界刷墙确认页出现危险词『{危险词}』，禁止点击并安全退出"
            )
            return False

        if self._建筑大师不可用(确认OCR):
            self.上下文.置脚本状态("夜世界刷墙确认页显示建筑大师忙碌，禁止使用宝石并停止")
            self.无可用建筑大师 = True
            return False

        是确认弹窗 = self._是确认弹窗文本(确认OCR)
        if not 是确认弹窗:
            if self._已确认升级变化(确认OCR, 升级前等级=升级前等级, 升级前资源=升级前资源):
                return True
            self.上下文.置脚本状态(
                "夜世界刷墙未识别到确认弹窗且未检测到墙等级或资源变化，未确认升级成功"
            )
            return False

        确认点 = 定位安全升级按钮(
            确认OCR,
            按钮区域=self.二次确认按钮区域,
            费用区域=self.二次确认费用区域,
            按钮标签=self.确认按钮标签,
        )
        if 确认点 is not None:
            确认货币, 确认费用 = self._解析费用区域货币与金额(确认OCR, self.二次确认费用区域)
            if 优先货币 in ("金币", "圣水") and 确认货币 is not None and 确认货币 != 优先货币:
                self._触发安全中止并退出危险弹窗(
                    f"[安全拦截] 夜世界城墙二次确认货币（{确认货币}）与满仓优先货币（{优先货币}）不一致，禁止点击并安全退出"
                )
                return False
            校验货币 = 确认货币 or (优先货币 if 优先货币 in ("金币", "圣水") else None)
            if isinstance(升级前资源, dict) and 校验货币 in ("金币", "圣水") and 确认费用 is not None:
                余额 = 升级前资源.get(校验货币)
                if isinstance(余额, (int, float)) and 余额 >= 0 and 确认费用 > 余额:
                    self._触发安全中止并退出危险弹窗(
                        f"[安全拦截] 夜世界城墙二次确认{校验货币}费用（{确认费用}）高于当前余额（{int(余额)}），禁止点击并安全退出"
                    )
                    return False
        if 确认点 is None:
            确认点 = self._定位二次确认图标按钮(
                确认OCR,
                确认图像,
                当前资源=升级前资源,
                优先货币=优先货币,
            )
        if 确认点 is None:
            self._触发安全中止并退出危险弹窗(
                "[安全拦截] 夜世界城墙二次确认框未通过安全按钮校验，禁止点击并安全退出"
            )
            return False

        self.上下文.置脚本状态(f"夜世界城墙二次确认通过安全校验，点击 {确认点[0]},{确认点[1]}")
        原确认中 = getattr(self.上下文, "_城墙升级确认中", False)
        try:
            self.上下文._城墙升级确认中 = True
            self.上下文._城墙升级确认放行日志 = False
            if self.上下文.点击(确认点[0], 确认点[1], 延时=650, 是否精确点击=True) is False:
                return False
        finally:
            self.上下文._城墙升级确认中 = 原确认中

        self._保活("夜世界刷墙确认后复核")
        验证OCR = self.执行OCR识别((0, 0, 800, 600))
        危险词 = self._包含危险词(验证OCR)
        if 危险词 is not None:
            self._触发安全中止并退出危险弹窗(
                f"[安全拦截] 夜世界刷墙确认后出现危险词『{危险词}』，安全退出弹窗并中止本轮刷墙"
            )
            return False
        if self._是确认弹窗文本(验证OCR):
            self.上下文.置脚本状态("夜世界刷墙点击确认后确认框仍在，未确认升级成功")
            return False
        if not self._已确认升级变化(验证OCR, 升级前等级=升级前等级, 升级前资源=升级前资源):
            # rc183/rc184：确认后立即复核时面板等级仍是旧值、资源数字动画或
            # 数据库快照尚未刷新，被误判“未升级”中止整轮。最多延时复核 2 轮，
            # 每轮刷新夜世界资源并复查危险词/确认框；仍无真实变化才判失败。
            已确认变化 = False
            for 复核轮次 in range(1, 3):
                if self._是否已停止():
                    return False
                self.上下文.脚本延时(900)
                self._保活(f"夜世界刷墙确认后延时复核({复核轮次}/2)")
                try:
                    更新夜世界资源状态任务(self.上下文).执行()
                except Exception:
                    记录当前异常()
                验证OCR = self.执行OCR识别((0, 0, 800, 600)) or []
                if self._包含危险词(验证OCR) is not None or self._是确认弹窗文本(验证OCR):
                    self.上下文.置脚本状态("夜世界刷墙延时复核仍见确认框/危险词，未确认升级成功")
                    return False
                if self._已确认升级变化(验证OCR, 升级前等级=升级前等级, 升级前资源=升级前资源):
                    已确认变化 = True
                    break
            if not 已确认变化:
                self.上下文.置脚本状态("夜世界刷墙确认框已消失，但未检测到墙等级或资源变化，不计入升级成功")
                return False
            self.上下文.置脚本状态("夜世界刷墙延时复核确认升级生效（墙等级或资源已变化）")
        return True

    def _升级已选中夜世界城墙(self, 优先货币: str | None = None) -> bool:
        self.上下文.脚本延时(350)
        self._保活("夜世界城墙面板OCR")
        ocr结果 = self.执行OCR识别((0, 0, 800, 600))
        if not ocr结果:
            self.上下文.置脚本状态("夜世界城墙面板OCR为空，停止刷墙")
            return False

        if not any(
            isinstance(项, (list, tuple))
            and len(项) >= 2
            and 城墙升级任务.文本是否城墙(项[1])
            for 项 in ocr结果
        ):
            from 任务流程.世界跳转.到主世界任务 import 到主世界任务
            from 任务流程.建造菜单公共 import 存在建筑选中操作条

            当前图像 = self._获取建造菜单最新画面()
            底部摘要 = self._提取底部操作条OCR摘要(ocr结果)
            有操作条 = 存在建筑选中操作条(self.上下文, 图像=当前图像)
            绿草, 山洞岩 = 到主世界任务._计算夜世界地形占比(当前图像)
            处于二区 = (
                山洞岩 >= 到主世界任务.夜世界二阶段山洞岩最低占比
                and 绿草 <= 到主世界任务.夜世界二阶段绿草最高占比
                and 山洞岩 >= 绿草 * 到主世界任务.夜世界二阶段岩草最小倍数
            )
            self.上下文.置脚本状态(
                "建造菜单选中目标未确认是夜世界城墙，取消升级"
                f"（底部y>=360 OCR=[{底部摘要}]，存在选中操作条={有操作条}，二区={处于二区}）"
            )
            已入冷却 = self._记录未确认城墙失败(self._本次选中分组)
            if 处于二区 and 有操作条 is False and not 已入冷却:
                self._需要二区原地重选城墙 = True
            return False

        if self._建筑大师不可用(ocr结果):
            self.上下文.置脚本状态("夜世界城墙面板显示建筑大师忙碌，跳过刷墙")
            self.无可用建筑大师 = True
            return False

        升级前等级 = self._解析城墙等级(ocr结果)
        升级前资源 = self._读取最新夜世界资源()
        self._拒绝原因为临时 = False
        面板图像 = self._获取建造菜单最新画面()

        命中 = self._定位夜世界城墙安全升级按钮(
            ocr结果,
            优先货币=优先货币,
            当前资源=升级前资源,
            屏幕图像=面板图像,
        )
        if 命中 is None:
            危险词 = self._包含危险词(ocr结果)
            if 危险词 is not None:
                self._触发安全中止并退出危险弹窗(
                    f"[安全拦截] 夜世界城墙面板命中危险词『{危险词}』，安全识别已拒绝点击并退出"
                )
            else:
                self.上下文.置脚本状态(
                    "夜世界城墙升级按钮未通过安全识别（缺少明确货币/金额、余额不足或按钮文字），拒绝点击"
                )
                if getattr(self, "_拒绝原因为临时", False):
                    self.上下文.置脚本状态("拒绝原因为余额/满仓货币不匹配（临时），不记入拒绝分组")
                    if self._本次选中分组:
                        临时集 = getattr(self, "_本轮临时跳过分组", None)
                        if not isinstance(临时集, set):
                            临时集 = set()
                            self._本轮临时跳过分组 = 临时集
                        临时集.add(self._本次选中分组)
                        self._刚临时跳过分组 = True
                else:
                    self._记住拒绝分组(self._本次选中分组)
            return False

        (点击x, 点击y), 货币名 = 命中
        self.上下文.置脚本状态(
            f"夜世界城墙升级按钮通过安全校验（{货币名}），点击 {点击x},{点击y}"
        )
        if self.上下文.点击(点击x, 点击y, 延时=650, 是否精确点击=True) is False:
            return False
        if not self._处理二次确认弹窗(
            升级前等级=升级前等级,
            升级前资源=升级前资源,
            优先货币=优先货币,
        ):
            return False
        self.上下文.脚本延时(600)
        return True

    def _选择本轮优先货币(self, 满仓状态: dict | None) -> str | None:
        if isinstance(满仓状态, dict):
            if 满仓状态.get("金币满仓") and not 满仓状态.get("圣水满仓"):
                return "金币"
            if 满仓状态.get("圣水满仓") and not 满仓状态.get("金币满仓"):
                return "圣水"
        return self.优先货币

    def _读取最新夜世界资源(self) -> dict | None:
        数据库 = getattr(self.上下文, "数据库", None)
        获取状态 = getattr(数据库, "获取最新完整状态", None)
        if not callable(获取状态):
            return None
        try:
            状态 = 获取状态()
            数据 = getattr(状态, "状态数据", None) or {}
            资源 = 数据.get("夜世界资源") if isinstance(数据, dict) else None
            if not isinstance(资源, dict) or 资源.get("识别成功") is False:
                return None
            return 资源
        except Exception:
            记录当前异常()
            return None

    _已通过建造菜单选墙 = False

    @staticmethod
    def _解析停止阈值比例(上下文, 显式值, 满仓阈值比例) -> int:
        """0 表示不设停止阈值，一直刷到资源不足才停；正值保持 50..98。"""
        值 = 显式值
        if 值 is None:
            值 = getattr(getattr(上下文, "设置", None), "夜世界刷墙停止阈值比例", 0)
        try:
            值 = int(值)
        except (TypeError, ValueError):
            值 = 0
        if 值 <= 0:
            return 0
        try:
            上界 = int(满仓阈值比例)
        except (TypeError, ValueError):
            上界 = 98
        return max(50, min(值, 上界, 98))

    def _仍高于停止阈值(self, 资源: dict) -> tuple[bool, dict]:
        """停止阈值=0 时仅检查资源是否有效（刷到不够资源才停）；否则按上限百分比判定。"""
        if self.停止阈值比例 <= 0:
            try:
                金币 = int(资源.get("金币", 0) or 0)
                圣水 = int(资源.get("圣水", 0) or 0)
            except (TypeError, ValueError, AttributeError):
                return False, {"金币满仓": False, "圣水满仓": False}
            高于 = {"金币满仓": 金币 > 0, "圣水满仓": 圣水 > 0}
            return bool(金币 > 0 or 圣水 > 0), 高于
        满仓状态 = 夜世界资源满仓状态(
            资源,
            历史峰值=self.历史峰值,
            等级=self.大厅等级,
            阈值比例=self.满仓阈值比例,
        )
        上限表 = 满仓状态.get("参考上限") or {}
        高于 = {"金币满仓": False, "圣水满仓": False}
        for 类型 in ("金币", "圣水"):
            上限 = int(上限表.get(类型, 0) or 0)
            try:
                当前 = int(资源.get(类型, 0) or 0)
            except (TypeError, ValueError, AttributeError):
                当前 = 0
            if 上限 > 0 and 当前 > 0 and 当前 >= int(上限 * self.停止阈值比例 / 100.0):
                高于[f"{类型}满仓"] = True
        return bool(高于["金币满仓"] or 高于["圣水满仓"]), 高于

    def _刷墙循环(self, 当前优先货币) -> None:
        已因新记忆重试 = False
        已二区原地重选 = False
        本轮临时跳过重试次数 = 0
        self._本轮未确认城墙计数 = {}
        self._本轮临时跳过分组 = set()
        for _轮次 in range(self.最大升级块数 + 2 + self.本轮临时跳过最大重试次数):
            if self.已升级块数 >= self.最大升级块数:
                break
            if (
                self._是否已停止()
                or self.安全中止
                or getattr(self.上下文, "刷墙安全中止", False)
            ):
                break
            self._保活("夜世界满仓刷墙循环")
            if not self.通过建造菜单选中夜世界城墙():
                break
            self._已通过建造菜单选墙 = True
            self._刚记住拒绝分组 = False
            self._刚临时跳过分组 = False
            self._需要二区原地重选城墙 = False
            if not self._升级已选中夜世界城墙(优先货币=当前优先货币):
                if getattr(self, "_需要二区原地重选城墙", False) and not 已二区原地重选:
                    已二区原地重选 = True
                    self._需要二区原地重选城墙 = False
                    self.上下文.置脚本状态(
                        "当前处于夜世界二区且跨山洞转场后未见选中操作条，"
                        "在二区原地重开建造菜单再选一次城墙（1/1）"
                    )
                    continue
                if (
                    getattr(self, "_刚临时跳过分组", False)
                    and 本轮临时跳过重试次数 < self.本轮临时跳过最大重试次数
                ):
                    本轮临时跳过重试次数 += 1
                    self.上下文.置脚本状态(
                        f"本轮临时跳过货币不匹配城墙分组『{self._本次选中分组}』，"
                        f"继续筛选下一档城墙（{本轮临时跳过重试次数}/{self.本轮临时跳过最大重试次数}）"
                    )
                    continue
                if getattr(self, "_刚记住拒绝分组", False) and not 已因新记忆重试 and not 已二区原地重选:
                    # 刚把被拒分组写入记忆：本轮立即重开建造菜单（会跳过该组）再试一次，
                    # 不必白等下一轮。只重试一次，且仍走完整的面板安全识别。
                    已因新记忆重试 = True
                    self.上下文.置脚本状态("已记住被拒分组，本轮跳过该组重新选墙一次")
                    continue
                break

            self.已升级块数 += 1
            self.上下文.置脚本状态(
                f"夜世界满仓刷墙已成功升级第 {self.已升级块数} 块城墙，复核剩余资源"
            )

            # 每升一块复核资源：已脱离满仓线时立即收手，避免过度消耗。
            try:
                if not 更新夜世界资源状态任务(self.上下文).执行():
                    break
            except Exception:
                记录当前异常()
                break

            最新资源 = self._读取最新夜世界资源()
            if 最新资源 is None:
                break
            仍需刷墙, 高于阈值 = self._仍高于停止阈值(最新资源)
            if not 仍需刷墙:
                self.上下文.置脚本状态(
                    f"夜世界资源已降至停止阈值 {self.停止阈值比例}% 以下，结束本轮自动刷墙"
                )
                break
            当前优先货币 = self._选择本轮优先货币(高于阈值)
            if self._检查建筑大师空闲() is False:
                break

    def 执行(self) -> bool:
        self.已升级块数 = 0
        self.无可用建筑大师 = False
        self.未找到城墙 = False
        self.安全中止 = False
        self._已通过建造菜单选墙 = False
        if hasattr(self.上下文, "刷墙安全中止"):
            self.上下文.刷墙安全中止 = False

        if self._是否已停止():
            return False
        if not self._确认夜世界主页():
            return False
        if self._检查建筑大师空闲() is False:
            return False

        当前优先货币 = self.优先货币
        try:
            self._刷墙循环(当前优先货币)
        finally:
            if self._已通过建造菜单选墙:
                # 选墙后镜头被拉近到墙上：不复位会导致随后找不到船/下兵坐标偏移。
                self._公共_选墙后复位视距(self.上下文, "夜世界刷墙")

        数据库 = getattr(self.上下文, "数据库", None)
        if self.已升级块数 > 0 and 数据库 is not None:
            清除满墙记忆(数据库, 状态键="夜世界满墙记忆")
        elif self.未找到城墙 and 数据库 is not None:
            写入满墙记忆(
                数据库,
                状态键="夜世界满墙记忆",
                原因="夜世界建造菜单中未找到可升级城墙（可能已全部满级）",
                大厅等级=self.大厅等级,
                资源上限指纹=self.历史峰值,
            )

        return self.已升级块数 > 0

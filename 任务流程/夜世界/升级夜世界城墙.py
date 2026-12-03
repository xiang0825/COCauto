"""夜世界资源满仓时通过建造菜单自动升级夜世界城墙。

严守游戏安全红线：
- 只在已确认夜世界主页时操作；
- 升级按钮与二次确认按钮全部经 ``升级安全识别.定位安全升级按钮`` 校验，
  绝不点击任何宝石、立即完成、购买、跳过、加速、礼包或商店按钮；
- 建造菜单每轮滚动调用 ``上下文.保活心跳``，避免触及 60 秒心跳上限。
"""

from __future__ import annotations

import re

import cv2
import numpy as np

from 任务流程.世界跳转.新版界面坐标 import (
    主世界建造菜单,
    新版工人计数OCR区域,
    锚定,
)
from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.基础任务框架 import 基础任务, 任务上下文
from 任务流程.建筑升级.升级安全识别 import (
    _危险词_规范,
    _规范文本,
    _货币词_规范,
    定位安全升级按钮,
)
from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
from 任务流程.夜世界.更新夜世界账号资源状态 import 更新夜世界资源状态任务
from 工具包.工具函数 import 夜世界资源满仓状态


class 升级夜世界城墙任务(基础任务):
    """夜世界满仓时通过建筑大师建造菜单安全升级夜世界城墙。"""

    建造按钮 = 主世界建造菜单
    建造菜单区域 = (585, 0, 800, 540)
    建造菜单关闭按钮 = (786, 18)
    建造菜单最大滑动次数 = 18

    墙体关键词 = ("城墙", "城牆", "围墙", "围牆", "wall", "walls")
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
    建造菜单确认词 = ("升级", "升級", "建筑", "建築", "金", "圣水", "聖水", "x", "×")
    建造菜单危险词 = (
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
    )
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
        最大升级块数: int = 8,
        优先货币: str | None = None,
        历史峰值: dict | None = None,
        大厅等级=None,
        满仓阈值比例: int = 98,
    ):
        super().__init__(上下文)
        self.最大升级块数 = max(1, min(20, int(最大升级块数 or 8)))
        self.优先货币 = 优先货币  # "金币" / "圣水" / None
        self.历史峰值 = 历史峰值
        self.大厅等级 = 大厅等级
        self.满仓阈值比例 = 满仓阈值比例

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
            pass
        return None

    def _获取建造菜单最新画面(self):
        op = getattr(self.上下文, "op", None)
        获取图 = getattr(op, "获取屏幕图像cv", None)
        if not callable(获取图):
            return None
        try:
            return 获取图(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            return 获取图(0, 0, 800, 600)

    def _提取建造菜单ROI(self, 图像):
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

    def _等待建造菜单静止(
        self,
        *,
        初始等待毫秒: int = 350,
        最大复检次数: int = 4,
        复检间隔毫秒: int = 180,
        静止阈值: float = 1.5,
    ) -> bool:
        """滚动后等待建造菜单列表惯性完全停止，避免 OCR 与点击之间列表继续位移。"""
        if 初始等待毫秒 > 0:
            self.上下文.脚本延时(int(初始等待毫秒))
        try:
            上一帧ROI = self._提取建造菜单ROI(self._获取建造菜单最新画面())
        except Exception:
            return True
        if 上一帧ROI is None:
            return True
        for _ in range(max(1, int(最大复检次数))):
            if self._是否已停止():
                return False
            if 复检间隔毫秒 > 0:
                self.上下文.脚本延时(int(复检间隔毫秒))
            self._保活("夜世界刷墙建造菜单等待静止")
            try:
                当前帧ROI = self._提取建造菜单ROI(self._获取建造菜单最新画面())
            except Exception:
                return True
            if 当前帧ROI is None:
                return True
            if self._建造菜单ROI帧差(上一帧ROI, 当前帧ROI) <= 静止阈值:
                return True
            上一帧ROI = 当前帧ROI
        return False

    def _识别建造菜单(self, *, 屏幕图像=None) -> list:
        左, 上, 右, 下 = self.建造菜单区域
        图像 = 屏幕图像 if 屏幕图像 is not None else self._获取建造菜单最新画面()
        if 图像 is None:
            self._最近建造菜单帧ROI = None
            return []
        roi = self._提取建造菜单ROI(图像)
        if roi is None:
            roi = np.ascontiguousarray(图像[上:下, 左:右])
        self._最近建造菜单帧ROI = roi.copy()

        # 优先使用刚刷新的高清原始截图做建造菜单 OCR，避免 1920×1080 缩放到
        # 800×600 后列表小字“城墙”失真误识；再将文本框坐标精确换算回 800×600。
        识别图像 = roi
        原图左, 原图上 = float(左), float(上)
        缩放x, 缩放y = 1.0, 1.0
        if 屏幕图像 is None:
            原始帧 = getattr(getattr(self.上下文, "op", None), "_原始截图缓存", None)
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
            结果, _ = self.ocr引擎(识别图像)
        except Exception as 异常:
            self.上下文.置脚本状态(f"夜世界建造菜单OCR失败：{异常}")
            return []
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
        return 恢复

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

    @classmethod
    def 建造菜单已确认打开(cls, ocr结果) -> bool:
        文本列表 = [
            str(项[1] or "").replace(" ", "")
            for 项 in (ocr结果 or [])
            if isinstance(项, (list, tuple)) and len(项) >= 2
        ]
        if not 文本列表:
            return False
        if any(
            标题 in 文本
            for 文本 in 文本列表
            for 标题 in cls.建造菜单确认标题词
        ):
            return True
        if len(文本列表) < 2:
            return False
        return any(
            关键词 in 文本.lower()
            for 文本 in 文本列表
            for 关键词 in cls.建造菜单确认词
        )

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

    def _点击建造菜单安全点(self, x: int, y: int, 延时: int = 700) -> bool:
        """仅用于点击经 OCR 明确确认的城墙条目，禁止用于关闭菜单盲点。"""
        安全点击 = getattr(self.上下文, "点击已确认安全按钮", None)
        if callable(安全点击):
            return bool(安全点击(int(x), int(y), 延时=延时))
        return bool(self.上下文.点击(int(x), int(y), 延时=延时, 是否精确点击=True))

    def _定位建造菜单关闭点(self, ocr结果) -> tuple[int, int] | None:
        关闭点 = self._查找建造菜单关闭X(ocr结果)
        if 关闭点 is not None:
            return 关闭点
        获取识别器 = getattr(self.上下文, "_获取点击页面识别器", None)
        if not callable(获取识别器):
            return None
        try:
            图像 = self._获取建造菜单最新画面()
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
            return None
        return None

    def _确认建造菜单面板可关闭(self) -> None:
        """驱动页面识别器以连续两张新帧确认建造菜单展开，供普通带护栏点击关闭 X 放行。"""
        识别 = getattr(self.上下文, "识别点击画面", None)
        if not callable(识别):
            return
        for _ in range(2):
            try:
                页面 = 识别(强制=True)
            except Exception:
                return
            if getattr(页面, "页面", "") == "建造菜单展开":
                return

    def _关闭建造菜单(self) -> None:
        """关闭前先用新帧复核菜单是否仍开着，走正常带护栏点击关闭 X，失败再走安全 ESC。"""
        try:
            结果 = self._识别建造菜单()
        except Exception:
            return
        if not self.建造菜单已确认打开(结果):
            return
        关闭点 = self._定位建造菜单关闭点(结果)
        if 关闭点 is not None:
            self._确认建造菜单面板可关闭()
            if self.上下文.点击(关闭点[0], 关闭点[1], 延时=600, 是否精确点击=True) is not False:
                return
        安全返回键 = getattr(self.上下文, "安全返回键", None)
        if callable(安全返回键):
            安全返回键("关闭夜世界建造菜单", 已确认可关闭面板=True)
            return
        if 关闭点 is None:
            self.上下文.点击(*self.建造菜单关闭按钮, 延时=600, 是否精确点击=True)

    def _快速滑动建造菜单(
        self,
        起点坐标: tuple[int, int],
        终点坐标: tuple[int, int],
        时长毫秒: int = 420,
    ) -> None:
        if self._是否已停止():
            return
        鼠标 = getattr(self.上下文, "鼠标", None)
        设备 = getattr(鼠标, "_设备", None) if 鼠标 is not None else None
        滑动 = getattr(设备, "滑动", None)
        if callable(滑动):
            获取锁 = getattr(鼠标, "_获取锁", None)
            锁 = 获取锁() if callable(获取锁) else None
            if 锁 is not None:
                锁.acquire()
            try:
                if not self._是否已停止():
                    滑动(
                        (int(起点坐标[0]), int(起点坐标[1])),
                        (int(终点坐标[0]), int(终点坐标[1])),
                        int(时长毫秒),
                    )
            finally:
                if 锁 is not None:
                    锁.release()
            self._等待建造菜单静止(初始等待毫秒=350)
            return
        self.上下文.滑动屏幕(起点坐标, 终点坐标)
        self._等待建造菜单静止(初始等待毫秒=350)

    def _确认建造菜单条目稳定(
        self,
        条目列表: list[dict],
        *,
        静止阈值: float = 1.5,
    ) -> list[dict]:
        """点击前复核建造菜单相对 OCR 帧是否静止；若仍在移动则等静止并用新帧重 OCR。"""
        当前条目 = list(条目列表 or [])
        for _ in range(2):
            if not 当前条目:
                return []
            参考ROI = getattr(self, "_最近建造菜单帧ROI", None)
            if 参考ROI is None:
                return 当前条目
            try:
                最新帧 = self._获取建造菜单最新画面()
                最新ROI = self._提取建造菜单ROI(最新帧)
            except Exception:
                return 当前条目
            if 最新ROI is None:
                return 当前条目
            if self._建造菜单ROI帧差(参考ROI, 最新ROI) <= 静止阈值:
                return 当前条目
            # 列表仍在位移：等待彻底静止并用最新鲜一帧重新 OCR，绝不沿用旧坐标
            self._等待建造菜单静止(初始等待毫秒=220)
            新结果 = self._识别建造菜单()
            当前条目 = self._解析夜世界城墙条目(新结果)
        return 当前条目

    def 通过建造菜单选中夜世界城墙(self) -> bool:
        """打开夜世界建造菜单，滚动查找并点击最便宜的城墙分组。"""
        self.上下文.置脚本状态("夜世界满仓刷墙：打开建造菜单查找城墙")
        按钮点 = 锚定(self.建造按钮)
        if self.上下文.点击(按钮点[0], 按钮点[1], 延时=900, 是否精确点击=True) is False:
            return False
        结果 = self._识别建造菜单()
        if not self.建造菜单已确认打开(结果):
            self.上下文.置脚本状态("夜世界建造菜单未确认打开，安全停止刷墙")
            return False

        上次文本 = None
        for _ in range(self.建造菜单最大滑动次数 + 1):
            if self._是否已停止():
                self._关闭建造菜单()
                return False
            self._保活("夜世界刷墙建造菜单搜索")
            条目 = self._解析夜世界城墙条目(结果)
            if 条目:
                if max(项["坐标"][1] for 项 in 条目) > 470:
                    self._快速滑动建造菜单((692, 420), (692, 280), 时长毫秒=350)
                    self._保活("夜世界刷墙建造菜单微调")
                    结果 = self._识别建造菜单()
                    条目 = self._解析夜世界城墙条目(结果)
                    if not 条目:
                        # 严禁沿用滚动前的旧坐标（旧坐标此时可能已对应下方建筑如弹射陷阱）
                        上次文本 = tuple(
                            str(项[1]) for 项 in 结果 if isinstance(项, (list, tuple)) and len(项) >= 2
                        )
                        continue
                条目 = self._确认建造菜单条目稳定(条目)
                if not 条目:
                    上次文本 = tuple(
                        str(项[1]) for 项 in 结果 if isinstance(项, (list, tuple)) and len(项) >= 2
                    )
                    continue
                目标 = 条目[0]
                目标文本 = str(目标.get("文本", ""))
                if self._文本包含危险词(目标文本) is not None:
                    self._触发安全中止并退出危险弹窗("夜世界建造菜单候选命中危险词，取消点击")
                    self._关闭建造菜单()
                    return False
                self.上下文.置脚本状态(
                    f"夜世界建造菜单找到城墙：{目标文本}（费用 {目标.get('费用') or '未知'}，坐标={目标['坐标']}）"
                )
                if not self._点击建造菜单安全点(*目标["坐标"], 延时=1000):
                    return False
                self._关闭建造菜单()
                return True
            当前文本 = tuple(str(项[1]) for 项 in 结果 if isinstance(项, (list, tuple)) and len(项) >= 2)
            if 当前文本 == 上次文本:
                break
            上次文本 = 当前文本
            self._快速滑动建造菜单((692, 500), (692, 140), 时长毫秒=420)
            结果 = self._识别建造菜单()

        self.上下文.置脚本状态("夜世界建造菜单中未找到可升级城墙（可能已全部满级）")
        self.未找到城墙 = True
        self._关闭建造菜单()
        return False

    @classmethod
    def _文本包含危险词(cls, 文本) -> str | None:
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
        return None

    @classmethod
    def _包含危险词(cls, ocr结果) -> str | None:
        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            命中 = cls._文本包含危险词(项[1])
            if 命中 is not None:
                # 排除主/夜世界主页最右侧常驻的“商店”HUD 入口按钮（位于中央弹窗之外），
                # 弹窗内部或任何位置出现的宝石/补足/购买/加速等危险词仍一律严格拦截。
                if _规范文本(项[1]) == "商店":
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
                continue
            if isinstance(资源快照, dict) and 目标货币 in ("金币", "圣水") and 识别费用 is not None:
                当前余额 = 资源快照.get(目标货币)
                if isinstance(当前余额, (int, float)) and 当前余额 > 0 and 识别费用 > 当前余额:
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
        if isinstance(当前资源, dict):
            余额 = 当前资源.get(图标货币)
            if isinstance(余额, (int, float)) and 余额 > 0 and 费用金额 > 余额:
                self.上下文.置脚本状态(
                    f"夜世界城墙二次确认{图标货币}费用（{费用金额}）高于当前余额（{int(余额)}），拒绝点击"
                )
                return None
        return round(cx), round(cy)

    def _处理二次确认弹窗(
        self,
        升级前等级: int | None = None,
        升级前资源: dict | None = None,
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
        if 确认点 is None:
            确认点 = self._定位二次确认图标按钮(
                确认OCR,
                确认图像,
                当前资源=升级前资源,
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
            self.上下文.置脚本状态("夜世界刷墙确认框已消失，但未检测到墙等级或资源变化，不计入升级成功")
            return False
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
            self.上下文.置脚本状态("建造菜单选中目标未确认是夜世界城墙，取消升级")
            return False

        if self._建筑大师不可用(ocr结果):
            self.上下文.置脚本状态("夜世界城墙面板显示建筑大师忙碌，跳过刷墙")
            self.无可用建筑大师 = True
            return False

        升级前等级 = self._解析城墙等级(ocr结果)
        升级前资源 = self._读取最新夜世界资源()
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
            return False

        (点击x, 点击y), 货币名 = 命中
        self.上下文.置脚本状态(
            f"夜世界城墙升级按钮通过安全校验（{货币名}），点击 {点击x},{点击y}"
        )
        if self.上下文.点击(点击x, 点击y, 延时=650, 是否精确点击=True) is False:
            return False
        if not self._处理二次确认弹窗(升级前等级=升级前等级, 升级前资源=升级前资源):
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
            状态 = 获取状态(self.上下文.机器人标志)
            数据 = getattr(状态, "状态数据", None) or {}
            资源 = 数据.get("夜世界资源") if isinstance(数据, dict) else None
            if not isinstance(资源, dict) or 资源.get("识别成功") is False:
                return None
            return 资源
        except Exception:
            return None

    def 执行(self) -> bool:
        self.已升级块数 = 0
        self.无可用建筑大师 = False
        self.未找到城墙 = False
        self.安全中止 = False
        if hasattr(self.上下文, "刷墙安全中止"):
            self.上下文.刷墙安全中止 = False

        if self._是否已停止():
            return False
        if not self._确认夜世界主页():
            return False
        if self._检查建筑大师空闲() is False:
            return False

        当前优先货币 = self.优先货币
        for _轮次 in range(self.最大升级块数):
            if (
                self._是否已停止()
                or self.安全中止
                or getattr(self.上下文, "刷墙安全中止", False)
            ):
                break
            self._保活("夜世界满仓刷墙循环")
            if not self.通过建造菜单选中夜世界城墙():
                break
            if not self._升级已选中夜世界城墙(优先货币=当前优先货币):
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
                break

            最新资源 = self._读取最新夜世界资源()
            if 最新资源 is None:
                break
            满仓状态 = 夜世界资源满仓状态(
                最新资源,
                历史峰值=self.历史峰值,
                等级=self.大厅等级,
                阈值比例=self.满仓阈值比例,
            )
            if not 满仓状态.get("任一满仓", False):
                self.上下文.置脚本状态("夜世界资源已降至满仓线以下，结束本轮自动刷墙")
                break
            当前优先货币 = self._选择本轮优先货币(满仓状态)
            if self._检查建筑大师空闲() is False:
                break

        return self.已升级块数 > 0

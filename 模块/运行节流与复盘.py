"""运行时动态节流、模型空闲懒释放、连续低星复盘留档与满仓顺手刷墙辅助模块。"""

from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
from 模块.公共 import 任务端口
from pathlib import Path
import time
from typing import Any, Callable


# ------------------------------------------------------------------ 动态降帧节能
活跃截图间隔秒 = 0.50
低频截图间隔秒 = 1.85
战斗等待截图间隔秒 = 2.20
待命截图间隔秒 = 2.50
活跃点击缓存秒 = 0.20
战斗活跃点击缓存秒 = 0.75
低频点击缓存秒 = 1.60

活跃前台包名缓存秒 = 1.0
低频前台包名缓存秒 = 3.0
活跃在线状态缓存秒 = 0.0
低频在线状态缓存秒 = 8.0
活跃主机内存检查间隔秒 = 2.0
低频主机内存检查间隔秒 = 6.0

场景_活跃 = "活跃"
场景_低频 = "低频"

_活跃场景名称 = frozenset({"活跃", "搜敌", "下兵", "确认点击", "常规", "主世界", "夜世界"})
_低频场景名称 = frozenset({
    "低频", "满仓待机", "战斗等待", "待命观察", "安全待命", "长时等待", "暂停", "自动休息",
})
_高待命低频场景名称 = frozenset({"待命观察", "安全待命", "自动休息"})


def 解析截图节流配置(
    场景: str,
    *,
    间隔秒: float | None = None,
    点击缓存秒: float | None = None,
) -> tuple[str, float, float]:
    """将业务场景名称归一化为 ``(规范场景, 最短截图间隔秒, 点击缓存窗口秒)``。"""
    原始 = str(场景 or "").strip()
    if 原始 in _低频场景名称:
        规范场景 = 场景_低频
        if 原始 == "战斗等待":
            默认间隔 = 战斗等待截图间隔秒
        elif 原始 in _高待命低频场景名称:
            默认间隔 = 待命截图间隔秒
        else:
            默认间隔 = 低频截图间隔秒
        默认点击缓存 = 低频点击缓存秒
    else:
        规范场景 = 场景_活跃
        默认间隔 = 活跃截图间隔秒
        默认点击缓存 = 活跃点击缓存秒

    最终间隔 = 默认间隔 if 间隔秒 is None else max(0.10, min(5.00, float(间隔秒)))
    最终点击缓存 = (
        默认点击缓存 if 点击缓存秒 is None else max(0.05, min(5.00, float(点击缓存秒)))
    )
    return 规范场景, 最终间隔, 最终点击缓存


def 解析ADB节流配置(场景: str) -> tuple[str, float, float, float]:
    """返回 ``(规范场景, 前台包名缓存秒, 在线状态缓存秒, 主机内存检查间隔秒)``。"""
    原始 = str(场景 or "").strip()
    if 原始 in _低频场景名称:
        return (
            场景_低频,
            低频前台包名缓存秒,
            低频在线状态缓存秒,
            低频主机内存检查间隔秒,
        )
    return (
        场景_活跃,
        活跃前台包名缓存秒,
        活跃在线状态缓存秒,
        活跃主机内存检查间隔秒,
    )


# ------------------------------------------------------------------ 模型空闲懒释放
默认模型空闲释放秒数 = 600.0


class 模型空闲释放协调器:
    """避免正常打鱼间隙反复冷加载/卸载模型，仅在长时空闲或内存紧张时释放。"""

    def __init__(self, 默认阈值秒: float = 默认模型空闲释放秒数) -> None:
        self.默认阈值秒 = max(0.0, float(默认阈值秒))
        self.最后使用时间: float = 0.0
        self.最后检查时间: float = 0.0
        self.最近释放原因: str = ""
        self.释放次数: int = 0

    def 标记使用(self, 当前时间: float | None = None) -> float:
        现在 = time.monotonic() if 当前时间 is None else float(当前时间)
        self.最后使用时间 = 现在
        return 现在

    def 重置计时(self) -> None:
        self.最后使用时间 = 0.0

    def 评估释放条件(
        self,
        *,
        已有加载模型: bool,
        空闲阈值秒: float | None = None,
        当前时间: float | None = None,
        内存预算检查函数: Callable[..., tuple[bool, str]] | None = None,
        强制检查内存: bool = True,
    ) -> tuple[bool, str]:
        if not 已有加载模型:
            return False, ""

        现在 = time.monotonic() if 当前时间 is None else float(当前时间)

        # 1. 主机内存预算紧张时优先立即释放，避免拖垮宿主进程。
        if 强制检查内存 and callable(内存预算检查函数):
            try:
                try:
                    预算健康, 内存诊断 = 内存预算检查函数(强制刷新=False)
                except TypeError:
                    预算健康, 内存诊断 = 内存预算检查函数()
                if not 预算健康:
                    return True, f"宿主机内存预算紧张（{内存诊断 or '预算不足'}），立即释放识别模型"
            except Exception:
                记录当前异常()

        # 2. 仅当空闲超过可配置阈值（默认 600 秒）才释放，避免连刷间隙抖动。
        阈值 = self.默认阈值秒 if 空闲阈值秒 is None else max(0.0, float(空闲阈值秒))
        if 阈值 <= 0 or self.最后使用时间 <= 0:
            return False, ""

        已空闲秒数 = max(0.0, 现在 - self.最后使用时间)
        if 已空闲秒数 >= 阈值:
            return (
                True,
                f"识别模型已空闲 {int(已空闲秒数)} 秒（超过阈值 {int(阈值)} 秒），执行懒释放",
            )
        return False, ""

    def 按需释放(
        self,
        上下文: Any,
        *,
        空闲阈值秒: float | None = None,
        当前时间: float | None = None,
        检查间隔秒: float = 0.0,
        强制检查内存: bool = True,
    ) -> tuple[bool, str]:
        """检查上下文当前模型状态并在满足条件时调用 ``上下文.释放识别模型()``。"""
        已有OCR = getattr(上下文, "_共享OCR引擎", None) is not None
        已有YOLO = getattr(上下文, "_共享YOLO检测器", None) is not None
        已有模型 = 已有OCR or 已有YOLO
        if not 已有模型:
            return False, ""

        现在 = time.monotonic() if 当前时间 is None else float(当前时间)
        if 检查间隔秒 > 0 and self.最后检查时间 > 0 and 现在 - self.最后检查时间 < 检查间隔秒:
            return False, ""
        self.最后检查时间 = 现在

        操作 = getattr(上下文, "op", None)
        内存检查 = getattr(操作, "检查主机内存预算", None)
        if 空闲阈值秒 is None:
            设置 = getattr(上下文, "设置", None)
            原始阈值 = getattr(设置, "模型空闲释放秒数", self.默认阈值秒)
            try:
                空闲阈值秒 = max(0.0, float(self.默认阈值秒 if 原始阈值 is None else 原始阈值))
            except (TypeError, ValueError):
                空闲阈值秒 = self.默认阈值秒

        应该释放, 原因 = self.评估释放条件(
            已有加载模型=已有模型,
            空闲阈值秒=空闲阈值秒,
            当前时间=现在,
            内存预算检查函数=内存检查 if callable(内存检查) else None,
            强制检查内存=强制检查内存,
        )
        if not 应该释放:
            return False, ""

        释放方法 = getattr(上下文, "释放识别模型", None)
        if callable(释放方法):
            释放方法()
            self.释放次数 += 1
            self.最近释放原因 = 原因
            self.重置计时()
            置状态 = getattr(上下文, "置脚本状态", None)
            if callable(置状态):
                try:
                    置状态(原因)
                except Exception:
                    pass
            return True, 原因
        return False, ""


# ------------------------------------------------------------------ 连续低星战局自动留档
默认低星复盘目录 = Path("数据集") / "低星复盘"
默认连续低星触发次数 = 2
默认低星摧毁率阈值 = 30
默认最大留档数 = 100
默认战斗世界 = "主世界"


def 规范化战斗世界(战斗世界: Any = None) -> str:
    """将战斗世界标识归一化为明确的世界名称（默认“主世界”）。"""
    原始 = str(战斗世界 or "").strip()
    if not 原始 or 原始 in {"主世界", "家乡", "Home Village", "home", "main"}:
        return "主世界"
    if 原始 in {"夜世界", "建筑大师", "Builder Base", "builder_base", "night"}:
        return "夜世界"
    return 原始


def _世界文件名标识(战斗世界: Any = None) -> str:
    规范世界 = 规范化战斗世界(战斗世界)
    清洗后 = "".join(
        "_" if ch in '\\/:*?"<>|\r\n\t ' else ch for ch in 规范世界
    ).strip("_")
    return 清洗后 or 默认战斗世界


def 是否低星战局(
    星数: Any,
    摧毁率: Any,
    *,
    摧毁率阈值: int = 默认低星摧毁率阈值,
) -> bool | None:
    """判定战局是否属于低星/低摧毁；未识别出有效结果时返回 ``None``。"""
    if 星数 is None and 摧毁率 is None:
        return None
    解析星数 = None
    解析摧毁率 = None
    if 星数 is not None:
        try:
            解析星数 = int(星数)
        except (TypeError, ValueError):
            解析星数 = None
    if 摧毁率 is not None:
        try:
            解析摧毁率 = float(摧毁率)
        except (TypeError, ValueError):
            解析摧毁率 = None
    if 解析星数 is None and 解析摧毁率 is None:
        return None
    if 解析星数 == 0:
        return True
    if 解析摧毁率 is not None and 解析摧毁率 < float(摧毁率阈值):
        return True
    return False


def _写入复盘PNG(目标路径: Path, 屏幕图像: Any) -> bool:
    import cv2

    编码成功, PNG数据 = cv2.imencode(".png", 屏幕图像)
    if not 编码成功:
        return False
    目标路径.write_bytes(PNG数据.tobytes())
    return True


class 低星战局复盘记录器:
    """连续出现低星/低摧毁战局时自动留档截图，按战斗世界隔离计数；超过上限删最旧的。"""

    def __init__(
        self,
        输出目录: str | Path = 默认低星复盘目录,
        *,
        连续触发次数: int = 默认连续低星触发次数,
        摧毁率阈值: int = 默认低星摧毁率阈值,
        最大留档数: int = 默认最大留档数,
        战斗世界: str = 默认战斗世界,
    ) -> None:
        from 工具包.运行路径 import 是macOS打包环境, 解析数据子路径

        if 输出目录 == 默认低星复盘目录 and 是macOS打包环境():
            self.输出目录 = 解析数据子路径("数据集", "低星复盘")
        else:
            self.输出目录 = Path(输出目录)
        self.连续触发次数 = max(1, int(连续触发次数))
        self.摧毁率阈值 = max(1, min(100, int(摧毁率阈值)))
        self.最大留档数 = max(1, int(最大留档数))
        self.默认战斗世界 = 规范化战斗世界(战斗世界)
        self._世界连续低星次数: dict[str, int] = {}
        self.累计留档数: int = 0

    @property
    def 连续低星次数(self) -> int:
        return self._世界连续低星次数.get(self.默认战斗世界, 0)

    @连续低星次数.setter
    def 连续低星次数(self, 值: int) -> None:
        self._世界连续低星次数[self.默认战斗世界] = max(0, int(值))

    def 获取连续低星次数(self, 战斗世界: str | None = None) -> int:
        规范世界 = self.默认战斗世界 if 战斗世界 is None else 规范化战斗世界(战斗世界)
        return self._世界连续低星次数.get(规范世界, 0)

    @staticmethod
    def _日志(日志回调: Callable[..., Any] | None, 文本: str) -> None:
        if callable(日志回调):
            try:
                日志回调(文本)
            except Exception:
                记录当前异常()

    def 记录战局(
        self,
        *,
        屏幕图像: Any,
        星数: Any,
        摧毁率: Any,
        结果: str = "",
        战斗世界: str | None = None,
        日志回调: Callable[..., Any] | None = None,
        时间文本: str | None = None,
    ) -> Path | None:
        规范世界 = self.默认战斗世界 if 战斗世界 is None else 规范化战斗世界(战斗世界)
        低星 = 是否低星战局(星数, 摧毁率, 摧毁率阈值=self.摧毁率阈值)
        if 低星 is None:
            return None
        if not 低星:
            self._世界连续低星次数[规范世界] = 0
            return None

        当前连续 = self._世界连续低星次数.get(规范世界, 0) + 1
        self._世界连续低星次数[规范世界] = 当前连续
        if 当前连续 < self.连续触发次数:
            return None

        if 屏幕图像 is None or getattr(屏幕图像, "size", 0) == 0:
            self._日志(
                日志回调,
                f"[{规范世界}] 连续低星战局已触发留档条件，但结算截图为空，跳过写入",
            )
            return None

        try:
            self.输出目录.mkdir(parents=True, exist_ok=True)
            现在 = time.time()
            时间戳 = 时间文本 or f"{time.strftime('%Y%m%d_%H%M%S', time.localtime(现在))}_{int((现在 % 1) * 1000):03d}"
            世界标识 = _世界文件名标识(规范世界)
            星数标识 = "na" if 星数 is None else str(int(星数))
            摧毁标识 = "na" if 摧毁率 is None else str(int(round(float(摧毁率))))
            结果标识 = str(结果 or "").strip() or "unknown"
            文件名 = (
                f"low_star_{世界标识}_{时间戳}_streak{当前连续}"
                f"_s{星数标识}_d{摧毁标识}_{结果标识}.png"
            )
            目标路径 = self.输出目录 / 文件名
            if not _写入复盘PNG(目标路径, 屏幕图像):
                self._日志(日志回调, f"[{规范世界}] 低星复盘截图 PNG 编码失败，跳过留档")
                return None
            self.累计留档数 += 1
            # 用户 2026-12-12 同意自动删最旧的：只删本功能自己存的 low_star_*.png。
            旧图 = sorted(self.输出目录.glob("low_star_*.png"), key=lambda 文件: (文件.stat().st_mtime, 文件.name))
            for 文件 in 旧图[:-self.最大留档数]:
                文件.unlink(missing_ok=True)
            self._日志(
                日志回调,
                f"[{规范世界}] 连续第 {当前连续} 场低星战局（星数={星数标识}，摧毁率={摧毁标识}%），"
                f"已自动留档复盘截图：{目标路径}",
            )
            return 目标路径
        except Exception as 异常:
            self._日志(日志回调, f"[{规范世界}] 低星战局复盘留档失败（不影响正常结算）：{异常}")
            return None


# ------------------------------------------------------------------ 满仓顺手刷墙策略
_已知储存上限档位 = (
    100_000, 200_000, 300_000, 500_000,
    1_000_000, 2_000_000, 4_000_000, 6_000_000,
    8_000_000, 10_000_000, 12_000_000, 14_000_000,
    16_000_000, 18_000_000, 20_000_000, 22_000_000,
    22_500_000, 31_000_000,
)


def _安全整数(值: Any) -> int:
    try:
        return max(0, int(float(str(值).replace(",", "").strip())))
    except (TypeError, ValueError, OverflowError):
        return 0


def _向上取最近档位(数值: int) -> int:
    for 档位 in _已知储存上限档位:
        if 档位 >= 数值:
            return 档位
    return 数值


def 推断金水储存参考上限(
    家乡资源: dict,
    历史峰值: dict | None = None,
    显式上限: dict | None = None,
) -> dict[str, int]:
    """基于显式上限、已确认最高历史档位推断当前金币/圣水储存上限。

    防止高本账号（如 31M 上限）在未触顶前路过 18M/20M/22M 容差带时被误吸附为满仓。
    """
    from 工具包.工具函数 import _资源接近已知上限

    历史金币 = _安全整数(历史峰值.get("金币", 0)) if isinstance(历史峰值, dict) else 0
    历史圣水 = _安全整数(历史峰值.get("圣水", 0)) if isinstance(历史峰值, dict) else 0
    当前金币 = _安全整数(家乡资源.get("金币", 0)) if isinstance(家乡资源, dict) else 0
    当前圣水 = _安全整数(家乡资源.get("圣水", 0)) if isinstance(家乡资源, dict) else 0

    # rc183 实机：库里残留过 OCR 误读的“已确认”金币 72,789,449（真实上限 31M），
    # 旧逻辑把它当成全局峰值抬高参考上限到 72.8M，导致 31M/31M 双满仓也永远
    # 不触发满仓刷墙。超过最高已知档位（含容差）的数值只可能是误读，不参与推断。
    _可信上界 = int(_已知储存上限档位[-1] * 1.05)
    if 历史金币 > _可信上界:
        历史金币 = 0
    if 历史圣水 > _可信上界:
        历史圣水 = 0
    全局峰值 = max(
        [值 for 值 in (历史金币, 历史圣水, 当前金币, 当前圣水) if 值 <= _可信上界] or [0]
    )
    # 仅基于历史已确认触顶的档位确立参考上限；若任一资源已明显超过该历史档位，
    # 说明账号真实上限更高（如 31M），将共享上限抬高到不低于全局峰值的档位，
    # 但绝不在缺少历史峰值时把当前路过值（如 19.8M）凭空吸附为 20M 上限。
    共享上限下界 = 0
    for 候选值, 类型 in ((历史金币, "金币"), (历史圣水, "圣水")):
        if 候选值 > 0 and _资源接近已知上限(候选值, 类型):
            档位 = min(_已知储存上限档位, key=lambda d: abs(候选值 - d))
            共享上限下界 = max(共享上限下界, 档位)
    if 共享上限下界 > 0 and 全局峰值 > int(共享上限下界 * 1.05):
        共享上限下界 = max(共享上限下界, _向上取最近档位(全局峰值))

    # 无显式上限且无历史峰值佐证时，仅接受“双仓同时接近同一已知档位”或“双仓完全相同的整十万高额满仓值”
    无历史双仓档位 = 0
    if 共享上限下界 == 0 and 当前金币 > 0 and 当前圣水 > 0:
        if _资源接近已知上限(当前金币, "金币") and _资源接近已知上限(当前圣水, "圣水"):
            金档 = min(_已知储存上限档位, key=lambda d: abs(当前金币 - d))
            水档 = min(_已知储存上限档位, key=lambda d: abs(当前圣水 - d))
            if 金档 == 水档:
                无历史双仓档位 = 金档
        elif (
            当前金币 == 当前圣水
            and 1_000_000 <= 当前金币 <= _可信上界
            and 当前金币 % 100_000 == 0
        ):
            无历史双仓档位 = 当前金币

    结果: dict[str, int] = {}
    for 类型 in ("金币", "圣水"):
        if isinstance(显式上限, dict):
            显式值 = _安全整数(显式上限.get(类型, 0))
            if 显式值 > 0:
                结果[类型] = 显式值
                continue

        if 共享上限下界 > 0:
            结果[类型] = 共享上限下界
        elif 无历史双仓档位 > 0:
            结果[类型] = 无历史双仓档位
    return 结果


_夜世界常见储存上限档位 = (
    100_000, 150_000, 200_000, 300_000, 500_000, 750_000, 1_000_000,
    1_200_000, 1_500_000, 2_000_000, 2_500_000, 3_000_000, 3_500_000,
    4_000_000, 4_500_000, 5_000_000, 5_500_000, 6_000_000, 6_500_000, 7_000_000,
)


def 读取金水进度条占比(
    图像: Any,
    *,
    仅资源栏区域: bool = False,
    世界: str = "主世界",
) -> dict[str, float]:
    """直接读取主世界/夜世界右上角金币与圣水进度条的真实视觉填充占比（0.0~1.0）。

    每个大本营、每个夜世界建筑大师大本营、乃至同一账号的金库/圣水瓶等级都可能不同；
    结合视觉进度条占比与 OCR 数值，可独立反推出每个世界、每种货币的真实峰值上限与 90% 线。
    """
    try:
        import cv2
    except Exception:
        记录当前异常()
        return {}
    if 图像 is None or not hasattr(图像, "shape") or getattr(图像, "ndim", 0) != 3:
        return {}
    h, w = 图像.shape[:2]
    if h < 70 or w < 150:
        return {}
    try:
        if 仅资源栏区域 and 世界 == "夜世界":
            # 夜世界资源裁剪区域 (593, 3, 793, 105) -> 200x102
            缩图 = cv2.resize(图像, (200, 102), interpolation=cv2.INTER_AREA)
            x1, x2 = 29, 175
            行配置 = (
                ("金币进度条占比", 17, 20, 14, 36),
                ("圣水进度条占比", 57, 60, 125, 168),
            )
        elif 仅资源栏区域:
            # 主世界资源栏OCR区域现在从 620 裁（宽 180），以前从 590 裁（宽 210、高 140 或 160）。
            # 12/4 改了裁法这里没跟上，一直拉宽了量：73% 读成 86%，77% 就当成快满（12/22 查出来）。
            宽 = 180 if w <= 195 else 210
            参考高 = 140 if h <= 148 else 160
            缩图 = cv2.resize(图像, (宽, 参考高), interpolation=cv2.INTER_AREA)
            x1, x2 = 宽 - 178, 宽 - 32  # 对应全屏 622..768
            行配置 = (
                ("金币进度条占比", 20, 23, 14, 32),
                ("圣水进度条占比", 60, 63, 125, 168),
            )
        else:
            缩图 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            x1, x2 = 622, 768
            行配置 = (
                ("金币进度条占比", 20, 23, 14, 32),
                ("圣水进度条占比", 60, 63, 125, 168),
            )
        hsv = cv2.cvtColor(缩图, cv2.COLOR_BGR2HSV)
        结果: dict[str, float] = {}
        for 键, y1, y2, h_lo, h_hi in 行配置:
            带 = hsv[y1:y2, x1:x2]
            if 带.size == 0:
                continue
            命中 = (
                (带[:, :, 0] >= h_lo)
                & (带[:, :, 0] <= h_hi)
                & (带[:, :, 1] >= 75)
                & (带[:, :, 2] >= 90)
            ).any(axis=0)
            # 金条的颜色在 24～28；几乎空了时透出来的草地在 34～35，算进来就成了 100%（12/24 2 本号 134 金币去刷墙）。
            # 条是从右往左涨的：只认右边连着的那一段，左边空着的地方透出来的草地、沙地不算
            空档 = 0
            长 = 0
            for 第几, 中 in enumerate(命中[::-1], 1):
                空档 = 0 if 中 else 空档 + 1
                if 空档 > 5:
                    break
                长 = 第几 if 中 else 长
            结果[键] = round(长 / len(命中), 3)
        return 结果
    except Exception:
        记录当前异常()
        return {}


def 读取主世界金水进度条占比(
    图像: Any,
    *,
    仅资源栏区域: bool = False,
) -> dict[str, float]:
    return 读取金水进度条占比(图像, 仅资源栏区域=仅资源栏区域, 世界="主世界")


def _规整推断容量上限(原始估算: int, 世界: str) -> int:
    """将反推上限规整到干净档位（优先吸附误差 <=6% 的已知游戏储罐档位，否则按 10万/5万 取整）。"""
    档位表 = _夜世界常见储存上限档位 if 世界 == "夜世界" else _已知储存上限档位
    最高可信 = 8_000_000 if 世界 == "夜世界" else 35_000_000
    值 = max(50_000, min(最高可信, int(原始估算)))
    最近档 = min(档位表, key=lambda d: abs(d - 值))
    if abs(最近档 - 值) / max(1, 最近档) <= 0.06:
        return int(最近档)
    步进 = 50_000 if 世界 == "夜世界" else 100_000
    return max(步进, int(round(值 / 步进)) * 步进)


def 解析资源栏储量弹窗(ocr结果) -> dict[str, int]:
    """解析点击右上角资源栏弹出的「最大储量 / 宝库中」提示窗 OCR 结果。"""
    import re as _re
    import unicodedata as _ud

    条目们: list[tuple[float, float, float, float, str]] = []
    for 项 in ocr结果 or []:
        if not isinstance(项, (list, tuple)) or len(项) < 2 or not 项[0]:
            continue
        try:
            xs = [float(p[0]) for p in 项[0]]
            ys = [float(p[1]) for p in 项[0]]
            x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
        except (TypeError, ValueError, IndexError):
            continue
        原文 = _ud.normalize("NFKC", str(项[1] or "")).strip()
        if 原文:
            条目们.append((x1, y1, x2, y2, 原文))

    def _提取正整数(文: str) -> int | None:
        数字 = "".join(ch for ch in 文 if ch.isdigit())
        if not 数字:
            return None
        try:
            val = int(数字)
            return val if val > 0 else None
        except ValueError:
            return None

    结果: dict[str, int] = {}
    标签映射 = (
        ("最大储量", ("最大储量", "最大儲量", "最大容量", "max")),
        ("宝库中", ("宝库中", "寶庫中", "treasury")),
    )
    for 字段名, 关键词们 in 标签映射:
        for x1, y1, x2, y2, 原文 in 条目们:
            低 = 原文.replace(" ", "").lower()
            if not any(词 in 低 for 词 in 关键词们):
                continue
            # 1) 同框带数字（如 "最大储量：22 500 000"）
            后段 = _re.split(r"[:：]", 原文, maxsplit=1)[-1] if (":" in 原文 or "：" in 原文) else 原文
            同框数 = _提取正整数(后段)
            if 同框数 is not None and 同框数 >= 1_000:
                结果[字段名] = 同框数
                break
            # 2) 同行右侧相邻数字框（实机最常见：(598,63,'最大储量：') + (709,62,'22 500000')）
            cy = (y1 + y2) / 2.0
            同行候选 = []
            for ox1, oy1, ox2, oy2, o文 in 条目们:
                ocy = (oy1 + oy2) / 2.0
                if abs(ocy - cy) > 18.0 or ox1 < x2 - 12.0:
                    continue
                if any(词 in o文.replace(" ", "").lower() for 词 in 关键词们):
                    continue
                数 = _提取正整数(o文)
                if 数 is not None:
                    同行候选.append((ox1 - x2, 数))
            if 同行候选:
                同行候选.sort(key=lambda t: t[0])
                结果[字段名] = 同行候选[0][1]
                break
    return 结果


def 直读资源栏最大储量(
    上下文: Any,
    世界: str = "主世界",
    *,
    强制: bool = False,
    ocr引擎: Any = None,
    当前资源: dict | None = None,
) -> dict[str, int]:
    """直接安全点击主世界或夜世界右上角资源栏，读取游戏原生的「最大储量」精确上限。

    - 主世界与夜世界完全独立存储，绝不混用。
    - 点击点固定在资源条中部 (700,32)/(700,72)/(700,114)，远离下方宝石 '+' (y≈156)。
    - 每会话每个世界只测一次（除非强制、超 6 小时、或当前余额超过已存上限触发重测）。
    """
    if 世界 not in ("主世界", "夜世界"):
        return {}
    op = getattr(上下文, "op", None)
    取图 = getattr(op, "获取屏幕图像cv", None)
    点击 = getattr(上下文, "点击已确认安全按钮", None) or getattr(上下文, "点击", None)
    if not callable(取图) or not callable(点击):
        return {}

    数据库 = getattr(上下文, "数据库", None)
    全档案: dict[str, Any] = {}
    if 数据库 is not None and callable(getattr(数据库, "获取最新完整状态", None)):
        try:
            完整态 = 数据库.获取最新完整状态()
            数据 = getattr(完整态, "状态数据", None)
            if isinstance(数据, dict) and isinstance(数据.get("储罐容量档案"), dict):
                全档案 = dict(数据["储罐容量档案"])
        except Exception:
            记录当前异常()
            全档案 = {}

    旧世界档案 = 全档案.get(世界) if isinstance(全档案.get(世界), dict) else {}
    now = time.time()
    会话标记 = f"_已直读资源栏最大储量_{世界}"
    必检币种 = ("金币", "圣水")
    需要重测 = bool(强制)
    if not 需要重测:
        if not getattr(上下文, 会话标记, False):
            # 本会话首次进入该世界：检查是否已有 6 小时内的「资源栏实测」精确值
            全已实测 = all(
                isinstance(旧世界档案.get(币), dict)
                and str(旧世界档案[币].get("来源") or "") == "资源栏实测"
                and int(旧世界档案[币].get("上限", 0) or 0) > 0
                and (now - float(旧世界档案[币].get("更新时间", 0) or 0)) < 6 * 3600
                for 币 in 必检币种
            )
            if not 全已实测:
                需要重测 = True
        if isinstance(当前资源, dict):
            for 币 in 必检币种:
                现值 = _安全整数(当前资源.get(币, 0))
                旧限 = _安全整数((旧世界档案.get(币) or {}).get("上限", 0))
                if 现值 > 0 and 旧限 > 0 and 现值 > int(旧限 * 1.02):
                    需要重测 = True
                    break
    if not 需要重测:
        return {
            币: int(旧世界档案[币]["上限"])
            for 币 in ("金币", "圣水", "黑油")
            if isinstance(旧世界档案.get(币), dict) and int(旧世界档案[币].get("上限", 0) or 0) > 0
        }

    # 切世界/页面安全门：仅在已确认的目标世界主页点击资源条
    识别 = getattr(上下文, "识别点击画面", None)
    if callable(识别):
        try:
            try:
                页 = 识别(强制=True)
            except TypeError:
                页 = 识别()
            期望页 = "主世界主页" if 世界 == "主世界" else "夜世界主页"
            页名 = str(getattr(页, "页面", "") or "")
            世名 = str(getattr(页, "世界", "") or "")
            if 页名 and 页名 != 期望页:
                return {}
            if 世名 and 世名 != 世界:
                return {}
        except Exception:
            记录当前异常()

    引擎 = ocr引擎
    if 引擎 is None:
        获取引擎 = getattr(上下文, "获取OCR引擎", None)
        if callable(获取引擎):
            try:
                引擎 = 获取引擎()
            except Exception:
                记录当前异常()
                引擎 = None
    if 引擎 is None:
        return {}

    栏列表 = (
        (("金币", (700, 32), 35_000_000), ("圣水", (700, 72), 35_000_000), ("黑油", (700, 114), 1_000_000))
        if 世界 == "主世界"
        else (("金币", (700, 32), 8_000_000), ("圣水", (700, 72), 8_000_000))
    )
    延时 = getattr(上下文, "脚本延时", None)
    实测上限: dict[str, int] = {}
    实测宝库: dict[str, int] = {}

    def _点击栏(tx: int, ty: int, ms: int) -> bool:
        try:
            try:
                return 点击(tx, ty, 延时=ms, 是否精确点击=True) is not False
            except TypeError:
                return 点击(tx, ty, 延时=ms) is not False
        except Exception:
            记录当前异常()
            return False

    from 模块 import 账号接管, 账号档案

    低本 = 世界 == "主世界" and (账号档案.自己几本() or 99) <= 4       # 2 本的仓库只装 4,000
    for 币, (tx, ty), 合理上界 in 栏列表:
        最低合理 = 1_000 if 币 == "黑油" or 低本 else 10_000
        已打开 = False
        if 币 == "黑油":
            # rc385：6 本以下第三栏是宝石，点下去就是花真钱的宝石商店
            整图 = 取图(0, 0, 800, 600)
            if 整图 is None or 账号接管.还没有黑油(整图):
                continue
        try:
            for 尝试 in range(2):
                if not _点击栏(tx, ty, 450):
                    break
                if callable(延时):
                    延时(120)
                弹窗图 = 取图(420, 25, 795, 240)
                if 弹窗图 is None or getattr(弹窗图, "size", 0) == 0:
                    break
                返回 = 引擎(弹窗图)
                ocr项 = 返回[0] if isinstance(返回, tuple) else 返回
                解析 = 解析资源栏储量弹窗(ocr项)
                上限值 = _安全整数(解析.get("最大储量", 0))
                if 最低合理 <= 上限值 <= 合理上界:
                    实测上限[币] = 上限值
                    if 解析.get("宝库中"):
                        实测宝库[币] = _安全整数(解析["宝库中"])
                    已打开 = True
                    break
                # 第 1 次点击可能恰好关闭了上一个残留提示窗，允许补点一次
                if 尝试 == 0 and callable(延时):
                    延时(200)
        except Exception:
            记录当前异常()
        finally:
            if 已打开:
                # 再点一次同一资源条立即收起提示窗，恢复干净主页
                _点击栏(tx, ty, 260)

    setattr(上下文, 会话标记, True)
    if not 实测上限:
        return {}

    新世界档案 = dict(旧世界档案)
    for 币, 上限值 in 实测上限.items():
        旧项 = 新世界档案.get(币) if isinstance(新世界档案.get(币), dict) else {}
        新世界档案[币] = {
            "上限": int(上限值),
            "触发90": int(round(上限值 * 0.90)),
            "来源": "资源栏实测",
            "上次占比": float(旧项.get("上次占比", 0.0) or 0.0),
            "更新时间": int(now),
        }
        if 币 in 实测宝库:
            新世界档案[币]["宝库中"] = int(实测宝库[币])

    全档案[世界] = 新世界档案
    if 数据库 is not None and callable(getattr(数据库, "更新状态", None)):
        try:
            数据库.更新状态("储罐容量档案", 全档案)
        except Exception:
            记录当前异常()

    if callable(getattr(上下文, "置脚本状态", None)):
        片段 = []
        for 币 in ("金币", "圣水", "黑油"):
            if 币 in 实测上限:
                限 = 实测上限[币]
                if 币 in ("金币", "圣水"):
                    片段.append(f"{币}最大储量 {限:,}（90%={int(round(限 * 0.90)):,}）")
                else:
                    片段.append(f"{币}最大储量 {限:,}")
        if 片段:
            上下文.置脚本状态(f"[储罐实测] {世界}：" + "、".join(片段))

    return {
        币: int(新世界档案[币]["上限"])
        for 币 in ("金币", "圣水", "黑油")
        if isinstance(新世界档案.get(币), dict) and int(新世界档案[币].get("上限", 0) or 0) > 0
    }


def 校准单世界储罐容量(
    世界: str,
    资源字典: dict,
    旧世界档案: dict | None = None,
    *,
    当前时间: float | None = None,
) -> tuple[dict[str, dict[str, Any]], bool]:
    """按本、按世界、按金币/圣水独立识别当前账号的储罐峰值与 90% 触发线（支持切号自动重校准）。"""
    now = time.time() if 当前时间 is None else float(当前时间)
    新档案: dict[str, dict[str, Any]] = {
        币: dict(旧世界档案[币])
        for 币 in ("金币", "圣水", "黑油")
        if isinstance(旧世界档案, dict) and isinstance(旧世界档案.get(币), dict)
    }
    if not isinstance(资源字典, dict) or 资源字典.get("识别成功") is False:
        return 新档案, False

    合理上界 = 8_000_000 if 世界 == "夜世界" else 35_000_000
    有变更 = False

    for 币 in ("金币", "圣水"):
        当前值 = _安全整数(资源字典.get(币, 0))
        if not (10_000 <= 当前值 <= 合理上界):
            continue
        原始占比 = 资源字典.get(f"{币}进度条占比")
        占比 = (
            float(原始占比)
            if isinstance(原始占比, (int, float)) and not isinstance(原始占比, bool)
            else None
        )
        旧项 = 新档案.get(币) or {}
        旧上限 = _安全整数(旧项.get("上限", 0))
        旧来源 = str(旧项.get("来源") or "")

        目标上限 = 旧上限
        目标来源 = 旧来源

        if 旧来源 == "资源栏实测" and 旧上限 > 0:
            # 已通过点击资源栏拿到游戏原生精确「最大储量」：不被粗略进度条反推覆盖！
            # 仅在当前余额超出实测上限（升级了储罐/切大号），或实测已超过 60 秒且满条极低（真切小号，<=78%）时更新。
            旧更新 = _安全整数(旧项.get("更新时间", 0))
            if 当前值 > int(旧上限 * 1.02):
                目标上限 = 当前值
                目标来源 = "实测新峰值"
            elif (
                占比 is not None
                and 占比 >= 0.985
                and (now - 旧更新 >= 60 or 旧更新 <= 0)
                and 当前值 <= int(旧上限 * 0.78)
            ):
                目标上限 = 当前值
                目标来源 = "实测满仓"
        elif 占比 is not None and 占比 >= 0.96:
            # 进度条已实测满仓：当前值就是本账号该储罐的真实峰值（切小号/混级储罐立刻生效）
            目标上限 = 当前值
            目标来源 = "实测满仓"
        elif 占比 is not None and 0.30 <= 占比 < 0.96:
            估算 = _规整推断容量上限(int(round(当前值 / max(0.30, 占比))), 世界)
            if 估算 >= 当前值:
                if 旧上限 <= 0:
                    目标上限 = 估算
                    目标来源 = "进度条反推"
                elif 旧来源 == "实测满仓":
                    # 仅在明显切号（偏差 >=22% 且占比 >=0.45）或升级储罐（当前值超旧上限）时覆盖实测满仓
                    if 当前值 > 旧上限 or (占比 >= 0.45 and abs(估算 - 旧上限) / max(1, 旧上限) >= 0.22):
                        目标上限 = 估算
                        目标来源 = "进度条重校准"
                else:
                    # 占比越高越准；或偏差 >=15% 时及时刷新
                    if 占比 >= float(旧项.get("上次占比", 0.0) or 0.0) - 0.05 or abs(估算 - 旧上限) / max(1, 旧上限) >= 0.15:
                        目标上限 = 估算
                        目标来源 = "进度条反推"

        if 目标上限 > 0 and 当前值 > 目标上限:
            目标上限 = 当前值
            目标来源 = "实测新峰值"

        if 目标上限 > 0 and (目标上限 != 旧上限 or 目标来源 != 旧来源):
            新档案[币] = {
                "上限": int(目标上限),
                "触发90": int(round(目标上限 * 0.90)),
                "来源": 目标来源,
                "上次占比": round(占比, 3) if 占比 is not None else float(旧项.get("上次占比", 0.0) or 0.0),
                "更新时间": int(now),
            }
            if 目标上限 != 旧上限:
                有变更 = True

    return 新档案, 有变更


def 更新储罐容量档案(上下文: Any, 世界: str, 资源字典: dict) -> dict[str, int]:
    """读取并更新数据库中的分世界、分货币储罐容量档案，返回 {金币: 上限, 圣水: 上限}。"""
    数据库 = getattr(上下文, "数据库", None)
    全档案: dict[str, Any] = {}
    if 数据库 is not None and callable(getattr(数据库, "获取最新完整状态", None)):
        try:
            完整态 = 数据库.获取最新完整状态()
            状态数据 = getattr(完整态, "状态数据", None)
            if isinstance(状态数据, dict) and isinstance(状态数据.get("储罐容量档案"), dict):
                全档案 = dict(状态数据["储罐容量档案"])
        except Exception:
            记录当前异常()
            全档案 = {}

    旧世界档案 = 全档案.get(世界) if isinstance(全档案.get(世界), dict) else {}
    新世界档案, 有变更 = 校准单世界储罐容量(世界, 资源字典, 旧世界档案)
    if 新世界档案:
        全档案[世界] = 新世界档案
        if 数据库 is not None and callable(getattr(数据库, "更新状态", None)):
            try:
                数据库.更新状态("储罐容量档案", 全档案)
            except Exception:
                记录当前异常()
        if 有变更 and callable(getattr(上下文, "置脚本状态", None)):
            片段 = []
            for 币 in ("金币", "圣水"):
                项 = 新世界档案.get(币)
                if isinstance(项, dict) and 项.get("上限"):
                    片段.append(
                        f"{币}峰值 {int(项['上限']):,}（90%={int(项['触发90']):,}，{项.get('来源', '')}）"
                    )
            if 片段:
                上下文.置脚本状态(f"[储罐容量] {世界}：" + "、".join(片段))

    return {
        币: int(新世界档案[币]["上限"])
        for 币 in ("金币", "圣水")
        if isinstance(新世界档案.get(币), dict) and int(新世界档案[币].get("上限", 0) or 0) > 0
    }


def 金水是否达到刷墙阈值(
    家乡资源: dict,
    阈值比例: int = 90,
    历史峰值: dict | None = None,
    显式上限: dict | None = None,
) -> tuple[bool, list[str]]:
    """判断主世界金币或圣水是否达到顺手刷墙阈值比例（视觉进度条 + 数值档位双路径）。"""
    if not isinstance(家乡资源, dict):
        return False, []
    try:
        比例 = max(50, min(100, int(阈值比例)))
    except (TypeError, ValueError):
        比例 = 90

    from 工具包.工具函数 import 进度条明显没满

    命中说明: list[str] = []
    已命中币种: set[str] = set()

    # 1) 视觉进度条占比直判（实机 96% 满仓读约 0.95，留 3% 视觉容差；不受混合储罐或首位 OCR 漏字影响）
    视觉门槛 = max(0.50, (比例 - 3) / 100.0)
    for 类型, 键 in (("金币", "金币进度条占比"), ("圣水", "圣水进度条占比")):
        占比 = 家乡资源.get(键)
        if isinstance(占比, (int, float)) and not isinstance(占比, bool):
            占比值 = float(占比)
            # 识别失败时（例如满仓首位被吞）仅在视觉条 >= 0.90 强确信爆满时才放行
            当前门槛 = max(0.90, 视觉门槛) if 家乡资源.get("识别成功") is False else 视觉门槛
            if 占比值 >= 当前门槛:
                已命中币种.add(类型)
                当前值 = _安全整数(家乡资源.get(类型, 0))
                命中说明.append(f"{类型}进度条 {占比值:.0%}（余额 {当前值:,}）")

    if 家乡资源.get("识别成功") is False:
        return bool(命中说明), 命中说明

    # 2) 按本/按货币独立储罐参考上限（优先已校准储罐参考上限，其次历史峰值/档位推断）
    合并显式上限 = dict(显式上限) if isinstance(显式上限, dict) else {}
    自带上限 = 家乡资源.get("储罐参考上限")
    if isinstance(自带上限, dict):
        for 币 in ("金币", "圣水"):
            if not 合并显式上限.get(币) and _安全整数(自带上限.get(币, 0)) > 0:
                合并显式上限[币] = _安全整数(自带上限[币])
    参考上限 = 推断金水储存参考上限(家乡资源, 历史峰值, 合并显式上限 or None)
    for 类型 in ("金币", "圣水"):
        if 类型 in 已命中币种:
            continue
        上限 = 参考上限.get(类型, 0)
        当前值 = _安全整数(家乡资源.get(类型, 0))
        触发线 = int(上限 * (比例 / 100.0)) if 上限 > 0 else 0
        if 进度条明显没满(家乡资源, 类型, 比例 / 100.0 - 0.08):
            continue        # 数字读大了（如 1 192 000 → 1 920 000），进度条离这条线还远
        if 上限 > 0 and 当前值 >= 触发线:
            命中说明.append(f"{类型} {当前值:,}/{上限:,} ({当前值 / 上限:.0%}，{比例}%线={触发线:,})")
    return bool(命中说明), 命中说明


def 检查是否存在可用工人(
    上下文: Any,
    *,
    允许刷新: bool = True,
    工人刷新任务类: Any = None,
) -> tuple[bool, str]:
    """检查主世界是否存在真正空闲的建筑工人（排除哥布林假空闲 1/7）。"""
    def _读取状态() -> dict | None:
        数据库 = getattr(上下文, "数据库", None)
        if 数据库 is None:
            return None
        完整状态 = 数据库.获取最新完整状态()
        数据 = getattr(完整状态, "状态数据", None)
        if not isinstance(数据, dict):
            return None
        工人 = 数据.get("工人状态")
        return 工人 if isinstance(工人, dict) else None

    状态 = _读取状态()
    现在 = time.time()
    需要刷新 = (
        状态 is None
        or (现在 - float(状态.get("更新时间", 0) or 0)) > 120.0
    )
    if 需要刷新 and 允许刷新 and getattr(上下文, "op", None) is not None:
        try:
            if 工人刷新任务类 is None:
                工人刷新任务类 = 任务端口.取("更新工人状态任务")
            if bool(工人刷新任务类(上下文).执行()):
                状态 = _读取状态()
        except Exception as 异常:
            记录当前异常()
            return False, f"刷新工人状态失败：{异常}"

    if not isinstance(状态, dict):
        return False, "缺少有效的建筑工人状态"
    try:
        空闲工人 = int(状态["空闲工人"])
        工人总数 = int(状态["工人总数"])
        更新时间 = float(状态["更新时间"])
    except (KeyError, TypeError, ValueError):
        return False, "建筑工人状态字段无效"

    if time.time() - 更新时间 > 120.0:
        return False, "建筑工人状态已过期（超过 2 分钟）"
    if 空闲工人 <= 0:
        return False, f"无空闲建筑工人（{空闲工人}/{工人总数}）"
    if 工人总数 == 7 and 空闲工人 == 1:
        return False, "检测到哥布林活动工人（1/7），实际无免费建筑工人"
    if not (0 < 空闲工人 <= 工人总数 <= 7):
        return False, f"建筑工人数量异常（{空闲工人}/{工人总数}）"
    return True, f"可用建筑工人 {空闲工人}/{工人总数}"


def 尝试满仓顺手刷墙(
    机器人: Any,
    上下文: Any,
    家乡资源: dict,
    历史峰值: dict | None = None,
    *,
    允许刷新工人: bool = True,
    显式上限: dict | None = None,
    墙任务类: Any = None,
    工人刷新任务类: Any = None,
    阈值比例: int | None = None,
    不看阈值: str = "",
) -> bool:
    """满仓/超阈值时安全顺手刷城墙，防止单边或双边资源溢出且绝不阻塞主循环。

    ``不看阈值``：调用的人已经决定要刷，这里写原因。
    """
    设置 = getattr(机器人, "设置", None) or getattr(上下文, "设置", None)
    if not (
        bool(getattr(设置, "满仓自动顺手刷墙", False))
        or bool(getattr(设置, "开启刷墙", False))
    ):
        return False

    try:
        阈值比例 = max(50, min(100, int(阈值比例 or getattr(设置, "刷墙资源阈值比例", 90) or 90)))
    except (TypeError, ValueError):
        阈值比例 = 90
    原始上限 = getattr(设置, "单次顺手刷墙上限", 0)
    if isinstance(原始上限, bool) or 原始上限 is None:
        最大块数: int | None = None
    else:
        try:
            数值 = int(原始上限)
            最大块数 = None if 数值 <= 0 else max(1, min(999, 数值))
        except (TypeError, ValueError):
            最大块数 = None

    达到阈值, 命中资源 = 金水是否达到刷墙阈值(
        家乡资源, 阈值比例=阈值比例, 历史峰值=历史峰值, 显式上限=显式上限
    ) if not 不看阈值 else (True, [不看阈值])
    if not 达到阈值:
        return False
    if 金水是否达到刷墙阈值(家乡资源, 阈值比例=90, 历史峰值=历史峰值, 显式上限=显式上限)[0]:
        任务端口.取("刷墙记一笔")(getattr(上下文, "数据库", None), "满仓")

    置状态 = getattr(上下文, "置脚本状态", None)
    def _记录(文本: str) -> None:
        if callable(置状态):
            try:
                置状态(文本)
            except Exception:
                记录当前异常()

    有可用工人, 工人说明 = 检查是否存在可用工人(
        上下文, 允许刷新=允许刷新工人, 工人刷新任务类=工人刷新任务类
    )
    if not 有可用工人:
        _记录(f"满仓顺手刷墙跳过：{工人说明}（{', '.join(命中资源)}）")
        return False

    if 最大块数 is None:
        _记录(
            f"触发满仓顺手刷墙（{', '.join(命中资源)}，{工人说明}）："
            "不限块数，将持续刷墙直到资源不足或无空闲工人"
        )
    else:
        _记录(
            f"触发满仓顺手刷墙（{', '.join(命中资源)}，{工人说明}）："
            f"本次最多尝试升级 {最大块数} 块城墙"
        )
    原需要资源 = bool(getattr(上下文, "刷墙需要资源", False))
    原顺手标记 = bool(getattr(上下文, "_顺手刷墙模式", False))
    原阈值判定 = getattr(上下文, "_顺手刷墙已降到阈值以下", None)
    原限定资源 = getattr(上下文, "_满仓刷墙限定资源", None)
    # 只要单边（如圣水）快满触发刷墙，不锁死未满的另一边：优先消耗余额更高的货币，并顺手把金水都刷到不够为止
    上下文._满仓刷墙限定资源 = None
    上下文._顺手刷墙模式 = True

    def _已降到阈值以下() -> bool:
        """读最新已确认资源；读取或解析失败时 fail-closed 返回 True（立即停止继续刷墙）。"""
        数据库 = getattr(上下文, "数据库", None)
        if 数据库 is None:
            return True
        try:
            if not 任务端口.取("更新家乡资源状态任务")(上下文).执行():
                return True
            状态 = 数据库.获取最新完整状态()
            资源 = (getattr(状态, "状态数据", None) or {}).get("家乡资源")
            if not isinstance(资源, dict) or 资源.get("识别成功") is False:
                return True
            仍达标, _ = 金水是否达到刷墙阈值(
                资源, 阈值比例=阈值比例, 历史峰值=历史峰值, 显式上限=显式上限
            )
        except Exception:
            记录当前异常()
            return True
        return not 仍达标

    # 不限块数模式（单次顺手刷墙上限 == 0）时，不设阈值早停：一直刷到真正资源不足才停
    上下文._顺手刷墙已降到阈值以下 = None if 最大块数 is None else _已降到阈值以下
    上下文._本次顺手刷墙成功块数 = 0

    try:
        if 墙任务类 is None:
            墙任务类 = 任务端口.取("城墙升级任务")
        try:
            任务 = 墙任务类(上下文, 最大升级块数=最大块数, 忽略开关=True)
        except TypeError:
            任务 = 墙任务类(上下文)

        try:
            结果 = bool(任务.执行(最大升级块数=最大块数, 忽略开关=True))
        except TypeError:
            结果 = bool(任务.执行())
        实际升级数 = int(getattr(上下文, "_本次顺手刷墙成功块数", 0) or 0)
        if 实际升级数 > 0:
            上下文._最近存在合法消耗 = True
            任务端口.取("刷墙记一笔")(getattr(上下文, "数据库", None), "刷墙")
            _记录(f"满仓顺手刷墙完成：本次已升级 {实际升级数} 块城墙，继续原打鱼/任务流程")
            return True
        if 结果:
            _记录("满仓顺手刷墙检查完成：本次未升级城墙，安全继续原任务流程")
            return True
        _记录("满仓顺手刷墙未完成，已安全跳过并继续原打鱼/任务流程")
        return False
    except SystemExit:
        raise
    except Exception as 异常:
        from 核心.异常 import 主机内存保护暂停请求
        if isinstance(异常, 主机内存保护暂停请求):
            raise
        _记录(f"满仓顺手刷墙异常，已安全跳过不阻塞主循环：{异常}")
        return False
    finally:
        上下文.刷墙需要资源 = 原需要资源
        上下文._顺手刷墙模式 = 原顺手标记
        上下文._顺手刷墙已降到阈值以下 = 原阈值判定
        上下文._满仓刷墙限定资源 = 原限定资源


def 主世界黑油上限(数据库: Any, 设置值: int) -> int:
    """rc260：优先用点资源栏实测到的黑油「最大储量」，没有才用设置里的「黑水仓容量」。

    设置默认 50 万（大号的值），这台 16 本号实测只有 26 万：黑油永远判成没满，
    炼金术士（黑油满了换金币）从不触发，宝库多领的黑油也会溢出。
    """
    try:
        数据 = getattr(数据库.获取最新完整状态(), "状态数据", None) or {}
        项 = ((数据.get("储罐容量档案") or {}).get("主世界") or {}).get("黑油") or {}
        if str(项.get("来源") or "") == "资源栏实测":
            值 = int(项.get("上限") or 0)
            if 1_000 <= 值 <= 1_000_000:
                return 值
    except Exception:
        记录当前异常()
    return int(设置值 or 0)


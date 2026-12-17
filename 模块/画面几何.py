"""设备画面几何：让识别与点击不依赖某一个固定分辨率。

背景
----
任务流程统一在 800×600 的逻辑画布上工作；ADB 截图层把任意尺寸的设备
画面各向异性地缩放到这个画布（x÷(W/800)、y÷(H/600)），点击层用同一套
映射反算回设备坐标，因此坐标在任何尺寸下都自洽。

自 2026-09 起，项目的坐标、页面阈值和回放样本主要是在 MuMu 1280×720
（16:9）拉伸到 800×600 的画布上校准的，所以：

* 任意尺寸的 16:9（1280×720、1600×900、1920×1080、2560×1440）与
  1280×720 在逻辑画布上完全等价，属于已验证配置；
* 早期从 4:3 客户端截取的少量小模板（换兵箭头、飞艇等）在 16:9 画布里
  尺寸不一致：实测 1280×720 上换兵箭头需要按 (sx=0.9, sy=1.2) 缩放模板
  才能达到 0.92~0.96 的分数，原尺度只有 0.66~0.78；
* 其它长宽比（4:3、16:10、20:9 …）中，CoC 的 HUD 按画面高度等比缩放并
  贴边布局，单纯拉伸会让贴边按钮偏离 16:9 校准坐标。

本模块只做纯计算：记录当前设备尺寸、给出模板多尺度候选，以及把
“16:9 校准坐标”按 HUD 锚点换算到其它长宽比。它从不发送输入。
800×600 旧参考尺寸与 16:9 的换算都是恒等变换，原有行为保持不变。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import threading
from typing import Iterable

参考宽度 = 800
参考高度 = 600
# 坐标、模板校准所用的设备长宽比（MuMu 1280×720）。
校准长宽比 = 16.0 / 9.0
# 16:9 长宽比判定容差（相对误差）。
长宽比容差 = 0.03

# 早期 4:3 来源模板相对当前 1280×720 设备的 UI 倍率实测约为 1.44，
# 即“模板来源 UI 单位 ≈ 设备高度 / 500”。只用于生成少量候选尺度，
# 最终仍由各调用方的原阈值把关。
_模板来源高度单位 = 500.0
_倍率扰动 = (0.92, 1.0, 1.08)

_线程状态 = threading.local()
_全局锁 = threading.Lock()
_全局最近尺寸: tuple[int, int] | None = None

锚点名称 = ("左上", "上", "右上", "左", "中", "右", "左下", "下", "右下")


def _规范尺寸(宽度, 高度) -> tuple[int, int] | None:
    try:
        宽 = int(宽度)
        高 = int(高度)
    except (TypeError, ValueError):
        return None
    if 宽 <= 0 or 高 <= 0:
        return None
    return 宽, 高


def 记录设备尺寸(宽度, 高度) -> None:
    """由截图层在拿到真实画面后调用；线程内优先，进程内兜底。"""
    尺寸 = _规范尺寸(宽度, 高度)
    if 尺寸 is None:
        return
    _线程状态.尺寸 = 尺寸
    global _全局最近尺寸
    with _全局锁:
        _全局最近尺寸 = 尺寸


def 清除设备尺寸() -> None:
    """测试和设备切换时清空记录。"""
    _线程状态.尺寸 = None
    global _全局最近尺寸
    with _全局锁:
        _全局最近尺寸 = None


def 当前设备尺寸() -> tuple[int, int] | None:
    尺寸 = getattr(_线程状态, "尺寸", None)
    if 尺寸 is not None:
        return 尺寸
    with _全局锁:
        return _全局最近尺寸


def _解析尺寸(尺寸=None) -> tuple[int, int] | None:
    if 尺寸 is None:
        return 当前设备尺寸()
    try:
        return _规范尺寸(尺寸[0], 尺寸[1])
    except (TypeError, IndexError):
        return None


def 是16比9(宽度, 高度) -> bool:
    尺寸 = _规范尺寸(宽度, 高度)
    if 尺寸 is None:
        return False
    比例 = 尺寸[0] / 尺寸[1]
    return abs(比例 - 校准长宽比) / 校准长宽比 <= 长宽比容差


def 是旧参考尺寸(宽度, 高度) -> bool:
    return _规范尺寸(宽度, 高度) == (参考宽度, 参考高度)


def 坐标恒等(尺寸=None) -> bool:
    """当前设备是否与校准画布等价（无需锚点换算）。

    未知尺寸、任意 16:9、以及历史 800×600 参考尺寸都视为恒等，保证旧
    回放与旧设备行为不变。
    """
    解析 = _解析尺寸(尺寸)
    if 解析 is None:
        return True
    return 是16比9(*解析) or 是旧参考尺寸(*解析)


def 分辨率提示(宽度, 高度) -> str | None:
    """返回分辨率提示文案；已验证配置返回 None。"""
    尺寸 = _规范尺寸(宽度, 高度)
    if 尺寸 is None:
        return None
    宽, 高 = 尺寸
    if 是16比9(宽, 高) or 是旧参考尺寸(宽, 高):
        return None
    return (
        f"[提示] 检测到设备实际分辨率为 {宽}×{高}（长宽比 {宽 / 高:.2f}:1）；"
        "已验证配置为任意尺寸的 16:9（如 1280×720、1920×1080）。"
        "当前比例启用 HUD 锚点换算与模板多尺度回退，属实验性支持，"
        "建议优先使用 16:9 分辨率"
    )


def 模板尺度候选(尺寸=None) -> list[tuple[float, float]]:
    """返回早期 4:3 模板在当前设备画布上的 (sx, sy) 候选尺度。

    800×600 旧参考尺寸或未知尺寸返回空列表——调用方只做原尺度匹配，
    保证原有行为完全不变。其它尺寸按“UI 随设备高度等比缩放”推导：
    sx = k·800/W，sy = k·600/H，k = H/500 附近取少量扰动。
    """
    解析 = _解析尺寸(尺寸)
    if 解析 is None or 是旧参考尺寸(*解析):
        return []
    宽, 高 = 解析
    基准倍率 = 高 / _模板来源高度单位
    候选: list[tuple[float, float]] = []
    for 扰动 in _倍率扰动:
        k = 基准倍率 * 扰动
        sx = round(k * 参考宽度 / 宽, 3)
        sy = round(k * 参考高度 / 高, 3)
        if abs(sx - 1.0) < 0.02 and abs(sy - 1.0) < 0.02:
            continue
        if (sx, sy) not in 候选:
            候选.append((sx, sy))
    return 候选


def _设备与逻辑比例(尺寸) -> tuple[float, float, float, float]:
    宽, 高 = 尺寸
    # 校准设备：与目标设备同高的 16:9 画面。
    校准宽 = 高 * 校准长宽比
    return float(宽), float(高), float(校准宽), float(高)


def 锚点坐标(x, y, 锚: str = "中", 尺寸=None) -> tuple[int, int]:
    """把 16:9 校准画布上的逻辑坐标换算到当前设备的逻辑画布。

    HUD 元素按设备高度等比缩放并贴边：左侧元素保持与左边缘的距离，
    右侧元素保持与右边缘的距离，水平居中元素保持与中线的距离（均以
    设备高度为单位）。纵向逻辑坐标在同高设备之间不变。对 16:9 / 800×600
    / 未知尺寸返回原坐标。
    """
    if 锚 not in 锚点名称:
        raise ValueError(f"未知锚点：{锚}")
    解析 = _解析尺寸(尺寸)
    x0, y0 = float(x), float(y)
    if 坐标恒等(解析):
        return int(round(x0)), int(round(y0))
    宽, 高, 校准宽, _ = _设备与逻辑比例(解析)
    # 逻辑 x → 校准设备像素。
    校准x = x0 * 校准宽 / 参考宽度
    if 锚.startswith("左"):
        设备x = 校准x
    elif 锚.startswith("右"):
        设备x = 宽 - (校准宽 - 校准x)
    else:
        设备x = 宽 / 2 + (校准x - 校准宽 / 2)
    逻辑x = 设备x * 参考宽度 / 宽
    逻辑x = max(0.0, min(参考宽度 - 1.0, 逻辑x))
    return int(round(逻辑x)), int(round(y0))


def 锚点区域(区域: Iterable, 锚: str = "中", 尺寸=None) -> tuple[int, int, int, int]:
    """按同一锚点换算矩形区域 (左, 上, 右, 下)，并保持非空。"""
    左, 上, 右, 下 = [int(v) for v in 区域]
    新左, 新上 = 锚点坐标(左, 上, 锚, 尺寸)
    新右, 新下 = 锚点坐标(右, 下, 锚, 尺寸)
    if 右 >= 参考宽度:
        新右 = 参考宽度
    新右 = max(新左 + 1, min(参考宽度, 新右))
    新下 = max(新上 + 1, min(参考高度, 新下))
    return 新左, 新上, 新右, 新下


def 点在区域内(x, y, 区域, 边距: int = 0) -> bool:
    左, 上, 右, 下 = 区域
    return (左 - 边距) <= x <= (右 + 边距) and (上 - 边距) <= y <= (下 + 边距)


# 夜世界/主世界主页的固定 HUD（16:9 校准逻辑坐标，带锚点）。地图物体
# 识别（飞艇、圣水车）命中这些区域时一律拒绝点击。
主页HUD区域 = (
    ((0, 0, 140, 118), "左上"),      # 等级徽章/头像/名称（实拍名称止于 x≈136）
    ((0, 118, 135, 200), "左"),      # 联赛徽章+奖杯数
    ((0, 200, 100, 345), "左"),      # 部落聊天
    ((0, 348, 78, 432), "左"),       # 部落战/CWL 入口按钮（S01 实测 x12..75, y355..425，避开左岸船 (87, 394)）
    ((0, 435, 100, 600), "左下"),    # 战斗入口/星星
    ((100, 515, 332, 600), "左下"),  # Gold Pass、可折叠活动托盘（S02/S03 展开至 x≈328）
    # 资源栏从 y≈17 开始；y<14 的顶边条带是实机确认可点击的飞艇帆边缘。
    # 拆分为两段紧贴矩形：上方覆盖三行资源栏，下方覆盖宝石行(y138..174)与新护盾/守卫条(y178..214)，
    # 避免侵入夜世界圣水车搜索拖动起点 (670, 150)。
    ((615, 14, 800, 134), "右上"),   # 资源栏（金/水/黑油）
    ((675, 134, 800, 218), "右上"),  # 宝石行与新护盾/守卫条
    ((720, 250, 800, 355), "右"),    # 商店与 FREE 红点
    ((570, 515, 800, 600), "右下"),  # 临时仓库、魔法物品背包、建造按钮
    ((690, 415, 800, 515), "右下"),  # 工人/学徒计数
)


def 主页HUD矩形(尺寸=None) -> list[tuple[int, int, int, int]]:
    return [锚点区域(区域, 锚, 尺寸) for 区域, 锚 in 主页HUD区域]


def 区域与主页HUD重叠(区域, 边距: int = 0, 尺寸=None) -> bool:
    """命中框 (左, 上, 右, 下) 与任一主页 HUD 排除区有重叠即返回 True。"""
    try:
        左, 上, 右, 下 = [int(v) for v in 区域]
    except (TypeError, ValueError):
        return True
    for 区左, 区上, 区右, 区下 in 主页HUD矩形(尺寸):
        if 左 <= 区右 + 边距 and 右 >= 区左 - 边距 and 上 <= 区下 + 边距 and 下 >= 区上 - 边距:
            return True
    return False


def 点在主页HUD内(x, y, 边距: int = 6, 尺寸=None) -> bool:
    return any(点在区域内(x, y, 区域, 边距) for 区域 in 主页HUD矩形(尺寸))


# ---------------------------------------------------------------- 实体手机原生长宽比
#
# 实体手机/平板绝不修改分辨率：按原生截图工作，把原生画面换算成一张与
# 16:9 校准画面等价的“虚拟 16:9 画面”，下游 800×600 管线、模板和 HUD 坐标
# 全部沿用 16:9 校准值；点击时再把虚拟坐标按同一函数换算回原生坐标。
#
# 模型：CoC 的 UI 以缩放倍率 s 渲染一块 16:9 设计区（宽 16s、高 9s），多出的
# 屏幕（平板多出高度或宽度、长手机多出宽度）由 HUD 贴边吸收。设计区沿
# “多出的那条轴”分三段：靠前一段贴前边缘、中段居中、靠后一段贴后边缘。
# 合成虚拟画面时每段从原生画面对应位置整块拷贝（不缩放），因此任意虚拟
# 像素看到的内容恰好位于 ``虚拟到原生`` 给出的原生坐标——识别与点击自洽；
# 贴边与居中的 HUD 都落在 16:9 校准位置。多出部分为正时裁掉两条接缝，
# 为负（原生比设计区短）时接缝处少量画面重复。

缩放基准选项 = ("高度", "宽度", "最小边")
# 默认“最小边”：比 16:9 宽（长屏手机）按高度，比 16:9 窄（平板）按宽度。
# HONOR HEY-W09（2000×1200）复测：按高度时原生比虚拟窄 133px，居中段在
# 接缝处重复拷贝，居中弹窗（“还在吗？/重新载入游戏”断线框）被拼出残影而
# 漏检，登录 200 秒超时；按宽度只在上下接缝各裁一条，断线框与夜世界主页
# 均正常识别。
默认缩放基准 = "最小边"
默认分界比例 = (0.25, 0.75)


def _轴分段(设计长: int, 原生长: int, 分界: tuple[float, float]) -> tuple[tuple[int, int, int], ...]:
    """返回 ((虚拟起, 虚拟止, 原生偏移), ...)；无多余长度时只有一段。"""
    多出 = int(原生长) - int(设计长)
    if 多出 == 0:
        return ((0, int(设计长), 0),)
    前, 后 = float(分界[0]), float(分界[1])
    if not 0.0 < 前 < 后 < 1.0:
        raise ValueError(f"分界比例非法：{分界}")
    a = int(round(设计长 * 前))
    b = int(round(设计长 * 后))
    return ((0, a, 0), (a, b, int(round(多出 / 2.0))), (b, int(设计长), 多出))


class 原生画面映射:
    """原生截图 ↔ 虚拟 16:9 画面的分段平移映射（纯计算，不发送输入）。"""

    def __init__(
        self,
        原生宽: int,
        原生高: int,
        *,
        缩放基准: str = 默认缩放基准,
        分界比例: tuple[float, float] = 默认分界比例,
    ):
        尺寸 = _规范尺寸(原生宽, 原生高)
        if 尺寸 is None:
            raise ValueError(f"原生尺寸非法：{原生宽}×{原生高}")
        if 缩放基准 not in 缩放基准选项:
            raise ValueError(f"未知缩放基准：{缩放基准}")
        宽, 高 = 尺寸
        self.原生宽, self.原生高 = 宽, 高
        self.缩放基准 = 缩放基准
        按高 = 缩放基准 == "高度" or (缩放基准 == "最小边" and 宽 / 高 >= 校准长宽比)
        if 按高:
            self.虚拟高 = 高
            self.虚拟宽 = int(round(高 * 校准长宽比))
        else:
            self.虚拟宽 = 宽
            self.虚拟高 = int(round(宽 / 校准长宽比))
        self.x分段 = _轴分段(self.虚拟宽, 宽, 分界比例)
        self.y分段 = _轴分段(self.虚拟高, 高, 分界比例)

    @property
    def 原生尺寸(self) -> tuple[int, int]:
        return self.原生宽, self.原生高

    @property
    def 虚拟尺寸(self) -> tuple[int, int]:
        return self.虚拟宽, self.虚拟高

    @staticmethod
    def _段偏移(分段, 值: float) -> int:
        for 起, 止, 偏移 in 分段:
            if 值 < 止:
                return 偏移
        return 分段[-1][2]

    def 虚拟到原生(self, x, y) -> tuple[int, int]:
        """虚拟 16:9 像素坐标 → 原生像素坐标（夹紧在屏幕内）。"""
        # 先取整到虚拟像素再查段：与合成画面逐像素拷贝的取样完全一致。
        x0, y0 = int(round(float(x))), int(round(float(y)))
        原x = x0 + self._段偏移(self.x分段, x0)
        原y = y0 + self._段偏移(self.y分段, y0)
        return (
            max(0, min(self.原生宽 - 1, 原x)),
            max(0, min(self.原生高 - 1, 原y)),
        )

    @staticmethod
    def _轴反算(分段, 原值: float, 原生长: int, 设计长: int) -> float:
        候选 = [原值 - 偏移 for 起, 止, 偏移 in 分段 if 起 <= 原值 - 偏移 < 止]
        if not 候选:
            # 原生多出部分被裁掉的接缝：取最近的段边界。
            候选 = [min(max(原值 - 偏移, 起), 止 - 1) for 起, 止, 偏移 in 分段]
        比例位置 = 原值 * 设计长 / float(max(1, 原生长))
        return min(候选, key=lambda 值: abs(值 - 比例位置))

    def 原生到虚拟(self, x, y) -> tuple[int, int]:
        """原生像素坐标 → 虚拟坐标；接缝重复区取与比例位置最近的一段。"""
        虚x = self._轴反算(self.x分段, float(x), self.原生宽, self.虚拟宽)
        虚y = self._轴反算(self.y分段, float(y), self.原生高, self.虚拟高)
        return (
            max(0, min(self.虚拟宽 - 1, int(round(虚x)))),
            max(0, min(self.虚拟高 - 1, int(round(虚y)))),
        )

    def 合成虚拟画面(self, 图像):
        """把原生截图按分段整块拷贝成虚拟 16:9 画面（越界部分填黑）。"""
        import numpy as np

        高, 宽 = 图像.shape[:2]
        if (宽, 高) != (self.原生宽, self.原生高):
            raise ValueError(f"截图尺寸 {宽}×{高} 与映射原生尺寸 {self.原生宽}×{self.原生高} 不一致")
        if self.x分段 == ((0, 宽, 0),) and self.y分段 == ((0, 高, 0),):
            return 图像
        输出 = np.zeros((self.虚拟高, self.虚拟宽) + 图像.shape[2:], dtype=图像.dtype)
        for y起, y止, y偏移 in self.y分段:
            for x起, x止, x偏移 in self.x分段:
                源y起, 源y止 = max(0, y起 + y偏移), min(高, y止 + y偏移)
                源x起, 源x止 = max(0, x起 + x偏移), min(宽, x止 + x偏移)
                if 源y止 <= 源y起 or 源x止 <= 源x起:
                    continue
                目y起 = 源y起 - y偏移
                目x起 = 源x起 - x偏移
                输出[目y起:目y起 + (源y止 - 源y起), 目x起:目x起 + (源x止 - 源x起)] = (
                    图像[源y起:源y止, 源x起:源x止]
                )
        return 输出


# ---------------------------------------------------------------- 长屏手机（20:9 等）
#
# 长屏横向多出时，固定的竖直接缝会把地图、敌方村庄和居中的兵栏切掉一条
# （ELP-NX9 2700×1224 上接缝处丢 157px，实测兵栏整张卡牌消失、下兵点被拒）。
# 实机观察（HONOR ELP-NX9，Android 17，2700×1224）：
#   * UI（HUD、兵栏、弹窗、结算页）按高度缩放，与同高 16:9 设备同尺寸；
#     贴左/贴右 HUD 两侧各内缩一段（实测 105px，≈ HUD 区最大长宽比
#     2490/1224），居中 UI 以屏幕中线居中；
#   * 地图（主页与战斗）以屏幕中心为基准放大，整幅屏宽看到的地图宽度与
#     16:9 相同：最远视距下与 rc179 的 16:9 校准帧（phase7/deselected）比对，
#     按 k = 原生宽 / 虚拟宽 = 2700/2176 = 1.241 缩小后 ORB 尺度 0.98~0.99；
#     上下各少看到一条（虚拟画面上下约 119px 填黑）；
#   * 截图是 Display P3 色域（raw 头 dataspace=2），颜色阈值按 sRGB 校准，
#     由 ADB 层用 ``显示P3转sRGB`` 转换（地图/布局判别前后各自一致）；
#   * 主页的“进攻”左侧面板整块贴左。
# 因此虚拟 16:9 画面分两层：
#   * 地图层：原生画面按 1/k 缩小后以中心对齐（上下超出原生的行填黑），
#     地图尺寸与 16:9 校准画面一致（最远视距外围地形、建筑大小、下兵带宽）；
#   * UI 层：当前布局的 UI 矩形不缩放，从左/中/右偏移处整块贴回。
# 布局由原生画面的少量像素统计逐帧判断（主页 / 左侧面板 / 战斗 / 通用），
# 点击按同一布局反算——每个虚拟像素看到的内容都在 ``虚拟到原生`` 给出的
# 原生坐标上（地图层为缩放采样中心），识别与点击自洽。

# HONOR ELP-NX9（2700×1224，20:9）实测：HUD 区宽 2490 = 2700 − 2×105。
HUD最大长宽比 = 2490.0 / 1224.0


def _sRGB查找表():
    import numpy as np

    x = np.arange(256, dtype=np.float64) / 255.0
    解码 = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)
    线性 = np.arange(4096, dtype=np.float64) / 4095.0
    编码 = np.where(线性 <= 0.0031308, 线性 * 12.92, 1.055 * 线性 ** (1 / 2.4) - 0.055)
    编码 = np.clip(np.round(编码 * 255.0), 0, 255).astype(np.uint8)
    # Display P3 → sRGB（D65，线性 RGB），换成 OpenCV 的 BGR 通道顺序。
    矩阵RGB = np.array(
        [[1.2249, -0.2247, 0.0], [-0.0420, 1.0419, 0.0], [-0.0197, -0.0786, 1.0979]], dtype=np.float32
    )
    次序 = [2, 1, 0]
    return 解码, 编码, 矩阵RGB[np.ix_(次序, 次序)]


_P3查找表 = None


def 显示P3转sRGB(图像):
    """把 Display P3 色域的 BGR 截图转换为 sRGB（同尺寸 uint8）。

    Android 宽色域手机的 screencap 按 Display P3 输出，同一颜色的数值饱和度
    比 sRGB 低（实测草地 S 138 vs 模拟器 164），按 sRGB 校准的 HSV 阈值
    （外围地形、按钮颜色等）会系统性失效。
    """
    import cv2
    import numpy as np

    global _P3查找表
    if _P3查找表 is None:
        _P3查找表 = _sRGB查找表()
    解码, 编码, 矩阵 = _P3查找表
    if 图像 is None or getattr(图像, "ndim", 0) != 3 or 图像.shape[2] != 3 or 图像.dtype != np.uint8:
        return 图像
    线性 = cv2.transform(解码[图像], 矩阵)
    np.clip(线性, 0.0, 1.0, out=线性)
    return 编码[(线性 * 4095.0 + 0.5).astype(np.uint16)]


def 估算边缘内缩(原生宽, 原生高) -> int:
    """长屏横向多出时，CoC HUD 两侧对称内缩的原生像素数（其它情况为 0）。"""
    尺寸 = _规范尺寸(原生宽, 原生高)
    if 尺寸 is None:
        return 0
    宽, 高 = 尺寸
    HUD宽 = int(round(高 * HUD最大长宽比))
    return max(0, (宽 - HUD宽) // 2)


_左, _中, _右 = "左", "中", "右"
_主页左HUD = ((0, 0, 155, 455, _左), (0, 455, 340, 600, _左))
_主页右HUD = ((610, 0, 800, 220, _右), (690, 220, 800, 455, _右), (565, 455, 800, 600, _右))
# 各布局：(默认来源, UI 矩形)。默认来源“地图”=缩放地图层，“居中”=不缩放居中裁剪。
# UI 矩形为 16:9 校准 800×600 逻辑坐标 (左, 上, 右, 下, 锚)，靠前的优先。
长屏布局 = {
    # 主世界/夜世界主页：地图缩放；贴边 HUD 与 主页HUD区域 一致（含可折叠活动托盘），
    # 底部中间（选中建筑后的按钮行与名称）按居中 UI 处理。
    "主页": ("地图", _主页左HUD + _主页右HUD + ((340, 455, 565, 600, _中),)),
    # 主世界点“进攻”后的左侧选择面板（整块贴左，右侧主页 HUD 不变，其余压暗）。
    "左侧面板": ("居中", ((0, 0, 480, 600, _左),) + _主页右HUD),
    # 战斗/搜索对手：地图缩放；战利品、放弃/结束按钮、摧毁率/下一个贴边，
    # 顶部倒计时与底部兵栏居中不缩放。
    "战斗": ("地图", (
        (0, 0, 135, 200, _左), (0, 380, 105, 490, _左), (660, 380, 800, 490, _右),
        (250, 0, 550, 125, _中), (0, 450, 800, 600, _中),
    )),
    # 弹窗/结算/未知：整幅居中不缩放，只贴回角落 HUD；居中弹窗（含右上关闭按钮）完整。
    "通用": ("居中", ((0, 0, 135, 175, _左), (0, 400, 105, 490, _左), (665, 400, 800, 490, _右))),
}
长屏布局名称 = tuple(长屏布局)

# 布局判别（逻辑坐标）：主页左下“进攻”与右下“建造”黄色按钮；战斗左下红色放弃/结束按钮。
_主页进攻按钮 = (18, 480, 88, 580)
_主页建造按钮 = (712, 480, 782, 580)
_黄色按钮最低占比 = 0.30
_战斗放弃按钮 = (15, 430, 95, 468)
_红色按钮最低占比 = 0.30
# 左侧面板判别：面板内容区未压暗时 75 分位明度实测 ≥213，压暗的主页/弹窗约 100。
_面板亮度区逻辑 = (20, 100, 300, 400)
_面板最低明度 = 170


class 长屏画面映射:
    """长屏原生截图 ↔ 虚拟 16:9：缩放地图层 + 按布局贴回的不缩放 UI 层（纯计算）。"""

    def __init__(
        self,
        原生宽: int,
        原生高: int,
        *,
        边缘内缩: int | None = None,
        地图缩放: float | None = None,
        布局: str = "通用",
    ):
        尺寸 = _规范尺寸(原生宽, 原生高)
        if 尺寸 is None:
            raise ValueError(f"原生尺寸非法：{原生宽}×{原生高}")
        宽, 高 = 尺寸
        self.原生宽, self.原生高 = 宽, 高
        self.缩放基准 = "高度"
        self.虚拟高 = 高
        self.虚拟宽 = int(round(高 * 校准长宽比))
        多出 = 宽 - self.虚拟宽
        if 多出 <= 0:
            raise ValueError(f"{宽}×{高} 不比 16:9 宽，不适用长屏映射")
        if 边缘内缩 is None:
            边缘内缩 = 估算边缘内缩(宽, 高)
        self.边缘内缩 = max(0, min(int(边缘内缩), 多出 // 2))
        self.左偏移 = self.边缘内缩
        self.中偏移 = int(round(多出 / 2.0))
        self.右偏移 = 多出 - self.边缘内缩
        # 地图层：原生整幅按 1/k 缩小到 (缩宽, 缩高)，再以中心对齐放进虚拟画面。
        if 地图缩放 is None:
            地图缩放 = 宽 / float(self.虚拟宽)
        # 地图层不能比原生画面宽（≥1），也不超过整幅原生宽 / 虚拟宽。
        self.地图缩放 = max(1.0, min(float(地图缩放), 宽 / float(self.虚拟宽)))
        self.缩宽 = max(1, int(round(宽 / self.地图缩放)))
        self.缩高 = max(1, int(round(高 / self.地图缩放)))
        self._缩比x = 宽 / float(self.缩宽)
        self._缩比y = 高 / float(self.缩高)
        self._地图dx = (self.缩宽 - self.虚拟宽) // 2      # 缩小图中裁剪起点
        self._地图dy = (self.虚拟高 - self.缩高) // 2      # 虚拟画面中贴入起点
        # 兼容旧接口（平板分段模型的属性）：名义上整幅居中。
        self.x分段 = ((0, self.虚拟宽, self.中偏移),)
        self.y分段 = ((0, self.虚拟高, 0),)
        sx, sy = self.虚拟宽 / float(参考宽度), self.虚拟高 / float(参考高度)
        偏移表 = {_左: self.左偏移, _中: self.中偏移, _右: self.右偏移}

        def _像素(区):
            x1, y1, x2, y2 = 区[:4]
            return (int(round(x1 * sx)), int(round(y1 * sy)), int(round(x2 * sx)), int(round(y2 * sy)))

        self._布局表 = {
            名: (默认, tuple(_像素(r) + (偏移表[r[4]],) for r in 矩形组))
            for 名, (默认, 矩形组) in 长屏布局.items()
        }
        self._按钮像素 = (_像素(_主页进攻按钮), _像素(_主页建造按钮))
        self._放弃按钮像素 = _像素(_战斗放弃按钮)
        self._面板亮度区 = _像素(_面板亮度区逻辑)
        self.布局 = "通用"
        self.设置布局(布局)

    @property
    def 原生尺寸(self) -> tuple[int, int]:
        return self.原生宽, self.原生高

    @property
    def 虚拟尺寸(self) -> tuple[int, int]:
        return self.虚拟宽, self.虚拟高

    def 设置布局(self, 布局: str) -> None:
        if 布局 not in self._布局表:
            raise ValueError(f"未知长屏布局：{布局}")
        self.布局 = 布局

    def _来源(self, x: int, y: int, 布局: str | None = None):
        """返回该虚拟像素的来源：整数偏移（不缩放 UI/居中）或 None（地图层）。"""
        默认, 矩形组 = self._布局表[布局 or self.布局]
        for x1, y1, x2, y2, 偏移 in 矩形组:
            if x1 <= x < x2 and y1 <= y < y2:
                return 偏移
        return None if 默认 == "地图" else self.中偏移

    def _地图到原生(self, x: int, y: int) -> tuple[int, int]:
        # 与 cv2.resize 的采样中心一致：dst i ↔ src (i + 0.5)·比例 − 0.5
        缩x = x + self._地图dx
        缩y = y - self._地图dy
        return (
            int(round((缩x + 0.5) * self._缩比x - 0.5)),
            int(round((缩y + 0.5) * self._缩比y - 0.5)),
        )

    def 虚拟到原生(self, x, y) -> tuple[int, int]:
        """虚拟 16:9 像素坐标 → 原生像素坐标（按当前布局，夹紧在屏幕内）。"""
        x0, y0 = int(round(float(x))), int(round(float(y)))
        x0 = max(0, min(self.虚拟宽 - 1, x0))
        y0 = max(0, min(self.虚拟高 - 1, y0))
        偏移 = self._来源(x0, y0)
        if 偏移 is None:
            原x, 原y = self._地图到原生(x0, y0)
        else:
            原x, 原y = x0 + 偏移, y0
        return max(0, min(self.原生宽 - 1, 原x)), max(0, min(self.原生高 - 1, 原y))

    def 原生到虚拟(self, x, y) -> tuple[int, int]:
        """原生像素坐标 → 虚拟坐标；同一原生像素出现多次时取离居中位置最近者。"""
        原x, 原y = int(round(float(x))), int(round(float(y)))
        y0 = max(0, min(self.虚拟高 - 1, 原y))
        候选 = [
            (原x - 偏移, y0)
            for 偏移 in {self.左偏移, self.中偏移, self.右偏移}
            if 0 <= 原x - 偏移 < self.虚拟宽 and self._来源(原x - 偏移, y0) == 偏移
        ]
        居中 = (原x - self.中偏移, y0)
        if 候选:
            # 不缩放出现的位置可精确往返，优先于地图层的缩放采样位置。
            return min(候选, key=lambda 点: abs(点[0] - 居中[0]))
        地x = int(round((原x + 0.5) / self._缩比x - 0.5)) - self._地图dx
        地y = int(round((原y + 0.5) / self._缩比y - 0.5)) + self._地图dy
        if 0 <= 地x < self.虚拟宽 and 0 <= 地y < self.虚拟高 and self._来源(地x, 地y) is None:
            return 地x, 地y
        return max(0, min(self.虚拟宽 - 1, 居中[0])), 居中[1]

    def 地图层参考纵向范围(self, 参考高: int = 600) -> tuple[int, int]:
        """地图层在参考画布（默认 800×600 的高）中的纵向范围；上下是无地图的黑带。

        ELP-NX9 2700×1224：地图层占虚拟高 118..1105 → 参考 y≈58..542。范围外
        点击会落在原生屏幕顶/底边之外（被夹到边缘），游戏拒绝下兵。
        """
        上 = max(0, self._地图dy)
        下 = min(self.虚拟高, self._地图dy + self.缩高)
        return (
            int(round(上 * 参考高 / float(self.虚拟高))),
            int(round(下 * 参考高 / float(self.虚拟高))),
        )

    @staticmethod
    def _hsv块(图像, 区, 偏移: int):
        import cv2
        import numpy as np

        x1, y1, x2, y2 = 区
        块 = 图像[y1:y2, x1 + 偏移:x2 + 偏移]
        if 块.size == 0 or 块.ndim != 3 or 块.shape[2] < 3:
            return None
        return cv2.cvtColor(np.ascontiguousarray(块[..., :3]), cv2.COLOR_BGR2HSV)

    def _黄色占比(self, 图像, 区, 偏移: int, 明度: tuple[int, int] = (170, 256)) -> float:
        hsv = self._hsv块(图像, 区, 偏移)
        if hsv is None:
            return 0.0
        黄 = (
            (hsv[..., 0] >= 15) & (hsv[..., 0] <= 35) & (hsv[..., 1] >= 120)
            & (hsv[..., 2] >= 明度[0]) & (hsv[..., 2] < 明度[1])
        )
        return float(黄.mean())

    def _红色占比(self, 图像, 区, 偏移: int) -> float:
        hsv = self._hsv块(图像, 区, 偏移)
        if hsv is None:
            return 0.0
        红 = ((hsv[..., 0] <= 8) | (hsv[..., 0] >= 170)) & (hsv[..., 1] >= 150) & (hsv[..., 2] >= 150)
        return float(红.mean())

    def 识别布局(self, 图像) -> str:
        """按原生画面判断布局：主页 / 左侧面板 / 战斗 / 通用。

        * 主页：两侧下角各有一块高亮黄色按钮（左下进攻、右下建造）；
        * 左侧面板：主世界“进攻”选择面板贴左且不压暗，右侧主页 HUD 被压暗
          （建造按钮成暗黄色），左侧面板区域仍然明亮；
        * 战斗：左下贴边的红色放弃/结束战斗按钮（未压暗）；
        * 其它（居中弹窗把两侧一起压暗、结算页等）一律“通用”。
        """
        import numpy as np

        进攻区, 建造区 = self._按钮像素
        try:
            if self._黄色占比(图像, 建造区, self.右偏移) >= _黄色按钮最低占比:
                if self._黄色占比(图像, 进攻区, self.左偏移) >= _黄色按钮最低占比:
                    return "主页"
                return "通用"
            if self._红色占比(图像, self._放弃按钮像素, self.左偏移) >= _红色按钮最低占比:
                return "战斗"
            if self._黄色占比(图像, 建造区, self.右偏移, 明度=(70, 170)) >= _黄色按钮最低占比:
                面板 = self._hsv块(图像, self._面板亮度区, self.左偏移)
                if 面板 is not None and float(np.percentile(面板[..., 2], 75)) >= _面板最低明度:
                    return "左侧面板"
        except Exception:
            记录当前异常()
            return "通用"
        return "通用"

    def 合成虚拟画面(self, 图像, 布局: str | None = None):
        """按布局合成虚拟 16:9：默认层（缩放地图或居中裁剪）+ 不缩放 UI 矩形。"""
        import cv2
        import numpy as np

        高, 宽 = 图像.shape[:2]
        if (宽, 高) != (self.原生宽, self.原生高):
            raise ValueError(f"截图尺寸 {宽}×{高} 与映射原生尺寸 {self.原生宽}×{self.原生高} 不一致")
        self.设置布局(布局 or self.识别布局(图像))
        默认, 矩形组 = self._布局表[self.布局]
        if 默认 == "地图":
            缩图 = cv2.resize(图像, (self.缩宽, self.缩高), interpolation=cv2.INTER_AREA)
            输出 = np.zeros((self.虚拟高, self.虚拟宽) + 图像.shape[2:], dtype=图像.dtype)
            y起 = max(0, self._地图dy)
            y止 = min(self.虚拟高, self._地图dy + self.缩高)
            输出[y起:y止] = 缩图[y起 - self._地图dy:y止 - self._地图dy, self._地图dx:self._地图dx + self.虚拟宽]
        else:
            输出 = np.array(图像[:, self.中偏移:self.中偏移 + self.虚拟宽], copy=True, order="C")
        # 靠前的矩形优先：倒序贴，前面的覆盖后面的。
        for x1, y1, x2, y2, 偏移 in reversed(矩形组):
            输出[y1:y2, x1:x2] = 图像[y1:y2, x1 + 偏移:x2 + 偏移]
        return 输出


def 计算原生画面映射(
    原生宽,
    原生高,
    *,
    缩放基准: str = 默认缩放基准,
    分界比例: tuple[float, float] = 默认分界比例,
    边缘内缩: int | None = None,
):
    """非 16:9 的原生画面返回映射；16:9（含容差）或非法尺寸返回 None（保持原线性映射）。

    比 16:9 更宽的长屏手机按高度基准使用 ``长屏画面映射``（居中 + 贴边 HUD），
    其它（平板多出高度、或显式按宽度基准）沿用三段分段模型。
    """
    尺寸 = _规范尺寸(原生宽, 原生高)
    if 尺寸 is None or 是16比9(*尺寸):
        return None
    宽, 高 = 尺寸
    按高 = 缩放基准 == "高度" or (缩放基准 == "最小边" and 宽 / 高 >= 校准长宽比)
    if 按高 and 宽 > int(round(高 * 校准长宽比)):
        return 长屏画面映射(宽, 高, 边缘内缩=边缘内缩)
    return 原生画面映射(尺寸[0], 尺寸[1], 缩放基准=缩放基准, 分界比例=分界比例)

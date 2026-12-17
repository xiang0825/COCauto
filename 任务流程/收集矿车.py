"""主世界资源车（Loot Cart，游戏内叫“资源车”）收取。

被打后主页地图边缘会出现资源车，头顶有“收集”标签。流程：
1. 新帧原图上模板匹配“收集”标签白字（OCR 读地图小标签不稳定）；
2. 点标签下方的车体；
3. 新帧 OCR 底部操作栏，必须读到标题“资源车”和按钮“收集”才点按钮
   （按钮走已确认安全按钮通道，资源车收集不花宝石）；
4. 再取新帧复核“资源车”标题消失；没消失（多半仓库满）就取消选中，
   本会话冷却一段时间不再反复点。

任何一步没确认都不继续点；选中了别的建筑就点外围地形取消选中后结束。
2026-12-11 实机样本：tests/回放样本/16比9/loot_cart_home_20261211.jpg、
loot_cart_selected_20261211.jpg。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import time

import numpy as np

from 任务流程.基础任务框架 import 基础任务

标题文本 = ("资源车", "資源車")
按钮文本 = ("收集",)


def _框中心(框) -> tuple[float, float]:
    xs = [float(点[0]) for 点 in 框]
    ys = [float(点[1]) for 点 in 框]
    return (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0


def _规范(文本) -> str:
    return str(文本 or "").replace(" ", "").strip()


class 收集矿车任务(基础任务):
    标签模板文件 = "资源车_收集标签.bmp"
    最低标签分数 = 0.70
    # 车体在“收集”标签正下方（实测 1280×720：标签 y=212，车体 y≈225–258，
    # 即逻辑偏移约 +11..+35）。按顺序取第一个不在 HUD 内的点。
    车体相对标签偏移候选 = ((0, 23), (0, 28), (6, 26), (-6, 26))
    HUD边距 = 2
    # 选中资源车后底部操作栏：标题“资源车”约 (400,402)，按钮“收集”约 (400,498)。
    操作栏区域 = (250, 360, 550, 545)
    最低标题置信度 = 0.80
    失败冷却秒 = 1800.0

    def __init__(self, 上下文):
        super().__init__(上下文)
        self.结果 = ""

    # ------------------------------------------------------------ 画面
    def _新帧原图(self):
        op = getattr(self.上下文, "op", None)
        获取 = getattr(op, "获取屏幕图像cv", None)
        if not callable(获取):
            return None
        try:
            try:
                获取(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                获取(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            return None
        原图 = getattr(op, "_原始截图缓存", None)
        if isinstance(原图, np.ndarray) and 原图.ndim == 3 and 原图.size:
            return 原图
        try:
            return 获取(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            return None

    def _OCR区域(self, 原图, 区域) -> list[tuple[str, float, float, float]]:
        """在原图上裁出逻辑区域做 OCR，返回 (文本, 逻辑x, 逻辑y, 置信度)。"""
        高, 宽 = 原图.shape[:2]
        sx, sy = 宽 / 800.0, 高 / 600.0
        左, 上, 右, 下 = 区域
        x1, y1 = max(0, round(左 * sx)), max(0, round(上 * sy))
        x2, y2 = min(宽, round(右 * sx)), min(高, round(下 * sy))
        if x2 - x1 < 8 or y2 - y1 < 8:
            return []
        try:
            结果 = self.ocr引擎(np.ascontiguousarray(原图[y1:y2, x1:x2]))
        except Exception as 异常:
            self.上下文.置脚本状态(f"资源车：OCR 失败（{异常}）")
            return []
        结果 = 结果[0] if isinstance(结果, tuple) else 结果
        输出 = []
        for 项 in 结果 or []:
            try:
                cx, cy = _框中心(项[0])
                输出.append((
                    _规范(项[1]),
                    (cx + x1) / sx,
                    (cy + y1) / sy,
                    float(项[2]),
                ))
            except (TypeError, ValueError, IndexError):
                continue
        return 输出

    @classmethod
    def _白字掩码(cls, 图像) -> np.ndarray:
        import cv2

        hsv = cv2.cvtColor(图像, cv2.COLOR_BGR2HSV)
        return ((hsv[..., 2] > 190) & (hsv[..., 1] < 60)).astype(np.float32)

    @classmethod
    def _标签模板(cls):
        缓存 = getattr(cls, "_标签模板缓存", None)
        if 缓存 is None:
            import cv2
            from pathlib import Path

            路径 = Path(__file__).resolve().parents[1] / "img" / cls.标签模板文件
            图 = cv2.imdecode(np.fromfile(str(路径), dtype=np.uint8), cv2.IMREAD_COLOR)
            if 图 is None:
                raise FileNotFoundError(str(路径))
            缓存 = cls._白字掩码(图)
            cls._标签模板缓存 = 缓存
        return 缓存

    def 车体点击点(self, 标签x: int, 标签y: int) -> tuple[int, int] | None:
        from 模块.画面几何 import 点在主页HUD内

        for dx, dy in self.车体相对标签偏移候选:
            点 = (标签x + dx, 标签y + dy)
            if not 点在主页HUD内(点[0], 点[1], 边距=self.HUD边距):
                return 点
        return None

    def 查找收集标签(self, 原图) -> list[tuple[int, int]]:
        """模板匹配“收集”标签的白字，返回标签中心逻辑坐标。

        标签是屏幕层 UI，不随地图缩放；按截图高度相对 720 缩放模板。
        2026-12-11 样本：有资源车 0.85–1.00，其它主页/菜单/军队页 ≤0.43。
        只保留车体点击点不在 HUD、标签不在底部操作栏区域的候选。
        """
        import cv2

        from 模块.画面几何 import 点在区域内, 锚点区域

        try:
            模板 = self._标签模板()
        except Exception as 异常:
            self.上下文.置脚本状态(f"资源车：标签模板加载失败（{异常}）")
            return []
        高, 宽 = 原图.shape[:2]
        比例 = 高 / 720.0
        if abs(比例 - 1.0) > 0.03:
            模板 = cv2.resize(
                模板, (max(4, round(模板.shape[1] * 比例)), max(4, round(模板.shape[0] * 比例))),
                interpolation=cv2.INTER_NEAREST,
            )
        掩码 = self._白字掩码(原图)
        if 掩码.shape[0] < 模板.shape[0] or 掩码.shape[1] < 模板.shape[1]:
            return []
        分数图 = cv2.matchTemplate(掩码, 模板, cv2.TM_CCOEFF_NORMED)
        分数图 = np.nan_to_num(分数图, nan=0.0)
        操作栏 = 锚点区域(self.操作栏区域, "下")
        th, tw = 模板.shape[:2]
        候选: list[tuple[int, int]] = []
        for _ in range(4):
            _最小, 最大, _最小位置, 位置 = cv2.minMaxLoc(分数图)
            if 最大 < self.最低标签分数:
                break
            px, py = 位置
            分数图[max(0, py - th):py + th, max(0, px - tw):px + tw] = 0.0
            x = (px + tw / 2.0) * 800.0 / 宽
            y = (py + th / 2.0) * 600.0 / 高
            if 点在区域内(x, y, 操作栏):
                # 资源车已被选中时底部按钮也叫“收集”，不能当地图标签。
                continue
            # 标签可以压在左侧 HUD 带上（实测 x≈119），要点的是下方车体。
            if self.车体点击点(round(x), round(y)) is None:
                continue
            候选.append((round(x), round(y)))
        return 候选

    def 读取操作栏(self, 原图) -> tuple[bool, tuple[int, int] | None]:
        """返回 (是否资源车标题, 收集按钮逻辑坐标)。"""
        from 模块.画面几何 import 锚点区域

        区域 = 锚点区域(self.操作栏区域, "下")
        结果 = self._OCR区域(原图, 区域)
        是资源车 = any(
            any(词 in 文本 for 词 in 标题文本) and 置信度 >= self.最低标题置信度
            for 文本, _x, _y, 置信度 in 结果
        )
        按钮 = None
        for 文本, x, y, _置信度 in 结果:
            if 文本 in 按钮文本:
                按钮 = (round(x), round(y))
        if 按钮 is not None:
            # 按钮必须在标题下方，避免把地图上的“收集”标签当按钮。
            标题y = [y for 文本, _x, y, _c in 结果 if any(词 in 文本 for 词 in 标题文本)]
            if not 标题y or 按钮[1] <= min(标题y):
                按钮 = None
        return 是资源车, 按钮

    # ------------------------------------------------------------ 流程
    def _冷却中(self) -> bool:
        截止 = float(getattr(self.上下文, "_资源车冷却截止", 0.0) or 0.0)
        return time.monotonic() < 截止

    def _进入冷却(self, 原因: str) -> None:
        self.上下文._资源车冷却截止 = time.monotonic() + self.失败冷却秒
        self.上下文.置脚本状态(f"资源车：{原因}，{int(self.失败冷却秒 // 60)} 分钟内不再尝试")

    def _取消选中(self) -> bool:
        from 任务流程.建造菜单公共 import _点外围地形取消选中

        return bool(_点外围地形取消选中(self.上下文, "资源车", self.上下文.置脚本状态))

    def 执行(self) -> bool:
        """返回 False 仅表示页面状态不可信（调用方应停止后续点击）。"""
        if self._冷却中():
            self.结果 = "冷却中"
            return True
        原图 = self._新帧原图()
        if 原图 is None:
            self.结果 = "无画面"
            return True
        标签 = self.查找收集标签(原图)
        if not 标签:
            self.结果 = "无资源车"
            return True
        标签x, 标签y = 标签[0]
        车x, 车y = self.车体点击点(标签x, 标签y)
        self.上下文.置脚本状态(f"资源车：发现“收集”标签({标签x},{标签y})，点击车体({车x},{车y})")
        if self.上下文.点击(车x, 车y, 延时=700, 是否精确点击=True) is False:
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态("资源车：点击车体被安全层拒绝，停止")
            self.结果 = "点击被拒"
            return False

        原图 = self._新帧原图()
        是资源车, 按钮 = self.读取操作栏(原图) if 原图 is not None else (False, None)
        if not 是资源车 or 按钮 is None:
            self.上下文.置脚本状态("资源车：点击后未确认“资源车”操作栏，取消选中，不点任何按钮")
            self._取消选中()
            self._进入冷却("未确认资源车")
            self.结果 = "未确认"
            return True

        self.上下文.置脚本状态(f"资源车：已确认“资源车”操作栏，点击“收集”({按钮[0]},{按钮[1]})")
        if not self.上下文.点击已确认安全按钮(按钮[0], 按钮[1], 延时=900):
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态("资源车：“收集”按钮点击未执行，停止")
            self.结果 = "点击被拒"
            return False

        原图 = self._新帧原图()
        仍是资源车, _ = self.读取操作栏(原图) if 原图 is not None else (True, None)
        if 仍是资源车:
            self._取消选中()
            self._进入冷却("点了“收集”但资源车仍在（可能仓库已满）")
            self.结果 = "未收完"
            return True
        self.上下文.置脚本状态("资源车：已收取，操作栏已消失")
        self.结果 = "已收取"
        return True

"""进攻任务：敌方边界、可下兵区域、候选下兵点与下兵反馈。

第 15 项从 进攻.py 原样拆出，由 ``进攻任务`` 继承；调用方式不变。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 取目标点到可进攻边缘最小距离
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 取进攻方向
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 右顶点
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 左顶点
from 任务流程.基础任务框架 import 任务上下文
import cv2
import math
import numpy as np
import random


# 红线只有几个像素宽，实机 70 场最多占边界带的 11%；占到四成以上的是地板本身就是橙红色（圣诞、沙漠这类布景）
红色占几成就不是红线 = 0.40


class 下兵区域Mixin:
    @staticmethod
    def _提取红色边界掩码(屏幕图像: np.ndarray) -> np.ndarray:
        """提取选中兵种后游戏显示的红色禁下兵边界线。

        兼容两种场景：
        1. 常规绿地/暗色地形：高饱和深红/亮红（2x2 轻度开运算保留 1~2px 细红线）；
        2. 冬季飘雪/白地/高亮背景：半透明红边与白地混合后饱和度下降为淡粉红，
           通过窄红粉色相 + 明显 R 通道优势（R-G>=38 且 R-B>=35）精准提取，
           对绿草/白雪/棕木/橙屋顶保持零误报。
        """
        if 屏幕图像 is None or not isinstance(屏幕图像, np.ndarray) or 屏幕图像.size == 0:
            return np.zeros((1, 1), dtype=np.uint8)
        hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
        红色1 = cv2.inRange(hsv, (0, 70, 70), (14, 255, 255))
        红色2 = cv2.inRange(hsv, (165, 70, 70), (179, 255, 255))
        强红掩码 = cv2.bitwise_or(红色1, 红色2)
        强红掩码 = cv2.morphologyEx(
            强红掩码,
            cv2.MORPH_OPEN,
            np.ones((2, 2), dtype=np.uint8),
        )
        淡红1 = cv2.inRange(hsv, (0, 38, 95), (12, 255, 255))
        淡红2 = cv2.inRange(hsv, (166, 38, 95), (179, 255, 255))
        淡红HSV = cv2.bitwise_or(淡红1, 淡红2)
        蓝, 绿, 红 = cv2.split(屏幕图像)
        红16 = 红.astype(np.int16)
        红优势 = (
            ((红16 - 绿.astype(np.int16)) >= 38)
            & ((红16 - 蓝.astype(np.int16)) >= 35)
        ).astype(np.uint8) * 255
        淡红掩码 = cv2.bitwise_and(淡红HSV, 红优势)
        return cv2.bitwise_or(强红掩码, 淡红掩码)

    def 识别敌方阵营边界(self, 屏幕图像: np.ndarray) -> dict:
        """识别敌方阵营的禁下兵边界，并返回可解释的边界状态。

        颜色边界只有在选中兵种后才会显示，所以固定的四边几何边界作为稳定回退；
        红色边界用于拒绝局部禁下兵点，实际是否消耗单位再由兵栏前后变化确认。
        """
        红色掩码 = self._提取红色边界掩码(屏幕图像)
        边界多边形 = np.array(
            [[点.x, 点.y] for 点 in self.地图边界顶点],
            dtype=np.int32,
        )
        边界带 = np.zeros_like(红色掩码)
        if 边界带.ndim == 2 and 边界带.shape[0] > 1 and 边界带.shape[1] > 1:
            cv2.polylines(边界带, [边界多边形], True, 255, 14)
        边界带像素 = max(1, cv2.countNonZero(边界带))
        红色边界像素 = cv2.countNonZero(cv2.bitwise_and(红色掩码, 边界带))
        覆盖率 = 红色边界像素 / 边界带像素
        看得见 = 0.025 <= 覆盖率 < 红色占几成就不是红线
        if 覆盖率 >= 红色占几成就不是红线:
            # rc402：12/26 21:21 橙色地板占 78%，每个落点都被当成禁区，16 条龙整场没放。认不出红线就照几何边界试，游戏会告诉我们能不能下
            红色掩码 = np.zeros_like(红色掩码)
        return {
            "边界顶点": [(点.x, 点.y) for 点 in self.地图边界顶点],
            "边界带宽": self.可下兵边界带宽,
            "颜色边界可见": 看得见,
            "红色边界覆盖率": round(覆盖率 * 100, 2),
            "识别方式": "颜色边界+几何边界" if 看得见 else "几何边界回退",
            "可下兵区域": "边界带外侧/边缘附近，阵营内部深处禁止尝试",
        }, 红色掩码

    def 准备可下兵区域(self, 上下文: 任务上下文, 屏幕图像=None, 强制刷新=False) -> dict:
        """建立本场可下兵区域标记，默认只截图一次，避免拖慢下兵。"""
        if getattr(上下文, "_部署区域已初始化", False) and not 强制刷新:
            return getattr(上下文, "本场可下兵区域", {})
        if 屏幕图像 is None:
            屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        边界状态, 红色掩码 = self.识别敌方阵营边界(屏幕图像)
        上下文.本场可下兵区域 = dict(边界状态)
        上下文.本场敌方阵营边界 = list(边界状态["边界顶点"])
        上下文._部署红色掩码 = 红色掩码
        上下文._部署区域已初始化 = True
        if not 强制刷新:
            上下文._部署边界已刷新 = False
        上下文.置脚本状态(
            f"下兵区域标记：{边界状态['识别方式']}，边界带宽{边界状态['边界带宽']:.0f}px，"
            f"红边覆盖率{边界状态['红色边界覆盖率']:.2f}%"
        )
        return 上下文.本场可下兵区域

    @staticmethod
    def _获取屏幕图像(
        上下文: 任务上下文,
        左: int,
        上: int,
        右: int,
        下: int,
        *,
        强制刷新: bool = False,
    ):
        """读取屏幕图像；强制刷新时兼容不接受该关键字参数的测试桩。"""
        if 强制刷新:
            try:
                return 上下文.op.获取屏幕图像cv(左, 上, 右, 下, 强制刷新=True)
            except TypeError:
                pass
        return 上下文.op.获取屏幕图像cv(左, 上, 右, 下)

    def 刷新选中兵种后的下兵边界(self, 上下文: 任务上下文) -> dict:
        """选中兵种后刷新一次红色禁下兵边界。"""
        # 切换槽位后必须绕过短时截图缓存，避免复核白框读到上一个槽位的旧帧而误跳本格。
        屏幕图像 = self._获取屏幕图像(上下文, 0, 0, 800, 600, 强制刷新=True)
        上下文._最近部署边界截图 = 屏幕图像
        状态 = self.准备可下兵区域(上下文, 屏幕图像, 强制刷新=True)
        上下文._部署边界已刷新 = True
        return 状态

    def 读取兵栏槽位选中状态(
        self, 上下文: 任务上下文, 兵栏项: dict
    ) -> bool | None:
        """复用边界刷新帧，用白框确认兵栏是否真的选中了目标槽位。"""
        屏幕图像 = getattr(上下文, "_最近部署边界截图", None)
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2:
            return None
        检测区域 = (11, 506, 775, 594)
        左, 上, 右, 下 = 检测区域
        if 屏幕图像.shape[0] < 下 or 屏幕图像.shape[1] < 右:
            return None
        兵栏图像 = 屏幕图像[上:下, 左:右].copy()
        是否有白框, 白框列表, _ = self.检测白色矩形框(兵栏图像)
        if not 是否有白框:
            return None
        槽位左, 槽位上, 槽位右, 槽位下 = [
            int(值) for 值 in 兵栏项.get("区域", ())
        ]
        槽位中心 = (
            (槽位左 + 槽位右) // 2 - 左,
            (槽位上 + 槽位下) // 2 - 上,
        )
        是否选中, _ = self.判断点是否被白框包裹(槽位中心, 白框列表)
        return bool(是否选中)

    def 复核兵栏槽位选择(self, 上下文: 任务上下文, 兵栏项: dict) -> bool:
        """槽位明确未选中时重试一次；仍未确认则阻止向地图误投。"""
        选择状态 = self.读取兵栏槽位选中状态(上下文, 兵栏项)
        if 选择状态 is not False:
            return True

        左, 上, 右, 下 = [int(值) for 值 in 兵栏项["区域"]]
        名称 = str(兵栏项.get("名称") or f"第{兵栏项.get('槽位')}格")
        上下文.置脚本状态(f"{名称}兵栏选择未确认，重试一次")
        if 上下文.点击(
            (左 + 右) // 2,
            (上 + 下) // 2,
            延时=random.randint(18, 35),
            是否精确点击=True,
        ) is False:
            上下文.置脚本状态(f"{名称}兵栏选择重试被安全层拒绝")
            return False
        上下文.脚本延时(80)
        self.刷新选中兵种后的下兵边界(上下文)
        选择状态 = self.读取兵栏槽位选中状态(上下文, 兵栏项)
        if 选择状态 is False:
            上下文.置脚本状态(
                f"{名称}重试后仍未确认选中，跳过该格避免误投"
            )
            return False
        return True

    @staticmethod
    def _长屏地图层纵向范围(上下文) -> tuple[int, int] | None:
        """长屏实体手机：地图层在参考画布中的纵向范围；16:9/模拟器返回 None。"""
        设备 = getattr(getattr(上下文, "op", None), "设备", None)
        映射 = getattr(设备, "_原生画面映射", None) if 设备 is not None else None
        取范围 = getattr(映射, "地图层参考纵向范围", None)
        if not callable(取范围):
            return None
        try:
            上, 下 = 取范围()
        except Exception:
            记录当前异常()
            return None
        return (int(上), int(下)) if 0 < int(上) < int(下) < 600 else None

    @staticmethod
    def _落点会碰到兵栏卡片(上下文, x: int, y: int) -> bool:
        """卡片正上方留出余量，避免把“下兵”点成“换选另一张卡”。

        实机 2026-12-12 14:33：连点雷龙时有一下压到攻城卡上沿，选中被切走、
        攻城器械被放出，之后每一下都提示“请选择其他兵种”，雷龙和英雄整场没下。
        英雄/攻城卡放出后会上抬约 25px、上方还有装备图标，余量要更大。
        """
        for 项 in getattr(上下文, "当前兵栏清单", None) or []:
            区域 = 项.get("区域") if isinstance(项, dict) else None
            if not 区域 or not (int(区域[0]) - 8 <= x <= int(区域[2]) + 8):
                continue
            余量 = 30 if 项.get("类别") in {"英雄", "攻城器械"} else 13
            if y > int(区域[1]) - 余量:
                return True
        return False

    def 下兵点是否位于可下兵区域(
        self,
        上下文: 任务上下文,
        下兵点: tuple[int, int],
        允许外扩: bool = False,
    ) -> bool:
        """用边界带、阵营多边形和红色禁区预检一个下兵点。

        ``允许外扩`` 只用于局部候选全部被拒后的外扩回退：边界带放宽到
        ``外扩下兵最大边界距离``，其余屏幕安全区、按钮禁区和阵营外侧
        约束不变。
        """
        try:
            x, y = int(下兵点[0]), int(下兵点[1])
        except (TypeError, ValueError, IndexError):
            return False
        # 避开顶部资源栏和底部兵栏，只允许在游戏画面可触控区域尝试。
        # 兵栏在参考坐标约 y=493 开始；旧的 y<=500 会把下兵点落到
        # 法术卡牌上，造成“法术已用完”并把后续兵种全部锁死。
        if not (20 <= x <= 780 and 20 <= y <= self.可下兵安全底边):
            return False
        if self._落点会碰到兵栏卡片(上下文, x, y):
            return False
        地图纵向 = self._长屏地图层纵向范围(上下文)
        if 地图纵向 is not None and not (地图纵向[0] + 8 <= y <= 地图纵向[1] - 8):
            return False
        for 禁区 in (self.放弃按钮禁区, self.搜索按钮禁区):
            禁左, 禁上, 禁右, 禁下 = 禁区
            if 禁左 <= x <= 禁右 and 禁上 <= y <= 禁下:
                return False

        边界状态 = getattr(上下文, "本场可下兵区域", {}) or {}
        边界带宽 = float(边界状态.get("边界带宽", self.可下兵边界带宽))
        if 允许外扩:
            边界带宽 = max(边界带宽, float(self.外扩下兵最大边界距离))
        if 取目标点到可进攻边缘最小距离(坐标(x, y)) > 边界带宽:
            return False

        多边形 = np.array(
            边界状态.get("边界顶点", [(点.x, 点.y) for 点 in self.地图边界顶点]),
            dtype=np.int32,
        )
        # 游戏会拒绝压线及阵营内点；要求落点离模型边界至少14px在外侧。
        if cv2.pointPolygonTest(多边形, (x, y), True) > -self.可下兵最小外侧安全距离:
            return False

        红色掩码 = getattr(上下文, "_部署红色掩码", None)
        if isinstance(红色掩码, np.ndarray) and 红色掩码.ndim == 2:
            半径 = 7
            左 = max(0, x - 半径)
            右 = min(红色掩码.shape[1], x + 半径 + 1)
            上 = max(0, y - 半径)
            下 = min(红色掩码.shape[0], y + 半径 + 1)
            if 右 > 左 and 下 > 上:
                局部红色比例 = cv2.countNonZero(红色掩码[上:下, 左:右]) / ((右 - 左) * (下 - 上))
                if 局部红色比例 >= 0.18:
                    return False
        return True

    def 生成可下兵候选点(self, 上下文: 任务上下文, 目标坐标: 坐标) -> list[tuple[int, int]]:
        """沿目标边界生成候选点，并遵守本场策略选定的进攻方向。"""
        self.准备可下兵区域(上下文)
        首选方向 = 取进攻方向(目标坐标)
        计划方向 = getattr(上下文, "本场进攻方向", None) or ()
        允许方向集合 = {
            str(方向)
            for 方向 in 计划方向
            if str(方向) in self.地图边界边
        }
        if 允许方向集合:
            # 候选边和实际点击点都受策略方向约束；边角附近的点可能被
            # 几何分类到相邻方向，后面还会按实际落点再次过滤。
            方向序列 = [
                方向
                for 方向 in self.地图边界边
                if 方向 in 允许方向集合
            ]
            if 首选方向 in 允许方向集合:
                方向序列.remove(首选方向)
                方向序列.insert(0, 首选方向)
        else:
            方向序列 = [首选方向] + [
                方向 for 方向 in self.地图边界边 if 方向 != 首选方向
            ]
        地图中心x = sum(点.x for 点 in self.地图边界顶点) / len(self.地图边界顶点)
        地图中心y = sum(点.y for 点 in self.地图边界顶点) / len(self.地图边界顶点)
        候选点列表 = []
        已有点 = set()

        # 先保留目标所在边的两个最近落点，再插入相邻边的首个落点。
        # 原实现先把同一条边的8个点全部放入列表；当这一条边实际被
        # 防御边界拒绝时，会在无效点上逐个截图确认，拖到整场战斗结束。
        # 交错方向可以在很少的尝试次数内找到另一条可部署边。
        候选组合 = [
            (方向序列[0], 切向偏移)
            for 切向偏移 in self.下兵切向偏移[:2]
        ]
        候选组合.extend(
            (方向, 0) for 方向 in 方向序列[1:]
        )
        候选组合.extend(
            (方向, 切向偏移)
            for 方向 in 方向序列
            for 切向偏移 in self.下兵切向偏移[2:]
        )

        for 方向, 切向偏移 in 候选组合:
            起点, 终点 = self.地图边界边[方向]
            边x = 终点.x - 起点.x
            边y = 终点.y - 起点.y
            边长平方 = max(1.0, float(边x * 边x + 边y * 边y))
            投影比例 = ((目标坐标.x - 起点.x) * 边x + (目标坐标.y - 起点.y) * 边y) / 边长平方
            投影比例 = max(0.06, min(0.94, 投影比例))
            边长 = math.sqrt(边长平方)
            切向单位x, 切向单位y = 边x / 边长, 边y / 边长

            边界x = 起点.x + 边x * 投影比例 + 切向单位x * 切向偏移
            边界y = 起点.y + 边y * 投影比例 + 切向单位y * 切向偏移
            外向x = 边界x - 地图中心x
            外向y = 边界y - 地图中心y
            外向长度 = max(1.0, math.hypot(外向x, 外向y))

            for 法向偏移 in self.下兵法向偏移:
                x = round(边界x + 外向x / 外向长度 * 法向偏移)
                y = round(边界y + 外向y / 外向长度 * 法向偏移)
                点 = (x, y)
                if 点 in 已有点 or not self.下兵点是否位于可下兵区域(上下文, 点):
                    continue
                已有点.add(点)
                if (
                    允许方向集合
                    and 取进攻方向(坐标(x, y)) not in 允许方向集合
                ):
                    continue
                候选点列表.append(点)
                if len(候选点列表) >= self.最大下兵位置尝试次数:
                    return sorted(
                        候选点列表,
                        key=lambda 候选点: math.hypot(
                            目标坐标.x - 候选点[0],
                            目标坐标.y - 候选点[1],
                        ),
                    )

        return sorted(
            候选点列表,
            key=lambda 候选点: math.hypot(
                目标坐标.x - 候选点[0],
                目标坐标.y - 候选点[1],
            ),
        )

    def 生成外扩下兵候选点(self, 上下文: 任务上下文, 目标坐标: 坐标) -> list[tuple[int, int]]:
        """沿目标所在边向外扩展的回退候选点（离几何边界 34/52/72px）。

        镜头比几何边界标定时更近时，边界外 18px 仍在敌方红区；越靠屏幕
        边缘越可能是真实可部署草地。只取目标投影附近的三个切向位置，
        外扩点仍须通过屏幕安全区、按钮禁区和红色禁区检查。
        """
        try:
            方向 = 取进攻方向(目标坐标)
            起点, 终点 = self.地图边界边[方向]
        except (KeyError, TypeError, AttributeError):
            return []
        计划方向 = {
            str(项) for 项 in (getattr(上下文, "本场进攻方向", None) or ())
        }
        地图中心x = sum(点.x for 点 in self.地图边界顶点) / len(self.地图边界顶点)
        地图中心y = sum(点.y for 点 in self.地图边界顶点) / len(self.地图边界顶点)
        边x = 终点.x - 起点.x
        边y = 终点.y - 起点.y
        边长平方 = max(1.0, float(边x * 边x + 边y * 边y))
        投影比例 = ((目标坐标.x - 起点.x) * 边x + (目标坐标.y - 起点.y) * 边y) / 边长平方
        投影比例 = max(0.06, min(0.94, 投影比例))
        边长 = math.sqrt(边长平方)
        切向单位x, 切向单位y = 边x / 边长, 边y / 边长
        # 使用该边真正的外法线（垂直于边、背离阵营中心），保证外扩距离
        # 就是到几何边界的距离；径向外推在边中段会少算约三分之一。
        法向x, 法向y = 切向单位y, -切向单位x
        中点x = 起点.x + 边x * 0.5
        中点y = 起点.y + 边y * 0.5
        if (中点x - 地图中心x) * 法向x + (中点y - 地图中心y) * 法向y < 0:
            法向x, 法向y = -法向x, -法向y
        结果: list[tuple[int, int]] = []
        for 法向偏移 in self.外扩下兵法向偏移:
            for 切向偏移 in (0, -30, 30):
                边界x = 起点.x + 边x * 投影比例 + 切向单位x * 切向偏移
                边界y = 起点.y + 边y * 投影比例 + 切向单位y * 切向偏移
                点 = (
                    round(边界x + 法向x * 法向偏移),
                    round(边界y + 法向y * 法向偏移),
                )
                if 点 in 结果:
                    continue
                if 计划方向 and 取进攻方向(坐标(*点)) not in 计划方向:
                    continue
                if not self.下兵点是否位于可下兵区域(上下文, 点, 允许外扩=True):
                    continue
                结果.append(点)
                break  # 每档外扩距离只取一个切向位置，控制尝试次数
        # 2026-12-22 rc332：当目标靠近底角/兵栏（如 (394,476)）时，沿底角外扩会掉进底部兵栏禁区
        # 导致结果为空或只剩 1 个红区点，整支大军 0% 发呆。结果不足 3 个时沿同一条边向上/中段爬升补点。
        if len(结果) < 3:
            for 备用比例 in (0.50, 0.25, 0.72, 0.12, 0.85):
                for 法向偏移 in self.外扩下兵法向偏移:
                    边界x = 起点.x + 边x * 备用比例
                    边界y = 起点.y + 边y * 备用比例
                    点 = (
                        round(边界x + 法向x * 法向偏移),
                        round(边界y + 法向y * 法向偏移),
                    )
                    if 点 in 结果:
                        continue
                    if 计划方向 and 取进攻方向(坐标(*点)) not in 计划方向:
                        continue
                    if not self.下兵点是否位于可下兵区域(上下文, 点, 允许外扩=True):
                        continue
                    结果.append(点)
                    break
                if len(结果) >= 4:
                    break
        # 左右顶点外侧是离建筑最远的屏幕边缘（rc170 被接受的 777,318 /
        # 773,320 都在右顶点外侧）。目标靠近左/右顶点时补一个角点。
        最近顶点 = 起点 if 投影比例 < 0.5 else 终点
        靠近顶点 = 投影比例 <= 0.3 or 投影比例 >= 0.7
        if 靠近顶点 and 最近顶点 in (左顶点, 右顶点):
            外向x = 最近顶点.x - 地图中心x
            外向y = 最近顶点.y - 地图中心y
            外向长度 = max(1.0, math.hypot(外向x, 外向y))
            角点 = (
                round(最近顶点.x + 外向x / 外向长度 * 32),
                round(最近顶点.y + 外向y / 外向长度 * 32),
            )
            if (
                角点 not in 结果
                and (not 计划方向 or 取进攻方向(坐标(*角点)) in 计划方向)
                and self.下兵点是否位于可下兵区域(上下文, 角点, 允许外扩=True)
            ):
                结果.append(角点)
        return 结果

    def 生成全图安全兜底下兵点(
        self,
        上下文: 任务上下文,
        优先方向: str | None = None,
    ) -> list[tuple[int, int]]:
        """当计划侧目标全部贴近底栏/红区无法下兵时，放宽方向限制扫描四边外围安全草地，彻底杜绝 0% 不下兵。

        本场别的兵已经在某处下成功过，就说明落点没问题、是这张卡选不中：只再给那几个点，
        不满地图试（攻城战车选中丢失时会多点十几下，还可能把兵撒到别的边）。
        """
        已成 = getattr(上下文, "_本场全局已确认下兵点", None)
        if isinstance(已成, dict) and 已成:
            return list(dict.fromkeys((int(点[0]), int(点[1])) for 点 in 已成.values() if 点))[:4]
        self.准备可下兵区域(上下文)
        地图中心x = sum(点.x for 点 in self.地图边界顶点) / len(self.地图边界顶点)
        地图中心y = sum(点.y for 点 in self.地图边界顶点) / len(self.地图边界顶点)
        计划们 = [str(d) for d in (getattr(上下文, "本场进攻方向", None) or ()) if str(d) in self.地图边界边]
        方向顺序: list[str] = []
        for d in ([str(优先方向)] if 优先方向 else []) + 计划们 + list(self.地图边界边.keys()):
            if d in self.地图边界边 and d not in 方向顺序:
                方向顺序.append(d)

        结果: list[tuple[int, int]] = []
        # 两轮扫描：首轮每条边取 2 个中段外草地点（前 8 点覆盖全图四边，绝不在单一被堵红边耗尽预算），
        # 次轮再补角段点，上限 12 点。
        for 比例组 in ((0.35, 0.65), (0.18, 0.82)):
            for 方向 in 方向顺序:
                起点, 终点 = self.地图边界边[方向]
                边x, 边y = 终点.x - 起点.x, 终点.y - 起点.y
                边长 = max(1.0, math.hypot(边x, 边y))
                法向x, 法向y = 边y / 边长, -边x / 边长
                if (起点.x + 边x * 0.5 - 地图中心x) * 法向x + (起点.y + 边y * 0.5 - 地图中心y) * 法向y < 0:
                    法向x, 法向y = -法向x, -法向y
                for 比例 in 比例组:
                    for 偏移 in (26, 48, 70):
                        点 = (
                            round(起点.x + 边x * 比例 + 法向x * 偏移),
                            round(起点.y + 边y * 比例 + 法向y * 偏移),
                        )
                        if 点 in 结果:
                            continue
                        if not self.下兵点是否位于可下兵区域(上下文, 点, 允许外扩=True):
                            continue
                        结果.append(点)
                        break
                    if len(结果) >= 12:
                        return 结果
        return 结果

    def 记录可下兵点标记(self, 上下文: 任务上下文, 目标候选点缓存: list[list[tuple[int, int]]]) -> None:
        """把本场预检通过的候选点保存到上下文，并在日志里给出可复核坐标。"""
        上下文.本场可下兵点标记 = {
            str(索引 + 1): list(候选点)
            for 索引, 候选点 in enumerate(目标候选点缓存)
        }
        上下文.本场下兵点列表 = [
            候选点[0] for 候选点 in 目标候选点缓存 if 候选点
        ]
        if not 目标候选点缓存:
            上下文.置脚本状态("本场没有生成可下兵候选点")
            return
        坐标摘要 = "；".join(
            f"目标{索引 + 1}:" + ",".join(f"{x},{y}" for x, y in 候选点[:3])
            for 索引, 候选点 in enumerate(目标候选点缓存)
            if 候选点
        )
        上下文.置脚本状态(
            f"本场标记{len(上下文.本场下兵点列表)}个可下兵点，"
            f"每个目标最多{self.最大下兵位置尝试次数}个候选；{坐标摘要}"
        )

    def 读取兵栏槽位图像(self, 上下文: 任务上下文, 兵栏项: dict):
        """读取一个兵栏槽位的小图，供下兵后反馈确认。"""
        try:
            左, 上, 右, 下 = [int(值) for 值 in 兵栏项["区域"]]
            return self._获取屏幕图像(上下文, 左, 上, 右, 下, 强制刷新=True)
        except (KeyError, TypeError, ValueError, RuntimeError):
            return None

    @staticmethod
    def _下兵方向缓存键(目标坐标: 坐标, 兵栏项: dict | None = None) -> str:
        """按兵栏、方向和目标分桶复用已经被游戏接受的落点。

        目标检测框会有几像素抖动，16px分桶足以复用同一资源建筑的落点；
        不能使用过大的分桶，否则相邻资源建筑会共享同一个落点，导致
        资源模式“死磕一个地方”。缓存粒度要小于常见建筑间距，同时保留
        少量检测抖动容错。
        """
        槽位 = (兵栏项 or {}).get("槽位", "未知")
        方向 = 取进攻方向(目标坐标)
        分桶x = int(目标坐标.x) // 16
        分桶y = int(目标坐标.y) // 16
        return f"{槽位}:{方向}:{分桶x}:{分桶y}"

    @staticmethod
    def _兵栏缓存键(兵栏项: dict | None = None) -> str:
        """按兵栏槽位隔离本场已经验证的全局安全落点。"""
        项 = 兵栏项 or {}
        槽位 = 项.get("槽位", "未知")
        类别 = 项.get("类别", "未知")
        return f"{槽位}:{类别}"

    @staticmethod
    def _下兵拒绝缓存键(兵栏项: dict, 下兵点: tuple[int, int]) -> tuple:
        """返回本场拒绝缓存键，避免不同兵栏互相污染。"""
        return (
            (兵栏项 or {}).get("槽位", "未知"),
            int(下兵点[0]),
            int(下兵点[1]),
        )

    @staticmethod
    def _兵栏反馈有效区域(图像):
        """只取卡牌内部：去掉左右卡缝和底部露出的战场。

        rc170 BlueStacks 实机兵栏卡距约 60px，而槽位框按 64px 固定格裁剪，
        卡缝和卡牌下沿会露出战场；闪电法术爆炸、烟雾和部队移动会让这些
        像素变化，旧逻辑据此把“未接受的点击”误判为下兵成功（结算页只
        损耗了闪电，日志却记录英雄/攻城/雷龙已确认）。
        """
        try:
            高, 宽 = 图像.shape[:2]
        except AttributeError:
            return 图像
        if 宽 >= 40 and 高 >= 60:
            return 图像[: 高 - 7, 6: 宽 - 6]
        return 图像

    def 单次单位仍被选中(self, 上下文: 任务上下文, 兵栏项: dict) -> bool:
        """英雄/攻城卡两侧白色选中框都还在，说明刚才的点击没有放出单位。

        实机（2026-12-12）：单位真正落地后游戏会立刻取消选中；点在红区被拒时
        白框保留。只看卡面像素变化会把选中动画当成“已下兵”，英雄整场没放。
        只有左右两条白边同时存在才算选中，相邻卡片的白框不会误判；读不到
        画面时返回 False，保持原有的像素反馈结论。
        """
        try:
            左, 上, 右, 下 = [int(值) for 值 in 兵栏项["区域"]]
            起点 = max(0, 左 - 6)
            图像 = self._获取屏幕图像(
                上下文, 起点, 上 + 17, 右 + 10, 下 - 14, 强制刷新=True
            )
            白色占比 = (图像.min(axis=2) > 185).mean(axis=0)
            if 白色占比.shape[0] < 50:
                return False
            左边 = float(白色占比[: 左 - 起点 + 6].max())
            右边 = float(白色占比[右 - 起点 - 10:].max())
        except (KeyError, TypeError, ValueError, AttributeError, RuntimeError):
            return False
        return 左边 >= 0.85 and 右边 >= 0.85

    兵栏右移步长 = 62
    兵栏右移最低增益 = 0.35

    def 战中画面检查(self, 上下文: 任务上下文) -> None:
        """下兵途中：先选掉“选择一项奖励”弹窗，再核对兵栏有没有多出一张卡。"""
        if not isinstance(getattr(上下文, "_战斗开始兵栏画面", None), np.ndarray):
            return
        # 未压暗时复用这一帧给兵栏对齐，避免每发之间重复截两次全屏。
        图像 = self._获取屏幕图像(上下文, 0, 0, 800, 600, 强制刷新=True)
        处理了 = self._先选掉战斗奖励弹窗(上下文, 图像)
        self.同步兵栏位置(上下文, None if 处理了 else 图像)

    def 同步兵栏位置(self, 上下文: 任务上下文, 图像=None) -> bool:
        """奖励兵/法术会插进兵栏，把后面的卡整体右移一格；认出后更新各卡区域。

        实机 2026-12-12 15:04、15:10、15:14：补闪电时误点到奖励兵卡，之后仍按
        旧位置点闪电，每场剩 5、6 个没放。做法：每张卡用开战时的图案，比较原位
        和右移一格哪个更像，再找整体最吻合的插入点（13 场截图回放：3 场真右移
        全部命中，其余零误报）。槽位编号不变，只改区域。
        """
        战前 = getattr(上下文, "_战斗开始兵栏画面", None)
        清单 = [
            项 for 项 in (getattr(上下文, "当前兵栏清单", None) or [])
            if isinstance(项, dict) and 项.get("区域")
        ]
        if not isinstance(战前, np.ndarray) or 战前.shape[:2] != (600, 800) or len(清单) < 2:
            return False
        if 图像 is None:
            图像 = self._获取屏幕图像(上下文, 0, 0, 800, 600, 强制刷新=True)
        if (
            not isinstance(图像, np.ndarray) or 图像.shape != 战前.shape
            or self._战斗画面被压暗(图像)
        ):
            return False
        清单 = sorted(清单, key=lambda 项: int(项["区域"][0]))
        战前灰, 现在灰 = (cv2.cvtColor(图, cv2.COLOR_BGR2GRAY) for 图 in (战前, 图像))

        实际偏移: dict[int, tuple[float, int]] = {}

        def 相似度(左: int, 偏移: int) -> float:
            模板 = 战前灰[518:560, 左 + 6:左 + 50]
            窗左 = max(0, 左 + 偏移 - 2)
            窗口 = 现在灰[512:566, 窗左:左 + 偏移 + 58]
            if 窗口.shape[1] < 模板.shape[1] or 模板.std() < 3:
                return 0.0
            _, 分数, _, 位置 = cv2.minMaxLoc(
                cv2.matchTemplate(窗口, 模板, cv2.TM_CCOEFF_NORMED)
            )
            if 偏移:
                实际偏移[左] = (float(分数), 窗左 + 位置[0] - 6 - 左)
            return float(分数)

        左边 = [int(项["区域"][0]) for 项 in 清单]
        原位 = [相似度(左, 0) for 左 in 左边]
        右移 = [相似度(左, self.兵栏右移步长) for 左 in 左边]
        单次 = [序 for 序, 项 in enumerate(清单) if 项.get("类别") in {"英雄", "攻城器械"}]
        # 奖励只会是兵或法术：插入点不可能在攻城/英雄这一段中间。
        候选 = [
            序 for 序 in range(len(清单))
            if not 单次 or 序 <= 单次[0] or 序 > 单次[-1]
        ]
        if not 候选:
            return False
        增益, 插入 = max(
            (sum(右移[序:]) - sum(原位[序:]), 序) for 序 in 候选
        )
        吻合度 = (sum(原位[:插入]) + sum(右移[插入:])) / len(清单)
        # 结算页没有兵栏，原位和右移都不像，不能当成右移。
        if 增益 < self.兵栏右移最低增益 or 吻合度 < 0.6:
            return False

        # 用最像的那张卡量出真实右移量（实测 60~64，各场略有不同）。
        步长 = max(实际偏移.get(左, (0.0, self.兵栏右移步长)) for 左 in 左边[插入:])[1]
        新战前 = 战前.copy()
        for 项 in reversed(清单[插入:]):
            左, 上, 右, 下 = [int(值) for 值 in 项["区域"]]
            新左 = min(左 + 步长, 800 - (右 - 左))
            新战前[上:下, 新左:新左 + 右 - 左] = 战前[上:下, 左:右]
            项["区域"] = (新左, 上, 新左 + 右 - 左, 下)
        新卡区域 = (左边[插入], *[int(值) for 值 in self._原区域(清单[插入], 左边[插入])])
        上下文._战斗开始兵栏画面 = 新战前
        上下文.本场兵栏槽位 = None
        上下文.置脚本状态(f"兵栏多出一张奖励卡，第{插入 + 1}张起整体右移一格，已更新位置")
        法术起点 = next((序 for 序, 项 in enumerate(清单) if 项.get("类别") == "药水"), len(清单))
        if 插入 <= (单次[0] if 单次 else 法术起点 - 1):
            数量 = self.读取槽位显示兵量(上下文, 新卡区域)
            if 数量 != 0:
                self._登记奖励兵(上下文, 新卡区域, 数量 or 1)
        return True

    @staticmethod
    def _原区域(右移后项: dict, 原左: int) -> tuple[int, int, int]:
        左, 上, 右, 下 = [int(值) for 值 in 右移后项["区域"]]
        return 上, 原左 + 右 - 左, 下

    @staticmethod
    def _登记奖励兵(上下文: 任务上下文, 区域, 数量: int) -> None:
        """插在攻城/英雄前面的是兵，排进清单，收尾复核时一起放；奖励法术不动。"""
        清单 = 上下文.当前兵栏清单
        槽位 = 100 + len(清单)
        清单.insert(0, {
            "槽位": 槽位, "类别": "兵种", "名称": "奖励兵", "数量": int(数量),
            "数量已确认": False, "区域": tuple(int(值) for 值 in 区域),
        })
        上下文.置脚本状态("奖励的是兵，收尾时一起放出去")

    def 兵栏卡片明确未选中(self, 上下文: 任务上下文, 兵栏项: dict) -> bool:
        """这张卡左侧没有白色选中框，说明手里选的不是它（或什么都没选）。

        只看左边框：右边框会被相邻卡片遮住（雷龙卡实测只有 0.16），选中的卡
        左边框恒为 1.00，没选中的不超过 0.3。读不到画面时返回 False。
        """
        try:
            左, 上, _右, 下 = [int(值) for 值 in 兵栏项["区域"]]
            图像 = self._获取屏幕图像(
                上下文, max(0, 左 - 6), 上 + 17, 左 + 6, 下 - 14, 强制刷新=True
            )
            if 图像.ndim != 3 or 图像.shape[0] < 40 or 图像.shape[1] < 8:
                return False
            return float((图像.min(axis=2) > 185).mean(axis=0).max()) < 0.5
        except (KeyError, TypeError, ValueError, AttributeError, RuntimeError):
            return False

    def _重新选中丢失的卡片(self, 上下文: 任务上下文, 兵栏项: dict) -> bool:
        """落点被拒后复核：确实没选中且还有单位时重新点卡，返回是否已重选。"""
        类别 = 兵栏项.get("类别")
        if 类别 not in {"兵种", "英雄", "攻城器械"} or getattr(上下文, "op", None) is None:
            return False
        画面 = self._获取屏幕图像(上下文, 0, 0, 800, 600, 强制刷新=True)
        if 画面.shape[:2] == (600, 800):
            if self._战斗画面被压暗(画面):
                # 这一下是被“选择一项奖励”弹窗挡住的：选掉后原点再试。
                self.战中画面检查(上下文)
                return True
            self.同步兵栏位置(上下文, 画面)
            for 项 in getattr(上下文, "当前兵栏清单", None) or []:
                if 项.get("槽位") == 兵栏项.get("槽位") and 项.get("区域"):
                    兵栏项["区域"] = 项["区域"]  # 收尾复核传进来的是副本
        if not self.兵栏卡片明确未选中(上下文, 兵栏项):
            return False
        if 类别 == "兵种":
            图像 = self.读取兵栏槽位图像(上下文, 兵栏项)
            if not isinstance(图像, np.ndarray) or self.是否为灰色图片(图像, 灰色比例阈值=0.85):
                return False
        elif not self.单次单位仍未部署(上下文, 兵栏项):
            # 英雄/攻城已经在场上时点它的卡会触发技能/放出援军，绝不重选。
            return False
        if 画面.shape[:2] == (600, 800) and 类别 == "兵种" and self.读取槽位显示兵量(
            上下文, 兵栏项["区域"]
        ) == 0:
            return False
        左, 上, 右, 下 = [int(值) for 值 in 兵栏项["区域"]]
        上下文.置脚本状态(
            f"{兵栏项.get('名称', '当前兵种')}的选中状态已丢失（不是落点问题），重新选中再下"
        )
        if 上下文.点击((左 + 右) // 2, (上 + 下) // 2, 是否精确点击=True) is False:
            return False
        上下文._当前选中兵栏槽位 = 兵栏项.get("槽位")
        上下文.脚本延时(120)
        return True

    def 单次单位仍未部署(self, 上下文: 任务上下文, 兵栏项: dict) -> bool:
        """英雄/攻城卡与开战前画面几乎一样，说明整场还没放出去。

        实机数值：未部署 0.00–0.03；已部署（技能图、灰卡、带血条的攻城卡）
        都在 0.10 以上。没有开战画面时返回 False，不改变原记录。
        """
        战前 = getattr(上下文, "_战斗开始兵栏画面", None)
        现在 = self.读取兵栏槽位图像(上下文, 兵栏项)
        if not isinstance(战前, np.ndarray) or not isinstance(现在, np.ndarray):
            return False
        左, 上, 右, 下 = [int(值) for 值 in 兵栏项["区域"]]
        战前槽位 = 战前[上:下, 左:右]
        if 战前槽位.shape != 现在.shape or 现在.size == 0:
            return False
        # 兵栏右移后会有一两个像素的错位（实测 0.055），左右各试 3 像素取最像的。
        最小差 = 1.0
        宽 = 现在.shape[1]
        for 错位 in range(-3, 4):
            前 = 战前槽位[:, max(0, -错位):宽 - max(0, 错位)]
            后 = 现在[:, max(0, 错位):宽 - max(0, -错位)]
            最小差 = min(最小差, float(np.mean(cv2.absdiff(前, 后))) / 255.0)
        return 最小差 < 0.075

    def 判断下兵反馈(self, 下兵前图像, 下兵后图像, 兵栏项: dict) -> bool:
        """通过兵栏前后变化判断游戏是否真正接受了下兵。"""
        if 下兵前图像 is None or 下兵后图像 is None:
            # 无法取到反馈图时，不重复投放，避免一次成功被当成失败而多下单位。
            return True
        try:
            if 下兵前图像.shape != 下兵后图像.shape:
                return False
            差异 = cv2.absdiff(
                self._兵栏反馈有效区域(下兵前图像),
                self._兵栏反馈有效区域(下兵后图像),
            )
            变化像素比例 = float(np.mean(np.max(差异, axis=2) > 18))
            if not np.any(差异):
                return False
            # rc183：未匹配模板的普通兵（活动兵，如冰霜大雪怪 x30）选中高亮/卡面
            # 动画就能让像素差过阈值，实机首个落点被误判为已接受，随后整批
            # 连点落在被拒区域（S182_strat 补下 62s）。数量可读时只认 xN 下降。
            if (
                兵栏项.get("类别") == "兵种"
                and str(兵栏项.get("名称", "") or "").startswith("未匹配")
            ):
                下兵前数量 = self._识别槽位数量(下兵前图像, self._识别槽位文本(下兵前图像))
                下兵后数量 = self._识别槽位数量(下兵后图像, self._识别槽位文本(下兵后图像))
                if 下兵前数量 is not None and 下兵后数量 is not None:
                    if 下兵后数量 < 下兵前数量:
                        return True
                    return not self.是否为灰色图片(下兵前图像) and self.是否为灰色图片(下兵后图像)
            if 变化像素比例 >= 0.012:
                return True

            # 普通兵种数量变化通常只改动兵栏上的 xN 数字，变化面积小于
            # 旧的 1.2% 阈值；这里使用轻量视觉阈值，避免每次都调用 OCR
            # 阻塞数秒。攻城器械/英雄仍保留 OCR 和灰度兜底。
            if 兵栏项.get("类别") == "兵种":
                if 变化像素比例 >= 0.0025:
                    return True
                return not self.是否为灰色图片(下兵前图像) and self.是否为灰色图片(下兵后图像)

            下兵前文本 = self._识别槽位文本(下兵前图像)
            下兵后文本 = self._识别槽位文本(下兵后图像)
            下兵前数量 = self._识别槽位数量(下兵前图像, 下兵前文本)
            下兵后数量 = self._识别槽位数量(下兵后图像, 下兵后文本)
            if 下兵前数量 is not None and 下兵后数量 is not None:
                return 下兵后数量 < 下兵前数量

            # 英雄/一次性攻城器械可能没有 xN，灰度变化作为兜底。
            return not self.是否为灰色图片(下兵前图像) and self.是否为灰色图片(下兵后图像)
        except Exception:
            记录当前异常()
            return False

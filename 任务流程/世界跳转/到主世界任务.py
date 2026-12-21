from 工具包.异常记录 import 记录当前异常
import cv2
import numpy as np

from 任务流程.世界跳转.进入世界基类 import 进入世界任务基类, 滑动配置
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建造菜单公共 import 建造菜单公共Mixin, 选墙后复位视距并取消选中
from 任务流程.建筑升级.升级安全识别 import _规范文本, 匹配商店付费危险词


class 到主世界任务(建造菜单公共Mixin, 进入世界任务基类):
    # 世界切换入口是夜世界海岸上的红白飞艇，不是右侧阵型编辑器。
    # 只扫描地图区，排除右上资源栏和右侧 HUD，避免资源纹理被旧船
    # 模板误判后把输入送到资源/编辑器按钮。
    # 当前 MuMu 夜世界截图里回主世界飞艇的红白帆贴在顶部边缘
    # （约 x=665..683,y=6..21），不能沿用 y=80 的地图区上限；
    # 固定模板的 HUD/顶部候选仍需经过页面复核，未确认转场不得继续。
    世界入口搜索区域 = (80, 0, 760, 590)
    # 固定尺寸模板失配时启用的多尺度搜索也必须覆盖整张地图；
    # 红白飞艇会随镜头落在右侧海岸，不能继续沿用基类左下窄带。
    # 仍由 _飞艇候选颜色可信 和高阈值共同授权，不扫描右上 HUD。
    世界入口多尺度安全区域 = (80, 0, 760, 590)
    # 夜世界镜头在战斗、收集或手动拖动后可能改变，飞艇不一定还在
    # 首帧右上岸边。主区域未命中时，再扫一个地图区备用区域；仍然只
    # 接受船模板的高置信命中，不允许颜色候选单独授权点击。
    世界入口备用搜索区域 = (80, 0, 760, 590)
    世界入口搜索滑动路径 = (
        # rc185：彻底删除 x=100 左侧 HUD/边界死点与后段往返抵消路径，
        # 前 4 步以东北斜向+向东单调直奔右上角海岸飞艇码头（兼顾左下暗区与左上顶边，
        # 单步同时推进北+东两轴，避免纯正交 4 步未及东北岸被后段南/西拖抵消）；
        # 横坐标严格落在安全地图带 x=180..660（避开 x<=130）。
        滑动配置((660, 150), (180, 450)),  # 1. 镜头向东北（同步向北+向东）
        滑动配置((660, 150), (180, 450)),  # 2. 镜头继续向东北
        滑动配置((660, 150), (180, 450)),  # 3. 镜头顶到东北海岸
        滑动配置((660, 260), (180, 260)),  # 4. 向东贴紧右上飞艇码头
        滑动配置((660, 430), (660, 170)),  # 5. 沿东岸微向南扫
        滑动配置((220, 180), (640, 180)),  # 6. 沿北岸微向西扫
    )

    def _读取入口搜索记忆起点(self, 上下文) -> int:
        """rc185：夜世界回主世界每次战后/刷墙后初始镜头不同，取消记忆单点续扫，始终从 idx=0 直奔东北海岸。"""
        return 0

    def __init__(self, 上下文: 任务上下文):
        super().__init__(
            上下文,
            判断图标路径="主世界圣水图标.bmp",
            # 国际服/测试服会根据镜头、动画帧和客户端资源版本显示不同
            # 的飞艇局部。回主世界必须使用完整模板集，不能只依赖前六张；
            # 否则入口明明在画面中，却会被误判为“未找到”并触发无效拖动。
            船模板路径=(
                "夜世界的船1.bmp|夜世界的船2.bmp|夜世界的船3.bmp|"
                "夜世界的船4.bmp|夜世界的船5.bmp|夜世界的船6.bmp|"
                "夜世界的船7.bmp|夜世界的船8.bmp|夜世界的船9.bmp|"
                "夜世界的船10.bmp|夜世界的船11.bmp|夜世界的船12.bmp"
            ),
            状态文本="主世界",
            滑动参数= 滑动配置((595,182),(135,250),)
        )
        self._二阶段已尝试菜单条目: set[str] = set()

    # ------------------------------------------------------------------
    # rc184：夜世界二阶段（奥仔前哨/山洞区域）识别与安全切回一阶段导航
    # ------------------------------------------------------------------
    夜世界二阶段地形区域 = (120, 100, 680, 460)
    夜世界二阶段山洞岩最低占比 = 0.30
    夜世界二阶段绿草最高占比 = 0.12
    夜世界二阶段岩草最小倍数 = 3.0
    夜世界一阶段绿草最低占比 = 0.25
    夜世界一阶段山洞岩最高占比 = 0.25
    夜世界双低地形绿草上限 = 0.05
    夜世界双低地形山洞岩上限 = 0.05
    夜世界双低地形触发拖动次数 = 3

    山洞入口模板路径 = ""
    山洞入口搜索区域 = (80, 60, 740, 540)
    山洞入口最低分数 = 0.80
    夜世界二阶段建造菜单最大翻页 = 2
    建造菜单翻页起点 = (692, 500)
    建造菜单翻页终点 = (692, 140)
    建造菜单翻页时长毫秒 = 420

    def _提取建造菜单ROI(self, 图像):
        return self._公共_提取建造菜单ROI(图像)

    def _获取已尝试菜单条目集合(self) -> set[str]:
        集合 = getattr(self, "_二阶段已尝试菜单条目", None)
        if not isinstance(集合, set):
            集合 = set()
            self._二阶段已尝试菜单条目 = 集合
        return 集合

    @staticmethod
    def _获取会话二区建筑黑名单(上下文) -> set[str]:
        """会话级二区建筑黑名单：跨轮记住点击后仍处于二区的备用建筑（如二区防空火炮）。"""
        集合 = getattr(上下文, "_夜世界二区建筑黑名单", None)
        if not isinstance(集合, set):
            集合 = set()
            try:
                setattr(上下文, "_夜世界二区建筑黑名单", 集合)
            except Exception:
                记录当前异常()
        return 集合

    @staticmethod
    def _建造菜单文本指纹(ocr结果) -> tuple[str, ...]:
        return tuple(
            str(项[1]).strip()
            for 项 in (ocr结果 or [])
            if isinstance(项, (list, tuple)) and len(项) >= 2 and str(项[1] or "").strip()
        )

    # 仅允许点击明确位于夜世界一阶段的安全建筑条目，绝不包含奥仔前哨/城墙/商店/宝石付费词。
    夜世界一阶段优先锚点词 = (
        "建筑大师大本营",
        "时光钟楼",
        "星空实验室",
        "宝石矿井",
        "圣水车",
        "战争直升机",
        "战争机器",
        "建筑大师兵营",
        "builderhall",
        "clocktower",
        "starlaboratory",
        "gemmine",
        "elixircart",
        "battlecopter",
        "battlemachine",
        "builderbarracks",
    )
    # 严格限定为“宝石矿井”建筑名称本身，绝不放宽“宝石/购买/跳过/加速”等危险词拦截。
    夜世界一阶段安全建筑精确白名单 = frozenset({"宝石矿井", "gemmine"})
    夜世界一阶段备用锚点词 = (
        "圣水收集器",
        "金矿",
        "储金罐",
        "圣水瓶",
        "多管迫击炮",
        "熔岩火炮",
        "巨型加农炮",
        "超级特斯拉电磁塔",
        "熔岩发射器",
        "加农炮",
        "双管加农炮",
        "撼地巨石",
        "箭塔",
        "特斯拉电磁塔",
        "守卫岗哨",
        "防空火炮",
        "防空炸弹发射器",
        "巨型地雷",
        "地雷",
        "弹射陷阱",
        "隐形弹簧",
        "烈焰火炉",
        "重型加农炮",
        "x连弩",
        "elixircollector",
        "goldmine",
        "goldstorage",
        "elixirstorage",
        "cannon",
        "doublecannon",
        "crusher",
        "archertower",
        "hiddentesla",
        "guardpost",
        "firecrackers",
        "airbombs",
        "megamine",
        "mine",
        "pushtrap",
        "springtrap",
        "roaster",
        "xbow",
    )
    夜世界二阶段排除条目词 = (
        "奥仔",
        "前哨",
        "哨站",
        "博仔",
        "棚屋",
        "治疗小屋",
        "城墙",
        "围墙",
        "戒指",
        "宝石",
        "购买",
        "跳过",
        "重置",
        "加速",
        "立即完成",
        "商店",
        "otto",
        "outpost",
        "bob",
        "hut",
        "wall",
        "ring",
        "gem",
        "shop",
        "buy",
        "skip",
        "boost",
    )

    @classmethod
    def _计算夜世界地形占比(cls, 屏幕图像) -> tuple[float, float]:
        """返回 800×600 地图中心区的 (绿草占比, 山洞灰蓝岩占比)。"""
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim != 3 or 屏幕图像.shape[2] < 3:
            return 0.0, 0.0
        try:
            图像 = 屏幕图像
            if 图像.shape[1] != 800 or 图像.shape[0] != 600:
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            左, 上, 右, 下 = cls.夜世界二阶段地形区域
            区域 = 图像[上:下, 左:右]
            if 区域.size == 0:
                return 0.0, 0.0
            hsv = cv2.cvtColor(区域, cv2.COLOR_BGR2HSV)
            h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
            绿草 = float(((h >= 42) & (h <= 92) & (s >= 40) & (v >= 45) & (v <= 175)).mean())
            山洞岩 = float(
                ((h >= 96) & (h <= 128) & (s >= 25) & (s <= 140) & (v >= 40) & (v <= 165)).mean()
            )
            return 绿草, 山洞岩
        except Exception:
            记录当前异常()
            return 0.0, 0.0

    def _是否处于夜世界二阶段(self, 屏幕图像) -> bool:
        """识别夜世界二阶段（奥仔前哨/山洞灰蓝岩地貌，非一阶段绿草海岸）。"""
        绿草, 山洞岩 = self._计算夜世界地形占比(屏幕图像)
        return (
            山洞岩 >= self.夜世界二阶段山洞岩最低占比
            and 绿草 <= self.夜世界二阶段绿草最高占比
            and 山洞岩 >= 绿草 * self.夜世界二阶段岩草最小倍数
        )

    def _是否处于夜世界一阶段(self, 屏幕图像) -> bool:
        """确认已回到夜世界一阶段（绿草地形占优且非山洞地貌）。"""
        绿草, 山洞岩 = self._计算夜世界地形占比(屏幕图像)
        return (
            绿草 >= self.夜世界一阶段绿草最低占比
            and 山洞岩 <= self.夜世界一阶段山洞岩最高占比
        )

    def _是否处于双低暗区(self, 屏幕图像) -> bool:
        """识别镜头迷失在暗色崖壁/峡谷/深水（绿草与山洞岩双低）区域。"""
        绿草, 山洞岩 = self._计算夜世界地形占比(屏幕图像)
        return (
            绿草 < self.夜世界双低地形绿草上限
            and 山洞岩 < self.夜世界双低地形山洞岩上限
        )

    def _是否需要强制一区锚点(
        self, 屏幕图像, 连续双低拖动次数: int = 0, 已执行双低复位: bool = False
    ) -> tuple[bool, str]:
        """二阶段山洞岩地貌，或双低暗区连续拖动 3 次仍未见草地/船时（最多 1 次），需走一区锚点复位。"""
        if self._是否处于夜世界二阶段(屏幕图像):
            return True, "二阶段"
        if (
            not 已执行双低复位
            and int(连续双低拖动次数) >= self.夜世界双低地形触发拖动次数
            and self._是否处于双低暗区(屏幕图像)
        ):
            return True, "双低暗区"
        return False, ""

    def _二阶段切回安全前置检查(self, 上下文) -> bool:
        """发送任何二阶段切回操作前，严格确认无停止信号、无保护触发、无危险弹窗、处于干净夜世界主页。"""
        中止原因 = self._检查安全中止原因(上下文)
        if 中止原因 is not None:
            上下文.置脚本状态(f"夜世界二阶段切回中止：{中止原因}")
            return False
        识别 = getattr(上下文, "识别点击画面", None)
        if callable(识别):
            try:
                try:
                    结果 = 识别(强制=True)
                except TypeError:
                    结果 = 识别()
            except Exception as 异常:
                上下文.置脚本状态(f"夜世界二阶段切回中止：页面安全复核异常({异常})")
                return False
            页面 = str(getattr(结果, "页面", "") or "")
            世界 = str(getattr(结果, "世界", "") or "")
            可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
            if 页面 != "夜世界主页" or 世界 != "夜世界" or 可信度 < 0.70:
                上下文.置脚本状态(
                    f"夜世界二阶段切回中止：当前页面为{页面 or '未知'}（世界={世界 or '未知'}，"
                    f"置信度={可信度:.2f}），非干净夜世界主页，禁止点击"
                )
                return False
        return True

    def _查找夜世界山洞入口(self, 屏幕图像) -> tuple[bool, tuple[int, int], float]:
        """如已配置山洞入口模板，仅在非 HUD 地图区执行高置信度匹配。"""
        模板路径 = str(getattr(self, "山洞入口模板路径", "") or "").strip()
        if not 模板路径 or not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2:
            return False, (0, 0), 0.0
        最佳匹配 = getattr(getattr(self, "模板识别", None), "执行最佳匹配", None)
        if not callable(最佳匹配):
            return False, (0, 0), 0.0
        try:
            图像 = 屏幕图像
            if 图像.shape[1] != 800 or 图像.shape[0] != 600:
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            左, 上, 右, 下 = [int(v) for v in self.山洞入口搜索区域]
            区域 = 图像[上:下, 左:右]
            if 区域.size == 0:
                return False, (0, 0), 0.0
            分数, 中心, 命中路径 = 最佳匹配(区域, 模板路径)
            分数 = float(分数)
            if 分数 < float(self.山洞入口最低分数):
                return False, (0, 0), 分数
            中心x = int(中心[0]) + 左
            中心y = int(中心[1]) + 上
            命中框 = self._船模板命中框(中心x, 中心y, 命中路径)
            if self._命中框压HUD(命中框) or not self._入口点击点不在HUD(
                中心x, 中心y, (中心x, 中心y)
            ):
                self._记录入口拒绝(
                    f"夜世界山洞入口候选{中心x},{中心y}与固定 HUD 重叠，拒绝点击"
                )
                return False, (0, 0), 分数
            return True, (中心x, 中心y), 分数
        except Exception:
            记录当前异常()
            return False, (0, 0), 0.0

    @classmethod
    def _查找夜世界一阶段菜单条目(
        cls, ocr结果, 已尝试条目=None
    ) -> tuple[tuple[int, int], str] | None:
        """从建造菜单 OCR 结果中挑选位于夜世界一阶段的安全建筑条目坐标，跳过已尝试条目。"""
        优先命中 = None
        备用命中 = None
        优先集 = tuple(_规范文本(词) for 词 in cls.夜世界一阶段优先锚点词)
        备用集 = tuple(_规范文本(词) for 词 in cls.夜世界一阶段备用锚点词)
        排除集 = tuple(_规范文本(词) for 词 in cls.夜世界二阶段排除条目词)
        已尝试集 = {
            _规范文本(项) for 项 in (已尝试条目 or ()) if _规范文本(项)
        }

        # 先收集列表中标注“新”/“new”的未建造条目纵坐标，避免误点新建筑进入放置模式。
        新建筑纵坐标列表: list[int] = []
        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            规范 = _规范文本(str(项[1] or "").strip())
            if not (规范 == "new" or (len(规范) <= 3 and "新" in 规范)):
                continue
            try:
                框 = 项[0]
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                if not xs or not ys:
                    continue
                ncx = int(round((min(xs) + max(xs)) / 2.0))
                ncy = int(round((min(ys) + max(ys)) / 2.0))
                if 585 <= ncx <= 795 and 70 <= ncy <= 515:
                    新建筑纵坐标列表.append(ncy)
            except (TypeError, ValueError, IndexError):
                continue

        for 项 in ocr结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            原文 = str(项[1] or "").strip()
            规范 = _规范文本(原文)
            if not 规范 or 规范 in 已尝试集:
                continue
            是精确白名单建筑 = 规范 in cls.夜世界一阶段安全建筑精确白名单
            if 匹配商店付费危险词(原文) or (
                not 是精确白名单建筑 and any(词 in 规范 for 词 in 排除集)
            ):
                continue
            try:
                框 = 项[0]
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                if not xs or not ys:
                    continue
                cx = int(round((min(xs) + max(xs)) / 2.0))
                cy = int(round((min(ys) + max(ys)) / 2.0))
            except (TypeError, ValueError, IndexError):
                continue
            # 严格限定在右侧建造菜单内容列表区，避开右上关闭 X 与底部标签栏。
            if not (585 <= cx <= 795 and 70 <= cy <= 515):
                continue
            # 跳过带“新”标签的未建造条目（纵坐标紧邻条目标题下方）。
            if any(0 <= (ncy - cy) <= 28 for ncy in 新建筑纵坐标列表):
                continue
            if any(词 in 规范 for 词 in 优先集):
                优先命中 = ((cx, cy), 原文)
                break
            if 备用命中 is None and any(词 in 规范 for 词 in 备用集):
                备用命中 = ((cx, cy), 原文)
        return 优先命中 or 备用命中

    def _等待夜世界一阶段确认(self, 上下文, 尝试次数: int = 4) -> bool:
        """等待并确认画面已切换回夜世界一阶段（或已直接进入主世界）。"""
        尝试次数 = max(1, int(尝试次数))
        for 序号 in range(尝试次数):
            if self._检查安全中止原因(上下文) is not None:
                return False
            try:
                新图 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            except Exception:
                记录当前异常()
                新图 = None
            try:
                if self.识别当前世界().当前世界 == "主世界":
                    return True
            except Exception:
                记录当前异常()
            if self._页面级确认目标世界(上下文):
                return True
            if (
                新图 is not None
                and self._是否处于夜世界一阶段(新图)
                and not self._是否处于夜世界二阶段(新图)
            ):
                识别 = getattr(上下文, "识别点击画面", None)
                if callable(识别):
                    try:
                        try:
                            页 = 识别(强制=True)
                        except TypeError:
                            页 = 识别()
                        页面名 = str(getattr(页, "页面", "") or "")
                        if 页面名 not in {"夜世界主页", "主世界主页"}:
                            if 序号 + 1 < 尝试次数:
                                上下文.脚本延时(500)
                            continue
                    except Exception:
                        记录当前异常()
                return True
            if 序号 + 1 < 尝试次数:
                上下文.脚本延时(500)
        return False

    def _通过建造菜单切回夜世界一阶段(self, 上下文) -> str:
        """通过建筑大师建造菜单定位一阶段建筑安全跳转回一阶段，并立即取消选中拉远视距。"""
        if not self._二阶段切回安全前置检查(上下文):
            return "中止"
        已打开, 结果 = self._公共_打开建造菜单并切换标签(
            上下文, "建筑和英雄", 夜世界=True
        )
        if getattr(self, "_建造菜单中断原因", "") or self._检查安全中止原因(上下文) is not None:
            return "中止"
        if not 已打开:
            上下文.置脚本状态("夜世界二阶段切回：未能确认打开建造菜单，本轮放弃菜单跳转")
            return "失败"

        已尝试条目 = self._获取已尝试菜单条目集合()
        会话二区黑名单 = self._获取会话二区建筑黑名单(上下文)
        禁用条目 = 已尝试条目 | 会话二区黑名单
        命中条目 = self._查找夜世界一阶段菜单条目(结果, 已尝试条目=禁用条目)
        上次文本 = self._建造菜单文本指纹(结果)
        最大翻页 = max(0, int(getattr(self, "夜世界二阶段建造菜单最大翻页", 2) or 0))
        for 翻页序号 in range(最大翻页):
            if 命中条目 is not None:
                break
            if bool(getattr(上下文, "_宝石保护已触发", False)) or self._存在内存保护(上下文):
                return "中止"
            停止 = getattr(上下文, "停止事件", None)
            try:
                if 停止 is not None and 停止.is_set():
                    self._公共_关闭建造菜单(上下文, ESC说明="停止信号关闭建造菜单")
                    return "中止"
            except Exception:
                记录当前异常()
            if getattr(上下文, "页面恢复失败", False):
                return "中止"
            保活 = getattr(上下文, "保活心跳", None)
            if callable(保活):
                保活(f"夜世界二阶段建造菜单翻页({翻页序号 + 1}/{最大翻页})")
            try:
                self._公共_快速滑动建造菜单(
                    上下文,
                    self.建造菜单翻页起点,
                    self.建造菜单翻页终点,
                    时长毫秒=self.建造菜单翻页时长毫秒,
                    保活说明=f"夜世界二阶段建造菜单翻页({翻页序号 + 1}/{最大翻页})",
                )
                if getattr(self, "_建造菜单中断原因", "") or self._检查安全中止原因(上下文) is not None:
                    return "中止"
                滚动后图像 = self._公共_取最新画面兼容(上下文)
                if 滚动后图像 is None:
                    break
                结果 = self._公共_识别建造菜单(上下文, 屏幕图像=滚动后图像)
            except Exception:
                记录当前异常()
                break
            if self._公共_检测建造菜单中断弹窗(上下文):
                return "中止"
            待检危险词结果 = [
                项 for 项 in (结果 or [])
                if not (
                    isinstance(项, (list, tuple))
                    and len(项) >= 2
                    and _规范文本(str(项[1] or "").strip()) in self.夜世界一阶段安全建筑精确白名单
                )
            ]
            if self._公共_包含危险词(待检危险词结果):
                self._公共_关闭建造菜单(上下文, ESC说明="建造菜单出现危险词安全关闭")
                return "中止"
            if not self._建造菜单任意标签已打开(结果):
                break
            当前文本 = self._建造菜单文本指纹(结果)
            if not 当前文本 or (上次文本 and 当前文本 == 上次文本):
                break
            上次文本 = 当前文本
            命中条目 = self._查找夜世界一阶段菜单条目(结果, 已尝试条目=禁用条目)

        if 命中条目 is None:
            self._公共_关闭建造菜单(
                上下文, ESC说明="夜世界二阶段切回未找到一阶段条目关闭建造菜单"
            )
            上下文.置脚本状态("夜世界二阶段切回：建造菜单中未发现可安全跳转的一阶段建筑")
            return "失败"

        (cx, cy), 条目文本 = 命中条目
        条目键 = _规范文本(条目文本)
        if 条目键:
            已尝试条目.add(条目键)
        上下文.置脚本状态(
            f"夜世界二阶段切回：通过建造菜单条目「{条目文本}」({cx},{cy})跳转回夜世界一阶段"
        )
        # 从夜世界二阶段跨山洞飞回一阶段存在约 1.2~1.5 秒镜头转场动画，
        # 需等待画面与右侧建造抽屉完全静止后再关闭抽屉，避免在转场帧误触发关闭拦截。
        if not self._公共_点击建造菜单安全点(上下文, cx, cy, 延时=1600):
            self._公共_关闭建造菜单(上下文, ESC说明="夜世界二阶段点击一阶段条目失败关闭菜单")
            return "中止"

        # 新版 CoC 右侧建造抽屉点击条目跳转镜头后仍保持展开，必须先关闭建造菜单，
        # 否则后续主页识别会被抽屉遮挡，导致无法复位视距和取消选中。
        for 关闭尝试 in range(2):
            self._公共_关闭建造菜单(
                上下文, ESC说明="夜世界二阶段点击一阶段条目后关闭建造菜单"
            )
            if getattr(上下文, "页面恢复失败", False) or self._检查安全中止原因(上下文) is not None:
                return "中止"
            try:
                复核图 = self._公共_取最新画面兼容(上下文)
                if 复核图 is None:
                    break
                if self._建造菜单任意标签已打开(self._公共_识别建造菜单(上下文, 屏幕图像=复核图)):
                    if 关闭尝试 == 0:
                        上下文.脚本延时(600)
                        continue
            except Exception:
                记录当前异常()
                break
            break

        # 点击建造菜单条目会选中对应一阶段建筑，立即复位最远视距并取消选中，避免底部操作条干扰找船。
        选墙后复位视距并取消选中(
            上下文, "夜世界二阶段切回一阶段", 检查刷墙中止=False
        )
        关闭升级面板 = getattr(上下文, "关闭升级详情弹窗", None)
        if callable(关闭升级面板):
            try:
                try:
                    关闭升级面板(允许目标世界="夜世界")
                except TypeError:
                    关闭升级面板()
            except Exception:
                记录当前异常()
        关闭英雄详情 = getattr(上下文, "关闭意外英雄升级详情弹窗", None)
        if callable(关闭英雄详情):
            try:
                关闭英雄详情()
            except Exception:
                记录当前异常()
        if getattr(上下文, "页面恢复失败", False):
            return "中止"
        if bool(getattr(上下文, "_城墙选中未取消", False)):
            上下文.置脚本状态(
                "夜世界二阶段切回中止：选中一阶段建筑后未能取消选中，禁止带着底部操作条找船"
            )
            return "中止"
        if self._检查安全中止原因(上下文) is not None:
            return "中止"
        if self._等待夜世界一阶段确认(上下文):
            已尝试条目.clear()
            return "成功"
        # rc185：点击备用建筑并复位后若仍处于夜世界二阶段，记入会话级二区建筑黑名单，
        # 后续跨轮不再优先点该建筑（如位于二区的防空火炮）。
        优先集 = tuple(_规范文本(词) for 词 in self.夜世界一阶段优先锚点词)
        if 条目键 and not any(词 in 条目键 for 词 in 优先集):
            try:
                复核二区图 = self._公共_取最新画面兼容(上下文)
            except Exception:
                记录当前异常()
                复核二区图 = None
            if 复核二区图 is not None and self._是否处于夜世界二阶段(复核二区图):
                会话二区黑名单.add(条目键)
                上下文.置脚本状态(
                    f"夜世界二阶段切回：备用建筑「{条目文本}」复位后仍处于二阶段，"
                    "已记入本会话二区建筑黑名单，后续跨轮不再优先点击"
                )
        return "失败"

    def _尝试从夜世界二阶段切回一阶段(self, 上下文, 屏幕图像) -> str:
        """优先尝试经护栏保护的山洞入口点击，未命中时回退至建造菜单一阶段锚点跳转。"""
        if not self._二阶段切回安全前置检查(上下文):
            return "中止"

        山洞命中, (cx, cy), 分数 = self._查找夜世界山洞入口(屏幕图像)
        if 山洞命中:
            上下文.置脚本状态(
                f"已定位夜世界山洞入口（分数{分数:.2f}，坐标{cx},{cy}），尝试切回一阶段"
            )
            点击结果 = 上下文.点击(cx, cy)
            if 点击结果 is False:
                上下文.页面恢复失败 = True
                上下文.置脚本状态(
                    f"夜世界山洞入口{cx},{cy}未被输入层接受，停止继续切回"
                )
                return "中止"
            上下文.脚本延时(800)
            if self._等待夜世界一阶段确认(上下文):
                return "成功"

        return self._通过建造菜单切回夜世界一阶段(上下文)

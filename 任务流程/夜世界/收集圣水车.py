from 工具包.异常记录 import 记录当前异常
from dataclasses import dataclass
import time

import cv2
import numpy as np
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.夜世界打鱼.夜世界基础任务类 import 夜世界基础任务
from 任务流程.世界跳转.世界识别器 import 世界识别器


@dataclass
class 滑动配置:
    起点: tuple[int, int]
    终点: tuple[int, int]


class 收集圣水车任务(夜世界基础任务):
    MAX_连续失败次数 = 5  # 定义最大允许失败次数常量
    收集圣水连续出错次数 = 0  # 初始化计数器
    船模板路径 = (
        "夜世界的船1.bmp|夜世界的船2.bmp|夜世界的船3.bmp|"
        "夜世界的船4.bmp|夜世界的船5.bmp|夜世界的船6.bmp|"
        "夜世界的船7.bmp|夜世界的船8.bmp|夜世界的船9.bmp|"
        "夜世界的船10.bmp|夜世界的船11.bmp|夜世界的船12.bmp"
    )

    # 新版夜世界（16:9 实拍）圣水车+紫色可收集气泡模板。只有车上有可收集
    # 圣水时才显示气泡，因此命中即代表“有圣水可收”。实拍自身 1.00，
    # 其它画面（含圣水收集器气泡）最高 0.56；阈值留足余量。
    圣水车模板路径 = "夜世界圣水车_16比9.bmp"
    圣水车模板最低分数 = 0.78
    # 实机双指拉远后镜头缩放存在轻微浮动；原尺度优先命中后，仅在有限
    # 缩放区间内做多尺度兜底，阈值保持 0.78 不放松。
    圣水车缩放尺度 = (
        (0.92, 0.92),
        (0.85, 0.85),
        (1.08, 1.08),
        (1.15, 1.15),
    )
    船锚点缩放尺度 = (
        (0.90, 0.90),
        (0.82, 0.82),
        (1.10, 1.10),
        (1.20, 1.20),
    )
    船锚点多尺度比例 = (0.70, 0.80, 0.90, 1.00, 1.15, 1.30)
    # 模板中心（气泡与车之间）到车体可点击位置的偏移（逻辑画布）。
    圣水车点击偏移 = (2, 18)
    # 默认拉远镜头下圣水车在画面上方之外；只允许沿地图边缘的有限拖动，
    # 每次拖动后都重新确认仍在夜世界、未误开详情。
    最大边缘拖动次数 = 8
    圣水车搜索拖动路径 = (
        # rc185：前 3 步东北斜向 + 第 4 步向东单调收敛至东北海岸（与回主世界找船路径一致，
        # 即使从左下/左上/刚回一区出发也能稳定抵达东北海岸）；第 5–6 步沿东海岸向南扫，
        # 覆盖码头木船与圣水车；第 7–8 步在过冲到东海深水时微向西南/西回拉至岸边，
        # 全程严格在安全地图带 x=180..660，绝不向西北海峡偏移。
        滑动配置((660, 150), (180, 450)),
        滑动配置((660, 150), (180, 450)),
        滑动配置((660, 150), (180, 450)),
        滑动配置((660, 260), (180, 260)),
        滑动配置((660, 430), (660, 170)),
        滑动配置((660, 430), (660, 170)),
        滑动配置((220, 430), (620, 190)),
        滑动配置((220, 260), (620, 260)),
    )
    船锚点最小横坐标 = 180
    船锚点最小纵坐标 = 6
    右拖有效最小右移像素 = 25
    地图无位移阈值 = 3.0

    def __init__(self, 上下文: '任务上下文'):
        super().__init__(上下文)
        self._世界识别器 = 世界识别器(self.模板识别)
        # 已确认仍在夜世界但本轮没有找到可安全确认的圣水车，
        # 与页面/输入异常区分开；前者可以由外层跳过收集继续战斗。
        self._本轮未发现可收集圣水车 = False
        self._本轮圣水车为空 = False

    def _实体手机非16比9画面(self) -> bool:
        """当前是否为地图比例未校准的非 16:9 实体设备（平板等）。

        比 16:9 更宽的长屏手机（``长屏画面映射``）除外：ELP-NX9 2700×1224 实测
        最远视距下映射后的地图层与 16:9 模拟器同一村庄 ORB 比例 1.00，圣水车
        模板 0.93 命中、船锚偏移与 16:9 一致，已实机收集成功，照常收集。
        """
        设备 = getattr(getattr(self.上下文, "op", None), "设备", None)
        if 设备 is None:
            return False
        try:
            是实体 = bool(设备._是实体设备连接())
        except Exception:
            记录当前异常()
            return False
        映射 = getattr(设备, "_原生画面映射", None)
        if not 是实体 or 映射 is None:
            return False
        from 模块.画面几何 import 长屏画面映射

        return not isinstance(映射, 长屏画面映射)

    def 执行(self) -> bool:
        try:
            self._输入已拒绝 = False
            self._本轮未发现可收集圣水车 = False
            self._本轮圣水车为空 = False
            self._收集已点击 = False
            截止 = getattr(self.上下文, "_空车复查时间", 0)
            if isinstance(截止,(int,float)) and 0 < 截止-time.monotonic() <= 600:
                self._本轮圣水车为空 = True
                self.上下文.置脚本状态("圣水车已确认空车，十分钟内不重复打开")
                return True
            if self._实体手机非16比9画面():
                # 实体平板（HEY-W09 2000×1200）实测：船锚偏移候选按 16:9 地图
                # 比例计算，落到防空火炮与其“升级”按钮上，弹出升级确认框。
                # 地图层比例未在非 16:9 实体设备上校准前，不自动点圣水车。
                self._本轮未发现可收集圣水车 = True
                self.上下文.置脚本状态(
                    "实体平板画面：圣水车位置未校准，本轮跳过自动收集圣水车（请手动收取），继续夜世界战斗"
                )
                return True
            找不到夜世界船的次数 = 0
            最大扫描次数 = self.最大边缘拖动次数 + 1
            已拖动次数 = 0
            搜索路径序号 = 0
            右拖已失效 = False
            上次右拖前锚点: tuple[int, int] | None = None
            上次右拖前缩略 = None
            已检查一阶段前置 = False

            while 找不到夜世界船的次数 < 最大扫描次数:
                self._保活心跳(f"收集圣水车扫描({找不到夜世界船的次数 + 1}/{最大扫描次数})")
                if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                    self.上下文.置脚本状态("收到停止请求，停止圣水车扫描")
                    return False
                if not self._夜世界仍在前台():
                    self.上下文.置脚本状态(
                        "收集圣水车前未确认仍在夜世界，停止所有候选点击",
                        级别="警告",
                    )
                    return False
                if not 已检查一阶段前置:
                    已检查一阶段前置 = True
                    if not self._确认处于夜世界一阶段():
                        return False

                # 新版：直接定位“圣水车+可收集气泡”。命中后点击车体并
                # 必须通过“聖水車”标题 OCR 才会点收集按钮。
                车命中, 车坐标, 车分数 = self._查找圣水车模板()
                if 车命中:
                    点击x, 点击y = 车坐标
                    self.上下文.置脚本状态(
                        f"已定位圣水车（模板分数{车分数:.2f}），点击车体{点击x},{点击y}并用标题 OCR 确认"
                    )
                    if self.上下文.点击(点击x, 点击y) is False:
                        self.上下文.置脚本状态(
                            "圣水车点击被安全输入层拒绝，停止本次收集",
                            级别="警告",
                        )
                        return False
                    self.上下文.脚本延时(600)
                    if self.尝试收集圣水():
                        if self._本轮圣水车为空:
                            self.上下文.置脚本状态(
                                f"确认圣水车为空并返回夜世界主页：{点击x},{点击y}"
                            )
                        else:
                            self.上下文.置脚本状态(
                                f"已确认圣水车面板并完成收集：{点击x},{点击y}"
                            )
                        return True
                    if self._输入已拒绝 or getattr(self, "_收集已点击", False):
                        return False
                    self._关闭候选详情面板()
                    if self._输入已拒绝 or not self._夜世界仍在前台():
                        return False
                    self._本轮未发现可收集圣水车 = True
                    self.上下文.置脚本状态(
                        "圣水车模板命中但未确认圣水车面板；本周期跳过，不再尝试其它点",
                        级别="警告",
                    )
                    return False

                是否匹配, (x, y), 船分数 = self._查找海岸船锚点()

                if 是否匹配:
                    if self.是否在危险区域内(x, y):
                        self.上下文.置脚本状态("圣水车位于危险区域，跳过收集")
                        self._处理失败()
                        return False

                    self.上下文.置脚本状态(
                        f"定位到海岸船锚点（模板分数{船分数:.2f}），"
                        "点击船旁圣水车候选点并用标题 OCR 确认"
                    )
                    from 模块.画面几何 import 点在主页HUD内

                    # rc185：若已确认红白船锚，但船西南侧的真实紫水车落入左侧 HUD 禁区，
                    # 或船体位置偏下/偏左（y>320 或 x<380）导致西南车位尚未完全进入安全视野，
                    # 先平移镜头把船移至右上方安全位（把圣水车拉进画面中央），避免落回近偏移误点木栈道切回主世界。
                    if (
                        not 右拖已失效
                        and 已拖动次数 < self.最大边缘拖动次数
                        and 找不到夜世界船的次数 + 1 < 最大扫描次数
                    ):
                        try:
                            当前屏 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                        except Exception:
                            记录当前异常()
                            当前屏 = None
                        安全紫车 = self._定位船西南紫水车(当前屏, x, y, 允许HUD内=False)
                        全部紫车 = (
                            self._定位船西南紫水车(当前屏, x, y, 允许HUD内=True)
                            if not 安全紫车
                            else []
                        )
                        紫车在左HUD = bool(全部紫车 and all(点[0] <= 180 for 点 in 全部紫车))
                        船位裁切西南车 = (
                            not 安全紫车
                            and isinstance(当前屏, np.ndarray)
                            and 当前屏.ndim == 3
                            and 当前屏.size > 0
                            and (x < 380 or y > 320)
                            and self._船锚颜色可信(当前屏, x, y)
                            and self._评估圣水车候选视觉分(当前屏, x - 132, y + 34) < 0.08
                        )
                        if 紫车在左HUD or 船位裁切西南车:
                            当前缩略 = self._抓取地图缩略图()
                            if y > 320:
                                避让路径 = 滑动配置((340, 380), (430, 270))
                                避让说明 = f"船锚({x},{y})偏下且西南圣水车未入安全区，向西南平移镜头把圣水车拉入中央"
                            else:
                                避让路径 = 滑动配置((320, 290), (430, 290))
                                避让说明 = f"船锚({x},{y})偏左且西南圣水车落入左侧 HUD，向右平移镜头把圣水车移入安全区"
                            上次右拖前锚点 = (int(x), int(y))
                            上次右拖前缩略 = 当前缩略
                            已拖动次数 += 1
                            找不到夜世界船的次数 += 1
                            self.上下文.置脚本状态(
                                f"{避让说明}（{已拖动次数}/{self.最大边缘拖动次数}）"
                            )
                            if not self._边缘拖动(避让路径):
                                return False
                            if 上次右拖前缩略 is not None:
                                拖后缩略 = self._抓取地图缩略图()
                                if self._地图缩略图无位移(上次右拖前缩略, 拖后缩略):
                                    右拖已失效 = True
                            continue

                    候选点 = self._生成圣水车候选点(x, y)
                    已尝试数 = 0
                    HUD跳过点: list[tuple[int, int]] = []
                    已命中旁建筑点: list[tuple[int, int]] = []
                    for 序号, (点击x, 点击y, 来源) in enumerate(候选点, 1):
                        self._保活心跳(f"尝试打开圣水车候选({序号}/{len(候选点)})")
                        if 点在主页HUD内(点击x, 点击y) or self.是否在危险区域内(点击x, 点击y):
                            HUD跳过点.append((点击x, 点击y))
                            self.上下文.置脚本状态(
                                f"圣水车候选点{点击x},{点击y}（{来源}）位于 HUD 或危险区域，跳过点击"
                            )
                            continue
                        if 已尝试数 > 0:
                            from 任务流程.收集资源 import 点在建筑操作栏内

                            if 点在建筑操作栏内(点击x, 点击y):
                                # 前一个候选点可能选中了普通建筑：底部只弹出建筑
                                # 操作栏（信息/升级），没有红色关闭 X 可供收起。
                                # 实体平板实测下一候选正好落在“升级”上并弹出
                                # “确定升至8级吗？”确认框。操作栏区域一律跳过。
                                HUD跳过点.append((点击x, 点击y))
                                self.上下文.置脚本状态(
                                    f"圣水车候选点{点击x},{点击y}（{来源}）落在建筑操作栏区域，"
                                    "前一点可能已选中建筑，跳过以免误点升级"
                                )
                                continue
                        是船偏移候选 = str(来源).startswith("船模板兼容偏移")
                        if 是船偏移候选 and any(
                            ((点击x - 禁x) ** 2 + (点击y - 禁y) ** 2) ** 0.5 <= 16.0
                            for 禁x, 禁y in 已命中旁建筑点
                        ):
                            self.上下文.置脚本状态(
                                f"圣水车候选点{点击x},{点击y}（{来源}）紧邻已误点旁建筑区域（<=16px），跳过点击"
                            )
                            continue
                        if 是船偏移候选 and 已命中旁建筑点 and 已尝试数 >= 2:
                            self.上下文.置脚本状态(
                                "圣水车回退候选已触发旁建筑详情且达到安全尝试上限(2)，提前收手"
                            )
                            break
                        已尝试数 += 1
                        self.上下文.置脚本状态(
                            f"尝试打开圣水车：第{序号}个候选点{点击x},{点击y}（{来源}）"
                        )
                        if self.上下文.点击(点击x, 点击y) is False:
                            self.上下文.置脚本状态(
                                "圣水车候选点点击被安全输入层拒绝，停止剩余候选点击",
                                级别="警告",
                            )
                            return False
                        self._本次候选命中圣水车弹窗 = False
                        if self.尝试收集圣水():
                            if self._本轮圣水车为空:
                                self.上下文.置脚本状态(
                                    f"确认圣水车为空并返回夜世界主页：{点击x},{点击y}"
                                )
                            else:
                                self.上下文.置脚本状态(
                                    f"已确认圣水车面板并完成收集：{点击x},{点击y}"
                                )
                            return True
                        if self._输入已拒绝 or getattr(self, "_收集已点击", False):
                            # 收集已点下但未确认回到主页：不再点击其它候选。
                            return False
                        if getattr(self, "_本次候选命中圣水车弹窗", False):
                            # 已确认打开的是圣水车弹窗（非旁建筑详情），绝不计入旁建筑上限；
                            # 但它没有成功收尾（空车文案/高置信结构均未确认），弹窗仍开着，
                            # 绝不能把下一个地图候选坐标点在弹窗上。只用圣水车弹窗自己的
                            # 关闭 X 收起，然后结束本轮（其余候选都是同一辆车的偏移点）。
                            self.上下文.置脚本状态(
                                "候选点已打开圣水车弹窗但未确认可收集/空车，关闭弹窗后结束本轮，不再点击其它候选",
                                级别="警告",
                            )
                            if not self._输入已拒绝:
                                self._关闭圣水车面板并确认主页(未确认=True)
                            return False
                        # 点击候选点可能打开了普通建筑详情页。不能把下一
                        # 个地图坐标继续点在详情页上，否则会把后续输入带到
                        # 错误页面。只在右上角明确识别到红色关闭按钮时关闭，
                        # 不发送无条件 ESC，避免退回主世界或模拟器桌面。
                        关闭了详情 = bool(self._关闭候选详情面板())
                        if 关闭了详情:
                            已命中旁建筑点.append((点击x, 点击y))
                            self._记录旁建筑遮挡偏移(点击x - x, 点击y - y)
                        if self._输入已拒绝:
                            return False
                        if not self._夜世界仍在前台():
                            self.上下文.置脚本状态(
                                "圣水车候选点击后已回到主世界，停止剩余候选点击",
                                级别="警告",
                            )
                            return False

                    # rc184/rc185：若船锚点靠左边缘导致所有船旁偏移候选均落入左侧 HUD 禁区
                    # （未发出任何点击），尝试向右拖动地图移入安全区；若顶死左边界无位移或
                    # 锚点未明显右移（新x - 旧x < 25），立即判定右拖无效并切回东北搜索路径，
                    # 绝不放宽或缩小 HUD/宝石禁区。
                    if (
                        已尝试数 == 0
                        and HUD跳过点
                        and 已拖动次数 < self.最大边缘拖动次数
                        and 找不到夜世界船的次数 + 1 < 最大扫描次数
                    ):
                        当前缩略 = self._抓取地图缩略图()
                        if 上次右拖前锚点 is not None:
                            锚点右移 = int(x) - int(上次右拖前锚点[0])
                            地图未动 = self._地图缩略图无位移(上次右拖前缩略, 当前缩略)
                            if 地图未动 or 锚点右移 < self.右拖有效最小右移像素:
                                右拖已失效 = True
                                self.上下文.置脚本状态(
                                    f"圣水车向右避让拖动无效（锚点右移{锚点右移}px，地图未动={地图未动}），"
                                    "后续改走东北搜索路径"
                                )
                        平均跳过x = sum(点[0] for 点 in HUD跳过点) / len(HUD跳过点)
                        是右拖 = 平均跳过x <= 180 and not 右拖已失效
                        if 是右拖:
                            避让路径 = 滑动配置((220, 290), (480, 290))
                            方向说明 = "向右移入安全区"
                            上次右拖前锚点 = (int(x), int(y))
                            上次右拖前缩略 = 当前缩略
                        else:
                            避让路径 = self.圣水车搜索拖动路径[
                                搜索路径序号 % len(self.圣水车搜索拖动路径)
                            ]
                            搜索路径序号 += 1
                            方向说明 = "沿东北路径搜索海岸"
                            上次右拖前锚点 = None
                            上次右拖前缩略 = None
                        已拖动次数 += 1
                        找不到夜世界船的次数 += 1
                        self.上下文.置脚本状态(
                            f"圣水车候选点均落入 HUD 禁区（共{len(HUD跳过点)}个），"
                            f"拖动地图{方向说明}后重试（{已拖动次数}/{self.最大边缘拖动次数}）"
                        )
                        if not self._边缘拖动(避让路径):
                            return False
                        if 是右拖 and 上次右拖前缩略 is not None:
                            拖后缩略 = self._抓取地图缩略图()
                            if self._地图缩略图无位移(上次右拖前缩略, 拖后缩略):
                                右拖已失效 = True
                                self.上下文.置脚本状态(
                                    "圣水车向右避让拖动后地图无位移（已顶死左边界），"
                                    "后续改走东北搜索路径"
                                )
                        continue

                    self.上下文.置脚本状态(
                        "未成功打开圣水车界面，已尝试动态气泡和全部安全备用点；"
                        "不点击宝石或商店，保留当前夜世界画面",
                        级别="警告",
                    )
                    if not self._夜世界仍在前台():
                        self.上下文.置脚本状态(
                            "圣水车候选全部未命中且无法再次确认夜世界，停止后续输入",
                            级别="警告",
                        )
                        return False
                    # 点击被接受但未打开圣水车面板属于可重试漏检：本
                    # 周期跳过收集，让外层继续资源流程；下一次周期再
                    # 重新定位，不把一次漏点升级为整个夜世界任务失败。
                    self._本轮未发现可收集圣水车 = True
                    self.上下文.置脚本状态(
                        "圣水车候选均未打开面板，确认仍在夜世界；跳过本周期并留待下次重试",
                        级别="警告",
                    )
                    return False

                else:
                    # 新版夜世界主页可能没有旧版“船”局部素材，但可
                    # 收集的圣水车仍会显示紫色资源气泡。旧流程只有在
                    # 船模板命中后才扫描气泡，结果会在实机上无意义地
                    # 滑动五轮。动态候选同样必须逐点经过标题 OCR 和
                    # 夜世界复核，不能把颜色命中直接当成圣水车。
                    动态候选点 = self._生成动态紫色候选点()
                    if 动态候选点:
                        self.上下文.置脚本状态(
                            f"旧版船模板未命中，发现{len(动态候选点)}个动态资源气泡；"
                            "仅用于定位后拖动地图，不直接点击，避免误开资源建筑或离开夜世界"
                        )
                        # 紫色气泡也可能属于储存罐、建筑或升级提示。当前
                        # 版本无法仅凭颜色证明它就是圣水车；若在此直接点
                        # 击，错误坐标可能把输入送到世界切换入口/系统边
                        # 缘。真正可点击的圣水车必须先由船模板命中并在
                        # 面板 OCR 中确认，动态候选只用于决定下一次拖动。
                        self.上下文.置脚本状态(
                            "动态资源气泡未达到可点击置信度，继续安全搜索；禁止误点"
                        )
                    找不到夜世界船的次数 += 1
                    self.上下文.置脚本状态(
                        f"定位圣水车位置中... ({找不到夜世界船的次数}/{最大扫描次数})"
                    )
                    # 这里曾在每次未命中后无条件发送一指拖动。MuMu 的
                    # organized display 在触摸设备短暂失去响应时会把这次
                    # ADB 输入拖到超时，任务线程因此长时间没有心跳，表现
                    # 为“卡在夜世界主页”。圣水车未被可靠定位时，继续盲目
                    # 拖图也不能证明下一帧仍是夜世界；达到有限次数后安全
                    # 返回，由外层停止后续进攻并保留当前画面。
                    if 找不到夜世界船的次数 >= 最大扫描次数:
                        self.上下文.置脚本状态(
                            "有限扫描仍未确认圣水车；已连续确认仍在夜世界，"
                            "本轮跳过圣水车收集，不再发送拖动或其它点击",
                            级别="警告",
                        )
                        self._本轮未发现可收集圣水车 = True
                        return False

                    if 已拖动次数 < self.最大边缘拖动次数:
                        路径 = self.圣水车搜索拖动路径[搜索路径序号 % len(self.圣水车搜索拖动路径)]
                        搜索路径序号 += 1
                        已拖动次数 += 1
                        self.上下文.置脚本状态(
                            f"未确认圣水车，沿地图边缘拖动搜索（{已拖动次数}/{self.最大边缘拖动次数}）"
                        )
                        if not self._边缘拖动(路径):
                            return False
                        continue
                    self.上下文.置脚本状态("未确认圣水车，边缘拖动次数已用完，短暂等待后重试")
                    self.上下文.脚本延时(250)
            self.上下文.置脚本状态(
                "圣水车扫描已达到安全上限，保留当前夜世界画面",
                级别="警告",
            )
            return False
        except RuntimeError as e:
            self.异常处理(e)
            return False

    @staticmethod
    def _船锚颜色可信(屏幕: np.ndarray, 坐标x: int, 坐标y: int) -> bool:
        """复用进入世界任务基类的红白船体/帆颜色证据校验，拒绝岩石/松林假纹理锚点。"""
        if not isinstance(屏幕, np.ndarray) or 屏幕.ndim != 3 or 屏幕.shape[2] < 3:
            return False
        try:
            from 任务流程.世界跳转.进入世界基类 import 进入世界任务基类

            hsv = cv2.cvtColor(屏幕, cv2.COLOR_BGR2HSV)
            return bool(
                进入世界任务基类._主世界飞艇候选颜色可信(hsv, int(坐标x), int(坐标y))
                or 进入世界任务基类._红白帆颜色可信(hsv, int(坐标x), int(坐标y))
            )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return False

    def _抓取地图缩略图(self):
        try:
            屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            if not isinstance(屏幕, np.ndarray) or 屏幕.ndim < 2 or 屏幕.size == 0:
                return None
            图像 = 屏幕
            if 图像.shape[1] != 800 or 图像.shape[0] != 600:
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            区域 = 图像[120:520, 120:680]
            if 区域.ndim == 3:
                区域 = cv2.cvtColor(区域, cv2.COLOR_BGR2GRAY)
            return cv2.resize(区域, (70, 50), interpolation=cv2.INTER_AREA).astype(np.int16)
        except Exception:
            记录当前异常()
            return None

    def _地图缩略图无位移(self, 缩略前, 缩略后) -> bool:
        if 缩略前 is None or 缩略后 is None:
            return False
        if getattr(缩略前, "shape", None) != getattr(缩略后, "shape", None):
            return False
        try:
            差值 = float(np.mean(np.abs(缩略后 - 缩略前)))
            return 差值 < float(self.地图无位移阈值)
        except Exception:
            记录当前异常()
            return False

    def _确认处于夜世界一阶段(self) -> bool:
        """若当前处于夜世界二阶段（奥仔前哨），尝试安全切回一阶段；失败则跳过不在二阶段空拖。"""
        try:
            op = getattr(self.上下文, "op", None)
            if op is None or not callable(getattr(op, "获取屏幕图像cv", None)):
                return True
            屏幕 = op.获取屏幕图像cv(0, 0, 800, 600)
            if not isinstance(屏幕, np.ndarray) or 屏幕.ndim != 3 or 屏幕.size == 0:
                return True
            from 任务流程.世界跳转.到主世界任务 import 到主世界任务

            绿草, 山洞岩 = 到主世界任务._计算夜世界地形占比(屏幕)
            是二阶段 = (
                山洞岩 >= 到主世界任务.夜世界二阶段山洞岩最低占比
                and 绿草 <= 到主世界任务.夜世界二阶段绿草最高占比
                and 山洞岩 >= 绿草 * 到主世界任务.夜世界二阶段岩草最小倍数
            )
            if not 是二阶段:
                return True
            self.上下文.置脚本状态(
                f"收集圣水车前置检测到夜世界二阶段（绿草={绿草:.2f}, 山洞岩={山洞岩:.2f}），"
                "尝试安全切回一阶段后再搜索圣水车"
            )
            切回结果 = self._尝试切回夜世界一阶段()
            if 切回结果 == "成功":
                self.上下文.置脚本状态("已从夜世界二阶段安全切回一阶段，继续搜索圣水车")
                return True
            if 切回结果 == "中止":
                self.上下文.置脚本状态(
                    "当前处于夜世界二阶段且切回一阶段已安全中止（命中危险词/宝石护栏/停止事件），"
                    "立即结束本轮圣水车收集",
                    级别="警告",
                )
                return False
            self._本轮未发现可收集圣水车 = True
            self.上下文.置脚本状态(
                f"当前处于夜世界二阶段且切回一阶段未成功（{切回结果}），"
                "本轮跳过圣水车收集，不在二阶段空拖",
                级别="警告",
            )
            return False
        except Exception as 异常:
            self._本轮未发现可收集圣水车 = True
            self.上下文.置脚本状态(
                f"圣水车一阶段前置检查异常，跳过本轮收集：{异常}",
                级别="警告",
            )
            return False

    def _尝试切回夜世界一阶段(self) -> str:
        """复用 到主世界任务 的安全建造菜单导航切回夜世界一阶段。"""
        try:
            from 任务流程.世界跳转.到主世界任务 import 到主世界任务

            导航 = 到主世界任务(self.上下文)
            return str(导航._通过建造菜单切回夜世界一阶段(self.上下文) or "失败")
        except Exception:
            记录当前异常()
            return "失败"

    def _查找海岸船锚点(self):
        """在已确认的夜世界地图区寻找船，只返回安全的海岸锚点。

        旧实现对整张画面调用 ``是否出现图片``。船模板很小，资源栏和
        建筑纹理也能得到相似分数，且船移动到顶部时会被 UI 遮挡。这里
        限制到游戏地图区（对齐 ``到主世界任务`` 顶部 y=0..590 扫描范围，
        避免拉远后贴顶边的真船帆 y=6..80 被裁掉），再用最佳模板分数、
        几何范围（x>=180, y>=6）、HUD/危险区排除和红白船体/帆颜色证据
        共同确认；返回的船坐标只用于推导船旁圣水车位置，绝不把船本身
        当作收集按钮。
        """
        try:
            from 模块.画面几何 import 点在主页HUD内

            屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            if not isinstance(屏幕, np.ndarray) or 屏幕.ndim < 2 or not 屏幕.size:
                return False, (0, 0), 0.0
            高, 宽 = 屏幕.shape[:2]
            左, 上 = max(0, int(宽 * 0.10)), 0
            右, 下 = min(宽, int(宽 * 0.95)), min(高, int(高 * 0.98))
            区域 = 屏幕[上:下, 左:右]
            最佳匹配 = getattr(self.模板识别, "执行最佳匹配", None)
            if not callable(最佳匹配) or 区域.size == 0:
                return False, (0, 0), 0.0
            分数, 中心, _ = 最佳匹配(区域, self.船模板路径)
            分数 = float(分数)
            全局x = int(round(float(中心[0]))) + 左
            全局y = int(round(float(中心[1]))) + 上

            def _有效船锚点(
                匹配分: float, 坐标x: int, 坐标y: int, *, 静默拒绝: bool = False
            ) -> bool:
                if not (
                    匹配分 >= 0.78
                    and self.船锚点最小横坐标 <= 坐标x <= 730
                    and self.船锚点最小纵坐标 <= 坐标y <= 560
                ):
                    return False
                if 点在主页HUD内(坐标x, 坐标y, 边距=0) or self.是否在危险区域内(坐标x, 坐标y):
                    return False
                if not self._船锚颜色可信(屏幕, 坐标x, 坐标y):
                    if not 静默拒绝:
                        self.上下文.置脚本状态(
                            f"海岸船锚候选{坐标x},{坐标y}（分数{匹配分:.2f}）缺少红白船体颜色证据，拒绝作为锚点"
                        )
                    return False
                return True

            if _有效船锚点(分数, 全局x, 全局y):
                return True, (全局x, 全局y), 分数

            多尺度匹配 = getattr(self.模板识别, "执行多尺度最佳匹配", None)
            if callable(多尺度匹配):
                try:
                    多尺度结果 = 多尺度匹配(
                        区域,
                        self.船模板路径,
                        尺度列表=self.船锚点缩放尺度,
                        包含原尺度=False,
                    )
                    if isinstance(多尺度结果, (tuple, list)) and len(多尺度结果) >= 2:
                        多尺度分 = float(多尺度结果[0])
                        多尺度中心 = 多尺度结果[1]
                        备选x = int(round(float(多尺度中心[0]))) + 左
                        备选y = int(round(float(多尺度中心[1]))) + 上
                        if _有效船锚点(多尺度分, 备选x, 备选y):
                            return True, (备选x, 备选y), 多尺度分
                except (AttributeError, TypeError, ValueError, IndexError, cv2.error):
                    pass

            # 逐模板、逐尺度回退：防止岩石/岸线等无红白船色纹理在全局 max 中
            # 压过拉远视角下的真实红白木船（与 进入世界基类._多尺度入口匹配 对齐）。
            加载模板 = getattr(self.模板识别, "_安全加载模板", None)
            if callable(加载模板):
                路径列表 = (
                    self.船模板路径.split("|")
                    if isinstance(self.船模板路径, str)
                    else list(self.船模板路径)
                )
                最佳有效 = None
                for 路径 in 路径列表:
                    模板 = 加载模板(str(路径).strip())
                    if 模板 is None or not isinstance(模板, np.ndarray) or 模板.size == 0:
                        continue
                    模板高, 模板宽 = 模板.shape[:2]
                    for 比例 in self.船锚点多尺度比例:
                        宽缩 = max(5, int(round(模板宽 * 比例)))
                        高缩 = max(5, int(round(模板高 * 比例)))
                        if 宽缩 >= 区域.shape[1] or 高缩 >= 区域.shape[0]:
                            continue
                        插值 = cv2.INTER_AREA if 比例 < 1.0 else cv2.INTER_CUBIC
                        缩放模板 = cv2.resize(模板, (宽缩, 高缩), interpolation=插值)
                        匹配图 = cv2.matchTemplate(区域, 缩放模板, cv2.TM_CCOEFF_NORMED)
                        _, 候选分, _, 位置 = cv2.minMaxLoc(匹配图)
                        候选分 = float(候选分)
                        if 候选分 < 0.78:
                            continue
                        候选x = 左 + int(位置[0]) + 宽缩 // 2
                        候选y = 上 + int(位置[1]) + 高缩 // 2
                        if _有效船锚点(候选分, 候选x, 候选y, 静默拒绝=True):
                            if 最佳有效 is None or 候选分 > 最佳有效[0]:
                                最佳有效 = (候选分, 候选x, 候选y)
                if 最佳有效 is not None:
                    return True, (最佳有效[1], 最佳有效[2]), 最佳有效[0]
            return False, (0, 0), 分数
        except (AttributeError, TypeError, ValueError, cv2.error):
            return False, (0, 0), 0.0

    def _查找圣水车模板(self):
        """在地图区查找“圣水车+可收集气泡”，返回可点击车体坐标。

        原尺度优先；未达阈值时再按有限缩放尺度回退（阈值保持 0.78）。
        命中中心或点击点落在主页 HUD（资源栏、商店、战斗/建造入口等）
        或危险区域内一律拒绝。
        """
        try:
            from 模块.画面几何 import 点在主页HUD内, 区域与主页HUD重叠

            屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            if not isinstance(屏幕, np.ndarray) or 屏幕.ndim < 3 or not 屏幕.size:
                return False, (0, 0), 0.0
            # 原尺度优先；原尺度未达阈值才按有限缩放尺度回退，阈值不变。
            匹配 = getattr(self.模板识别, "执行原尺度优先匹配", None)
            if not callable(匹配):
                return False, (0, 0), 0.0
            try:
                命中, 分数, 中心, _, 尺度, 命中框 = 匹配(
                    屏幕,
                    self.圣水车模板路径,
                    self.圣水车模板最低分数,
                    尺度列表=self.圣水车缩放尺度,
                )
            except TypeError:
                命中, 分数, 中心, _, 尺度, 命中框 = 匹配(
                    屏幕, self.圣水车模板路径, self.圣水车模板最低分数
                )
            分数 = float(分数)
            if not 命中 or 命中框 is None:
                return False, (0, 0), 分数
            try:
                sx, sy = float(尺度[0]), float(尺度[1])
            except (TypeError, ValueError, IndexError):
                sx, sy = 1.0, 1.0
            中心x, 中心y = int(中心[0]), int(中心[1])
            点击x = max(12, min(788, 中心x + int(round(self.圣水车点击偏移[0] * sx))))
            点击y = max(12, min(588, 中心y + int(round(self.圣水车点击偏移[1] * sy))))
            if (
                区域与主页HUD重叠(命中框)
                or 点在主页HUD内(点击x, 点击y)
                or self.是否在危险区域内(点击x, 点击y)
            ):
                self.上下文.置脚本状态(
                    f"圣水车候选{点击x},{点击y}与 HUD 或危险区域重叠，禁止点击，改为拖动地图"
                )
                return False, (0, 0), 分数
            return True, (点击x, 点击y), 分数
        except (AttributeError, TypeError, ValueError, cv2.error):
            return False, (0, 0), 0.0

    def _保活心跳(self, 说明: str) -> None:
        保活 = getattr(self.上下文, "保活心跳", None)
        if callable(保活):
            保活(说明)

    def _边缘拖动(self, 路径: 滑动配置) -> bool:
        """沿地图边缘做一次直线拖动；完成后复核夜世界与误开详情。"""
        try:
            鼠标 = self.上下文.鼠标
            起x, 起y = 路径.起点
            终x, 终y = 路径.终点
            步数 = 24
            self._保活心跳("圣水车边缘拖动准备")
            鼠标.移动到(起x, 起y)
            鼠标.左键按下()
            for 序号 in range(1, 步数 + 1):
                self._保活心跳(f"圣水车边缘拖动({序号}/{步数})")
                比例 = 序号 / 步数
                鼠标.移动到(
                    int(round(起x + (终x - 起x) * 比例)),
                    int(round(起y + (终y - 起y) * 比例)),
                )
                self.上下文.脚本延时(16)
            鼠标.左键抬起()
            self._保活心跳("圣水车边缘拖动后页面复核")
        except Exception as 异常:
            self.上下文.置脚本状态(f"圣水车边缘拖动失败，停止搜索：{异常}", 级别="警告")
            return False
        self.上下文.脚本延时(700)
        关闭意外详情 = getattr(self.上下文, "关闭意外英雄升级详情弹窗", None)
        if callable(关闭意外详情):
            try:
                if 关闭意外详情():
                    self.上下文.置脚本状态("拖动误开详情已安全关闭，停止本轮圣水车搜索")
                    return False
            except Exception:
                记录当前异常()
                return False
            if getattr(self.上下文, "_意外英雄详情已检测", False):
                return False
        if not self._夜世界仍在前台():
            self.上下文.置脚本状态(
                "圣水车拖动后未确认仍在夜世界，停止搜索", 级别="警告"
            )
            return False
        return True

    def _夜世界仍在前台(self) -> bool:
        """在每个候选点击边界确认仍处于夜世界。"""
        try:
            屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            结果 = self._世界识别器.识别(屏幕)
            if 结果.当前世界 == "夜世界":
                return True
            self.上下文.置脚本状态(
                f"圣水车流程页面复核失败：当前={结果.当前世界 or '未知'}；禁止继续点击"
            )
            return False
        except (AttributeError, TypeError, ValueError, cv2.error) as 异常:
            self.上下文.置脚本状态(f"圣水车流程页面复核异常，禁止继续点击：{异常}")
            return False

    def _获取旁建筑遮挡偏移集合(self) -> set[tuple[int, int]]:
        集合 = getattr(self.上下文, "_圣水车旁建筑遮挡偏移", None)
        if not isinstance(集合, set):
            集合 = set()
            try:
                self.上下文._圣水车旁建筑遮挡偏移 = 集合
            except Exception:
                记录当前异常()
        return 集合

    def _记录旁建筑遮挡偏移(self, dx: int, dy: int) -> None:
        self._获取旁建筑遮挡偏移集合().add((int(dx), int(dy)))

    @staticmethod
    def _评估圣水车候选视觉分(屏幕, 候选x: int, 候选y: int) -> float:
        """评估候选点 28×28 邻域的紫色水车特征，优先避开无紫色特征的旁建筑。"""
        if not isinstance(屏幕, np.ndarray) or 屏幕.ndim != 3 or 屏幕.size == 0:
            return 0.0
        高, 宽 = 屏幕.shape[:2]
        左 = max(0, int(候选x) - 14)
        右 = min(宽, int(候选x) + 14)
        上 = max(0, int(候选y) - 14)
        下 = min(高, int(候选y) + 14)
        邻域 = 屏幕[上:下, 左:右]
        if 邻域.size == 0:
            return 0.0
        try:
            hsv = cv2.cvtColor(邻域, cv2.COLOR_BGR2HSV)
            紫色 = (
                (hsv[:, :, 0] >= 125)
                & (hsv[:, :, 0] <= 175)
                & (hsv[:, :, 1] >= 75)
                & (hsv[:, :, 2] >= 65)
            )
            草地 = (
                (hsv[:, :, 0] >= 35)
                & (hsv[:, :, 0] <= 90)
                & (hsv[:, :, 1] >= 40)
                & (hsv[:, :, 2] >= 40)
            )
            紫色占比 = float(紫色.mean())
            草地占比 = float(草地.mean())
            return round(紫色占比 * 3.0 + 草地占比 * 0.5, 4)
        except Exception:
            记录当前异常()
            return 0.0

    def _生成圣水车候选点(self, 船x: int, 船y: int):
        """返回按安全顺序排列的圣水车点击点。

        旧实现只尝试一个偏移，而且只识别简体标题。当前 MuMu 实机的
        圣水车面板标题是“聖水車”，并且已确认船模板偏移1可以打开面板。
        现在只尝试船锚点附近的安全车位，跳过本会话已证实被旁建筑遮挡的
        相对偏移，并结合局部紫色水车/草地视觉特征排序；动态紫色气泡仅作
        搜索提示，不加入点击队列，避免把建筑气泡或世界切换船误当成收集入口。
        """
        遮挡偏移 = self._获取旁建筑遮挡偏移集合()
        屏幕 = None
        try:
            op = getattr(self.上下文, "op", None)
            if op is not None and callable(getattr(op, "获取屏幕图像cv", None)):
                屏幕 = op.获取屏幕图像cv(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            屏幕 = None

        候选: list[tuple[int, int, str]] = []
        # rc185：已确认红白海岸船锚后，优先在船体西南象限（避开木栈道与海水）定位
        # 位于绿草岸边的紫色圣水车/气泡；避免高倍率缩放下固定近偏移误点木栈道切回主世界。
        西南紫车 = self._定位船西南紫水车(屏幕, 船x, 船y)
        for 车x, 车y in 西南紫车:
            候选.append((车x, 车y, "船锚西南紫水车定位"))

        # 实机验证过的船模板相对位置保留兼容：
        # 新版 16:9 拉远视角下实测车体相对船锚点集中在 (-132,+34) 与
        # (-144,+28)，同时保留旧 4:3/MuMu 偏移 (-118,+46) 与 (-104,+58)。
        for dx, dy, 来源 in (
            (-132, 34, "船模板兼容偏移1"),
            (-144, 28, "船模板兼容偏移2"),
            (-118, 46, "船模板兼容偏移3"),
            (-104, 58, "船模板兼容偏移4"),
        ):
            if any(((dx - 禁dx) ** 2 + (dy - 禁dy) ** 2) ** 0.5 <= 16.0 for 禁dx, 禁dy in 遮挡偏移):
                continue
            候选.append((船x + dx, 船y + dy, 来源))

        已有 = set()
        安全候选 = []
        for 序, (候选x, 候选y, 来源) in enumerate(候选):
            候选x = max(12, min(788, int(候选x)))
            候选y = max(12, min(588, int(候选y)))
            关键 = (round(候选x / 8), round(候选y / 8))
            if 关键 in 已有:
                continue
            已有.add(关键)
            视觉分 = self._评估圣水车候选视觉分(屏幕, 候选x, 候选y)
            优先权 = 1 if 来源 == "船锚西南紫水车定位" else 0
            安全候选.append((优先权, 视觉分, 序, 候选x, 候选y, 来源))
        if any(项[0] > 0 or 项[1] > 0.05 for 项 in 安全候选):
            安全候选.sort(key=lambda 项: (-项[0], -项[1], 项[2]))
        return [(项[3], 项[4], 项[5]) for 项 in 安全候选]

    def _定位船西南紫水车(
        self, 屏幕, 船x: int, 船y: int, *, 允许HUD内: bool = False
    ) -> list[tuple[int, int]]:
        """在已确认红白船锚的西南岸边象限定位绿草旁的紫色圣水车/气泡。"""
        if not isinstance(屏幕, np.ndarray) or 屏幕.ndim != 3 or 屏幕.size == 0:
            return []
        try:
            from 模块.画面几何 import 点在主页HUD内

            高, 宽 = 屏幕.shape[:2]
            x左 = max(0, int(船x) - 340)
            x右 = min(宽, max(x左 + 1, int(船x) - 90))
            y上 = max(0, int(船y) + 10)
            y下 = min(高, max(y上 + 1, int(船y) + 330))
            区域 = 屏幕[y上:y下, x左:x右]
            if 区域.size == 0:
                return []
            hsv = cv2.cvtColor(区域, cv2.COLOR_BGR2HSV)
            紫色 = cv2.inRange(
                hsv,
                np.array((125, 80, 65), dtype=np.uint8),
                np.array((175, 255, 255), dtype=np.uint8),
            )
            紫色 = cv2.morphologyEx(
                紫色,
                cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)),
            )
            数量, _, 统计, 重心 = cv2.connectedComponentsWithStats(紫色, 8)
            结果: list[tuple[float, int, int]] = []
            for 索引 in range(1, 数量):
                _, _, 方宽, 方高, 面积 = [int(v) for v in 统计[索引]]
                if 面积 < 45 or 方宽 < 6 or 方高 < 6 or 方宽 > 90 or 方高 > 90:
                    continue
                gx = int(round(重心[索引][0])) + x左
                gy = int(round(重心[索引][1])) + y上
                # 气泡下方约 22px 为车体；同时核验 48x48 邻域存在绿草岸线（排除纯水面/栈道）
                车x = max(12, min(宽 - 12, gx))
                车y = max(12, min(高 - 12, gy + 22))
                邻左, 邻右 = max(0, 车x - 28), min(宽, 车x + 28)
                邻上, 邻下 = max(0, 车y - 28), min(高, 车y + 28)
                邻域 = 屏幕[邻上:邻下, 邻左:邻右]
                if 邻域.size == 0:
                    continue
                邻hsv = cv2.cvtColor(邻域, cv2.COLOR_BGR2HSV)
                草地占比 = float(
                    (
                        (邻hsv[:, :, 0] >= 35)
                        & (邻hsv[:, :, 0] <= 92)
                        & (邻hsv[:, :, 1] >= 40)
                        & (邻hsv[:, :, 2] >= 35)
                    ).mean()
                )
                if 草地占比 < 0.08:
                    continue
                if not 允许HUD内 and (点在主页HUD内(车x, 车y) or self.是否在危险区域内(车x, 车y)):
                    continue
                结果.append((float(面积) * (1.0 + 草地占比), 车x, 车y))
            结果.sort(reverse=True)
            return [(x, y) for _, x, y in 结果[:2]]
        except Exception:
            记录当前异常()
            return []

    def _生成动态紫色候选点(self):
        """只扫描当前画面的紫色资源气泡，不依赖旧船模板。"""
        try:
            屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            if not isinstance(屏幕, np.ndarray) or 屏幕.ndim < 2 or not 屏幕.size:
                return []
            高, 宽 = 屏幕.shape[:2]
            x左, x右 = max(0, int(宽 * 0.09)), min(宽, int(宽 * 0.91))
            y上, y下 = max(0, int(高 * 0.25)), min(高, int(高 * 0.90))
            地图 = 屏幕[y上:y下, x左:x右]
            if not 地图.size:
                return []
            hsv = cv2.cvtColor(地图, cv2.COLOR_BGR2HSV)
            遮罩 = cv2.inRange(
                hsv,
                np.array((125, 80, 70), dtype=np.uint8),
                np.array((175, 255, 255), dtype=np.uint8),
            )
            遮罩 = cv2.morphologyEx(
                遮罩,
                cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)),
            )
            数量, _, 统计, 重心 = cv2.connectedComponentsWithStats(遮罩, 8)
            气泡 = []
            最小面积 = max(120, int(宽 * 高 * 0.00018))
            for 索引 in range(1, 数量):
                _, _, 方宽, 方高, 面积 = [int(v) for v in 统计[索引]]
                if 面积 < 最小面积:
                    continue
                if 方宽 < 8 or 方高 < 8 or 方宽 > 宽 * 0.16 or 方高 > 高 * 0.16:
                    continue
                if not 0.35 <= 方宽 / max(1, 方高) <= 2.8:
                    continue
                中心x, 中心y = 重心[索引]
                气泡.append((int(面积), int(round(中心x + x左)), int(round(中心y + y上))))
            已有 = set()
            安全候选 = []
            for _, 气泡x, 气泡y in sorted(气泡, reverse=True)[:4]:
                气泡x = max(12, min(788, int(气泡x)))
                气泡y = max(12, min(588, int(气泡y)))
                关键 = (round(气泡x / 8), round(气泡y / 8))
                if 关键 in 已有:
                    continue
                已有.add(关键)
                安全候选.append((气泡x, 气泡y, "动态紫色资源气泡"))
            return 安全候选
        except (AttributeError, TypeError, ValueError, cv2.error) as 异常:
            self.上下文.置脚本状态(f"圣水气泡扫描失败，跳过动态候选：{异常}")
            return []

    def _关闭候选详情面板(self) -> bool:
        """关闭候选点击误打开的游戏内详情面板，不触碰宝石/商店。"""
        try:
            屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            关闭点 = self._检测详情面板关闭点(屏幕)
            if 关闭点 is None:
                return False
            self.上下文.置脚本状态(
                f"候选点打开了非圣水车面板，安全点击右上角关闭：{关闭点[0]},{关闭点[1]}"
            )
            点击安全 = getattr(self.上下文, "点击已确认安全按钮", None)
            if callable(点击安全):
                成功 = 点击安全(*关闭点, 延时=350)
            else:
                成功 = self.上下文.点击(*关闭点, 延时=350, 是否精确点击=True)
            if 成功 is False:
                self._输入已拒绝 = True
                self.上下文.置脚本状态("候选详情面板关闭被拒绝，停止剩余候选点击")
                return False
            # 等待关闭动画完成并确认右上角关闭 X 消失，避免下一候选点在弹窗
            # 尚未收起时点击导致护栏拒绝并触发连续安全待命。
            for _ in range(3):
                复核屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                if self._检测详情面板关闭点(复核屏幕) is None:
                    return True
                self.上下文.脚本延时(300)
            # 弹窗仍未消失时不再继续把候选点击打到弹窗上。
            self._输入已拒绝 = True
            self.上下文.置脚本状态(
                "候选详情面板点击关闭后仍可见，停止剩余候选点击以避免误触弹窗",
                级别="警告",
            )
            return False
        except (AttributeError, TypeError, ValueError, cv2.error) as 异常:
            self.上下文.置脚本状态(f"详情面板关闭预检失败，停止候选尝试：{异常}")
            return False

    @staticmethod
    def _检测详情面板关闭点(屏幕) -> tuple[int, int] | None:
        """识别游戏内右上角红色 X，排除夜世界主页的常驻控件。"""
        if not isinstance(屏幕, np.ndarray) or 屏幕.ndim < 3:
            return None
        高, 宽 = 屏幕.shape[:2]
        if 高 < 100 or 宽 < 240:
            return None
        hsv = cv2.cvtColor(屏幕, cv2.COLOR_BGR2HSV)
        x左, x右 = int(宽 * 0.76), int(宽 * 0.98)
        y下 = int(高 * 0.18)
        区域 = hsv[:y下, x左:x右]
        红色 = cv2.inRange(
            区域,
            np.array((0, 105, 105), dtype=np.uint8),
            np.array((15, 255, 255), dtype=np.uint8),
        )
        红色 |= cv2.inRange(
            区域,
            np.array((165, 105, 105), dtype=np.uint8),
            np.array((180, 255, 255), dtype=np.uint8),
        )
        红色 = cv2.morphologyEx(
            红色, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        )
        数量, _, 统计, 重心 = cv2.connectedComponentsWithStats(红色, 8)
        候选 = []
        for 索引 in range(1, 数量):
            _, _, 方宽, 方高, 面积 = [int(v) for v in 统计[索引]]
            中心x, 中心y = 重心[索引]
            中心x += x左
            if (
                面积 >= max(120, int(宽 * 高 * 0.00025))
                # 使用整数下限，避免 800*0.035 的浮点舍入把 28 像素
                # 的真实关闭按钮误判为 27.999...
                and 方宽 >= max(12, int(宽 * 0.035))
                and 方高 >= max(12, int(高 * 0.035))
                and 0.55 <= 方宽 / max(1, 方高) <= 1.8
                and 中心x >= 宽 * 0.80
                # y<28 的红色像素可能来自 Android 状态栏/截图边缘，
                # 点击它会把输入送出游戏画面；详情面板关闭按钮必须完整
                # 位于游戏画布内。
                and 高 * 0.045 <= 中心y <= 高 * 0.14
            ):
                候选.append((面积, int(round(中心x)), int(round(中心y))))
        if not 候选:
            return None
        _, x, y = max(候选, key=lambda 项: 项[0])
        return x, y

    @staticmethod
    def _OCR包含圣水车危险词(*OCR结果组) -> str | None:
        from 工具包.商店安全词 import 匹配商店付费危险词
        附加危险词 = ("宝石", "寶石", "立即完成", "跳过", "跳過", "重置", "加速")
        for 结果 in OCR结果组:
            for 项 in 结果 or []:
                if not isinstance(项, (list, tuple)) or len(项) < 2:
                    continue
                文本 = str(项[1] or "")
                命中 = 匹配商店付费危险词(文本)
                if 命中:
                    return 命中
                紧凑 = 文本.replace(" ", "").replace("\n", "")
                for 词 in 附加危险词:
                    if 词 in 紧凑:
                        return 词
        return None

    def _页面识别器高置信确认空圣水车(self) -> bool:
        """只读复核页面识别器是否以 >=0.95 高置信度确认空圣水车弹窗结构。"""
        获取识别器 = getattr(self.上下文, "_获取点击页面识别器", None)
        if not callable(获取识别器):
            return False
        try:
            屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            页面结果 = 获取识别器().识别(屏幕, 战斗中=False)
        except Exception:
            记录当前异常()
            return False
        if 页面结果 is None:
            return False
        页面 = str(getattr(页面结果, "页面", "") or "")
        世界 = str(getattr(页面结果, "世界", "") or "")
        try:
            可信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            可信度 = 0.0
        依据 = str(getattr(页面结果, "依据", "") or "")
        return (
            页面 == "圣水车弹窗"
            and 世界 == "夜世界"
            and 可信度 >= 0.95
            and "灰色禁用收集按钮（空车）" in 依据
            and "右上角红色关闭X" in 依据
        )

    def 尝试收集圣水(self):
        识别结果 = self.执行OCR识别((328, 92, 489, 131))
        if not self._是否圣水车标题(识别结果):
            识别结果 = self.执行OCR识别((220, 55, 580, 190))
        if not self._是否圣水车标题(识别结果):
            return False

        # 页面几何已确认灰色禁用按钮后，优先由 OCR 确认空车文案；
        # 若 OCR 漏识文案但页面识别器以 >=0.95 高置信度确认空圣水车结构且无任何
        # 商店/宝石/购买危险词，则同样只点安全关闭 X 并按空车完成，绝不计作旁建筑。
        获取识别器 = getattr(self.上下文, "_获取点击页面识别器", None)
        按钮状态 = self._圣水车弹窗按钮定位()
        if callable(获取识别器) and 按钮状态 is None:
            self.上下文.置脚本状态(
                "圣水车弹窗几何未确认，停止点击收集或其它按钮",
                级别="警告",
            )
            return False
        if 按钮状态 and 按钮状态.get("空车"):
            空车文字 = self.执行OCR识别((220, 150, 580, 390))
            危险词 = self._OCR包含圣水车危险词(识别结果, 空车文字)
            if 危险词 is not None:
                self.上下文.置脚本状态(
                    f"[安全拦截] 圣水车空车复核命中危险词『{危险词}』，停止点击任何按钮",
                    级别="警告",
                )
                return False
            self._本次候选命中圣水车弹窗 = True
            文案确认 = self._是否圣水车为空文案(空车文字)
            if not 文案确认 and not self._页面识别器高置信确认空圣水车():
                self.上下文.置脚本状态(
                    "圣水车空车结构已命中但文案与高置信结构均未确认，停止点击收集或其它按钮",
                    级别="警告",
                )
                return False
            if 文案确认:
                self.上下文.置脚本状态("已确认圣水车为空，不点击灰色收集按钮")
            else:
                self.上下文.置脚本状态(
                    "页面识别器高置信度确认圣水车空车结构且无危险词，不点击灰色收集按钮并安全关闭"
                )
            self._本轮圣水车为空 = True
            if not self._关闭圣水车面板并确认主页(空车=True):
                return False
            self.上下文._空车复查时间 = time.monotonic()+600
            self.收集圣水连续出错次数 = 0
            return True

        # 面板标题已经确认后才允许找“收集”按钮；按钮中心优先取 OCR
        # 文本框，窗口比例或语言变化时仍使用参考画布坐标作为安全兜底。
        按钮OCR = self.执行OCR识别((420, 390, 680, 560))
        收集点 = self._查找OCR文本中心(按钮OCR, ("收集",), 最小y=350)
        # 页面识别器给出的绿色收集按钮框是输入护栏放行的唯一区域；
        # OCR 点落在框外（或 OCR 未命中）时改用按钮框中心。
        按钮框 = 按钮状态.get("收集") if 按钮状态 else None
        if 按钮状态 is not None and 按钮框 is None:
            self.上下文.置脚本状态(
                "圣水车页面未确认可用的绿色收集按钮，停止点击",
                级别="警告",
            )
            return False
        if 按钮框 is not None:
            左, 上, 右, 下 = 按钮框
            if 收集点 is None or not (左 <= 收集点[0] <= 右 and 上 <= 收集点[1] <= 下):
                收集点 = ((左 + 右) // 2, (上 + 下) // 2)
        if 收集点 is None:
            收集点 = (588, 507)
        if self.上下文.点击(*收集点) is False:
            self._输入已拒绝 = True
            self.上下文.置脚本状态(
                "圣水车收集按钮点击被安全输入层拒绝，停止本次收集",
                级别="警告",
            )
            return False
        # 收集已点下：此后无论关闭结果如何都不能再去点其它候选点。
        self._收集已点击 = True
        self.上下文.脚本延时(1000)

        if not self._关闭圣水车面板并确认主页():
            return False
        self.收集圣水连续出错次数 = 0
        return True

    @staticmethod
    def _是否圣水车为空文案(识别结果) -> bool:
        """确认圣水车面板显示“暂无新的防御奖励”空车状态。"""
        文本 = "".join(
            str(项[1])
            for 项 in 识别结果 or []
            if isinstance(项, (list, tuple)) and len(项) > 1
        )
        文本 = "".join(
            字 for 字 in 文本.replace(" ", "").replace("\n", "")
            if 字 not in "，。！？、:：;；."
        )
        # RapidOCR 在这张繁体实拍上的结果为“暂無新的防”，允许“暂/暫”
        # 与“无/無”混排，但要求读到完整的“新的防”前缀。
        return any(前缀 in 文本 for 前缀 in (
            "暂无新的防", "暂無新的防", "暫无新的防", "暫無新的防",
        ))

    def _圣水车弹窗按钮定位(self):
        """取得圣水车弹窗按钮状态并换算为 800×600 逻辑画布。"""
        try:
            获取识别器 = getattr(self.上下文, "_获取点击页面识别器", None)
            if not callable(获取识别器):
                return None
            屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            按钮 = 获取识别器().定位圣水车弹窗按钮(屏幕)
            if not 按钮:
                return None
            高, 宽 = 屏幕.shape[:2]
            转换后 = dict(按钮)
            for 名称 in ("收集", "关闭"):
                框 = 按钮.get(名称)
                if 框 is None:
                    continue
                左, 上, 右, 下 = 框
                转换后[名称] = (
                    int(左 * 800 / 宽), int(上 * 600 / 高),
                    int(右 * 800 / 宽), int(下 * 600 / 高),
                )
            return 转换后
        except Exception:
            记录当前异常()
            return None

    def _圣水车收集按钮框(self):
        """用页面识别器在当前帧定位收集按钮框（800×600 逻辑坐标）。"""
        按钮 = self._圣水车弹窗按钮定位()
        return 按钮.get("收集") if 按钮 else None

    def _关闭圣水车面板并确认主页(self, *, 空车: bool = False, 未确认: bool = False) -> bool:
        """收集后关闭圣水车面板（若仍在）并确认回到夜世界主页。

        只在页面识别器仍确认圣水车弹窗时点击其右上角 X；最多三轮，
        每轮重新截图。其它弹窗、未知页均停止，不借用通用红色 X。
        """
        获取识别器 = getattr(self.上下文, "_获取点击页面识别器", None)
        if not callable(获取识别器):
            self._输入已拒绝 = True
            self.上下文.置脚本状态("圣水车关闭后缺少页面识别器，停止后续输入", 级别="警告")
            return False
        for 轮次 in range(3):
            self._保活心跳(f"关闭圣水车面板并复核主页({轮次 + 1}/3)")
            try:
                try:
                    屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    屏幕 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                识别器 = 获取识别器()
                页面 = 识别器.识别(屏幕, 战斗中=False)
            except Exception as 异常:
                self._输入已拒绝 = True
                self.上下文.置脚本状态(
                    f"圣水车关闭后页面复核失败，停止后续输入：{异常}", 级别="警告"
                )
                return False
            当前页 = getattr(页面, "页面", "")
            if 当前页 == "夜世界主页":
                if 未确认:
                    self.上下文.置脚本状态("未确认的圣水车弹窗已关闭，已确认回到夜世界主页")
                elif 空车:
                    self.上下文.置脚本状态("圣水车为空，已确认回到夜世界主页")
                else:
                    self.上下文.置脚本状态("圣水车已收集，已确认回到夜世界主页")
                return True
            if 当前页 in {"主世界主页", "未知", ""} and 轮次 < 2:
                # 2026-12-12 实机：点完关闭 X 的过渡帧被认成主世界主页，0.4 秒后
                # 就是夜世界主页。这里不发任何输入，只重新截图复核。
                self.上下文.脚本延时(400)
                continue
            if 当前页 != "圣水车弹窗":
                self._输入已拒绝 = True
                self.上下文.置脚本状态(
                    f"圣水车收集后当前页面为{当前页 or '未知'}，不点击其它弹窗；停止后续输入",
                    级别="警告",
                )
                return False
            try:
                按钮 = 识别器.定位圣水车弹窗按钮(屏幕)
                关闭框 = 按钮.get("关闭") if 按钮 else None
                if 关闭框 is None:
                    self._输入已拒绝 = True
                    self.上下文.置脚本状态(
                        "圣水车弹窗关闭按钮无法在当前帧定位，停止后续输入",
                        级别="警告",
                    )
                    return False
                高, 宽 = 屏幕.shape[:2]
                左, 上, 右, 下 = 关闭框
                关闭点 = (
                    int(round((左 + 右) / 2 * 800.0 / 宽)),
                    int(round((上 + 下) / 2 * 600.0 / 高)),
                )
            except Exception as 异常:
                self._输入已拒绝 = True
                self.上下文.置脚本状态(
                    f"圣水车关闭按钮定位失败，停止后续输入：{异常}", 级别="警告"
                )
                return False
            self.上下文.置脚本状态(
                f"安全点击已确认圣水车弹窗关闭X：{关闭点[0]},{关闭点[1]}"
            )
            点击安全 = getattr(self.上下文, "点击已确认安全按钮", None)
            if callable(点击安全):
                关闭成功 = 点击安全(*关闭点, 延时=180)
            else:
                关闭成功 = self.上下文.点击(
                    *关闭点, 延时=180, 是否精确点击=True
                )
            if 关闭成功 is False:
                self._输入已拒绝 = True
                self.上下文.置脚本状态(
                    "圣水车面板关闭点击被安全输入层拒绝，保留当前面板",
                    级别="警告",
                )
                return False
            self.上下文.脚本延时(500)
        self.上下文.置脚本状态(
            (
                "圣水车弹窗关闭后未确认回到夜世界主页，停止后续点击"
                if 未确认 else
                "圣水车为空但关闭后未确认回到夜世界主页，停止后续点击"
                if 空车 else
                "圣水车已点击收集，但关闭面板后未确认回到夜世界主页，停止后续点击"
            ),
            级别="警告",
        )
        self._输入已拒绝 = True
        return False

    # 标题 OCR 低于该置信度视为“没认出”，不点击收集按钮。
    标题OCR最低置信度 = 0.60

    @staticmethod
    def _是否圣水车标题(识别结果) -> bool:
        可信结果 = []
        for 项 in 识别结果 or []:
            try:
                置信度 = float(项[2]) if len(项) > 2 else 0.0
            except (TypeError, ValueError):
                置信度 = 0.0
            if 置信度 >= 收集圣水车任务.标题OCR最低置信度:
                可信结果.append(项)
        return 收集圣水车任务._是否包含任一文本(
            可信结果, ("圣水车", "聖水車")
        )

    @staticmethod
    def _是否包含任一文本(识别结果, 目标文本) -> bool:
        for 项 in 识别结果 or []:
            if len(项) > 1:
                文本 = str(项[1]).replace(" ", "").replace("\n", "")
                if any(str(目标).replace(" ", "") in 文本 for 目标 in 目标文本):
                    return True
        return False

    @staticmethod
    def _查找OCR文本中心(识别结果, 目标文本, 最小y: int = 0):
        for 项 in 识别结果 or []:
            if len(项) < 2:
                continue
            文本 = str(项[1]).replace(" ", "").replace("\n", "")
            if not any(str(目标).replace(" ", "") in 文本 for 目标 in 目标文本):
                continue
            try:
                框 = 项[0]
                点列表 = [(float(点[0]), float(点[1])) for 点 in 框]
                if len(点列表) < 2:
                    continue
                x = int(round(sum(点[0] for 点 in 点列表) / len(点列表)))
                y = int(round(sum(点[1] for 点 in 点列表) / len(点列表)))
                if y >= 最小y:
                    return x, y
            except (TypeError, ValueError, IndexError):
                continue
        return None

    @staticmethod
    def 是否在危险区域内(x, y) -> bool:
        """检查坐标是否在宝石购买按钮区域"""
        return 744 <= x <= 794 and 225 <= y <= 274

    def _处理失败(self):
        """处理收集失败的情况"""
        self.收集圣水连续出错次数 += 1
        self.上下文.置脚本状态(f"收集失败次数: {self.收集圣水连续出错次数}/{self.MAX_连续失败次数}")
        # 检查是否超过最大失败次数
        if self.收集圣水连续出错次数 >= self.MAX_连续失败次数:
            raise RuntimeError(f"收集圣水连续失败超过{self.MAX_连续失败次数}次")

    def 是否包含文本(self, result: list, target: str) -> bool:
        for item in result:
            if len(item) > 1 and target in str(item[1]):
                return True
        return False

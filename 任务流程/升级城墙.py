from 工具包.异常记录 import 记录当前异常
from 工具包.商店安全词 import _繁简表
import random
import time
import math
import re

import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文, 基础任务
from 任务流程.建造菜单公共 import 建造菜单公共Mixin, 菜单文字
from 任务流程.更新主世界账号资源状态 import 更新家乡资源状态任务
from 数据库.任务数据库 import 玩家设置


from 模块.检测.OCR识别器 import 安全OCR引擎 as 安全OCR引擎  # noqa: F401  # 兼容旧模块导入路径
from 模块.检测.YOLO检测器 import 线程安全YOLO检测器 as 线程安全YOLO检测器  # noqa: F401  # 兼容旧模块导入路径
from 模块.检测.模板匹配器 import 模板匹配引擎 as 模板匹配引擎  # noqa: F401  # 兼容旧模块导入路径
class 资源不足错误(Exception):
    def __init__(self, 错误信息):
        super().__init__(错误信息)
        self.错误信息 = 错误信息

    def __str__(self):
        return f"发生了：{self.错误信息}"

class 城墙升级任务(建造菜单公共Mixin, 基础任务):
    """自动检测并升级城墙"""

    # 任务坐标统一使用 800×600 逻辑画布；ADB 屏幕适配器会负责映射到实际分辨率。
    墙体搜索区域 = (70, 55, 730, 540)
    # 每个候选点都做一次完整 OCR 会触发模拟器整屏截图和 ONNX 推理，
    # 24 个点在当前设备上超过 CoC 的空闲断线窗口。先快速筛选面板变化，
    # 再对疑似选中目标做 OCR，单轮限制在安全时长内。
    墙体搜索每轮最大候选数 = 12
    墙体搜索最大轮数 = 5
    墙体搜索超时秒 = 75
    墙体点击后等待毫秒 = 350
    # 批量刷墙里连续这么多轮一块都没刷成就停下这一批（2026-12-16 夜里空转 325 轮）。
    批量刷墙最多连续空转 = 3
    # 1～3 级的墙一块 1000～1 万金币，只收金币（rc391）。
    低级墙最高 = 3
    # 「升级更多」一次最多选几块（rc296）。
    加选最多块数 = 60
    墙体关键词 = ("城墙", "城牆", "围墙", "围牆", "wall", "walls")
    # 选中墙后标题“城墙（N级）”所在的横条。整块面板 OCR 时这个描边字体
    # 常被漏掉“城墙”二字（实机只读出“（18级】”），单独识别这一条就稳定。
    墙体标题区域 = (200, 355, 640, 425)
    # 右下角“建造”按钮与打开后的“建筑和英雄”列表（800×600 逻辑坐标）。
    # y 从 0 开始，纳入顶部标题栏“建筑和英雄”，避免列表项不含“升级/建筑”时误判未打开。
    建造按钮 = (747, 544)
    建造菜单区域 = (585, 0, 800, 540)
    建造菜单关闭按钮 = (786, 18)
    # 城墙在列表中按组显示，如“城牆 ×207”；其它建筑最多十来个。
    建造菜单城墙最少数量 = 15
    建造菜单最大滑动次数 = 18
    # rc183 实机 H183F：快速滑动惯性距离不稳定，按记忆预滑（不 OCR）常常滑过头，
    # 找墙组 37–87 秒，反而慢于从顶部逐屏扫描（22 秒）。默认关闭，保留开关。
    # 12/20～12/22 又量了一次：「批量刷墙提速」打开时会预滑，39 次里 25 次滑偏，平均 36 秒，
    # 不预滑 44 次平均 25 秒；rc350 起提速也不预滑了。
    启用墙组滑动记忆 = False
    建造菜单确认标题词 = ("建筑和英雄", "建築和英雄")
    建造菜单确认词 = ("升级", "升級", "建筑", "建築", "金", "圣水", "聖水", "x", "×")
    建造菜单城墙排除词 = ("城墙炮", "城牆炮", "城墙破坏者", "城牆破壞者")
    建造菜单危险词 = (
        "宝石", "寶石", "补足", "補足", "不足", "缺少", "重置",
        "购买", "購買", "立即", "礼包", "禮包", "特惠",
        "reset", "boost", "gem", "gems", "skip", "finish",
    )
    # 候选扫描时绝不点击的 HUD 区域：战斗按钮、底部工具栏、右下工人/建造。
    墙体搜索禁区 = (
        (0, 430, 130, 600),
        (160, 500, 430, 600),
        (560, 470, 800, 600),
        (680, 410, 800, 600),
    )
    墙体满级关键词 = ("已满级", "已滿級", "满级", "滿級", "最高等级", "最高等級", "maxed", "maxlevel")

    def __init__(
        self,
        上下文: 任务上下文,
        *,
        最大升级块数: int | None = None,
        忽略开关: bool = False,
    ):
        super().__init__(上下文)
        self._默认最大升级块数 = 最大升级块数
        self._默认忽略开关 = bool(忽略开关)

    @property
    def 设置(self) -> 玩家设置:
        配置 = self.数据库.获取设置()
        return 配置

    def 执行(
        self,
        *,
        最大升级块数: int | None = None,
        忽略开关: bool | None = None,
    ) -> bool:
        try:
            上下文 = self.上下文
            # 这些字段由主任务线程读取，用于在资源不足时自动切换到刷资源。
            上下文.刷墙需要资源 = False
            self._预算日志 = None
            # 资源确认后若出现建筑工人宝石提示，本轮必须安全终止，不能
            # 继续把同一批墙体记录当成可重试候选再次点击。
            上下文.刷墙安全中止 = False
            上下文.刷墙墙体记录 = []
            上下文.刷墙无空闲建筑工人 = False
            # rc272：本批每刷成一次就把对应货币的余额上限压低，资源栏读数没跟上也不会多算。
            self._余额上限 = {}
            self._最近原始余额 = {}
            默认上限 = getattr(self, "_默认最大升级块数", None)
            目标上限 = 默认上限 if 最大升级块数 is None else 最大升级块数
            if 目标上限 is not None:
                try:
                    数值上限 = int(目标上限)
                    目标上限 = None if 数值上限 <= 0 else 数值上限
                except (TypeError, ValueError):
                    目标上限 = None
            强制忽略开关 = (
                bool(getattr(self, "_默认忽略开关", False))
                if 忽略开关 is None
                else bool(忽略开关)
            )
            # 初始化配置
            if not 强制忽略开关 and not self.检查功能开启(上下文):
                return True

            上下文._本次顺手刷墙成功块数 = 0
            if 上下文.停止事件.is_set():
                return True
            # 独立刷墙任务必须先校验用户设定的起始资源阈值（资源 OCR 失败时 fail-closed）；
            # 满仓顺手刷墙模式（忽略开关=True / _顺手刷墙模式=True）已在外层校验阈值比例。
            if not 强制忽略开关 and not bool(getattr(上下文, "_顺手刷墙模式", False)):
                上下文._满仓刷墙限定资源 = None
                if not self.已够资源升级():
                    return True
            self._待复位视距 = False
            self._批内延迟复位视距 = 目标上限 is None or 目标上限 > 1
            try:
                return self._批量刷墙(上下文, 目标上限)
            finally:
                self._批内延迟复位视距 = False
                if getattr(self, "_待复位视距", False):
                    self._待复位视距 = False
                    try:
                        self._建造菜单选墙后复位视距(上下文)
                    except Exception as 异常:
                        上下文.置脚本状态(f"刷墙批次结束复位视距异常：{异常}")
        except 资源不足错误 as e:
            self._标记资源不足并返回主世界(self.上下文, str(e))
            return False
        except Exception as e:

            记录当前异常()
            self.异常处理(e)
            return False

    _待复位视距 = False
    _批内延迟复位视距 = False

    def _批量刷墙(self, 上下文, 目标上限) -> bool:
            已升级块数 = 0
            上下文._本次顺手刷墙成功块数 = 0
            上下文._本批禁用选择整行 = False
            上下文._本批禁用加选 = False
            self._本批单价 = None
            连续空转 = 0
            for _ in range(500):
                if 上下文.停止事件.is_set():
                    break
                if 目标上限 is not None and 已升级块数 >= 目标上限:
                    break
                self._本次选中块数 = 1
                self._本批剩余块数 = None if 目标上限 is None else 目标上限 - 已升级块数
                # rc183：满仓刷墙每升一块后复核金/水，已降到阈值以下就不再多花一块。
                已降到阈值以下 = getattr(上下文, "_顺手刷墙已降到阈值以下", None)
                if 已升级块数 > 0 and callable(已降到阈值以下):
                    try:
                        if 已降到阈值以下():
                            上下文.置脚本状态(
                                f"满仓刷墙：金币/圣水已降到阈值以下，本批共升级 {已升级块数} 块后停止"
                            )
                            break
                    except Exception:
                        记录当前异常()
                上下文._本批刚刚禁用选择整行 = False
                if not self.刷一次墙():
                    if getattr(上下文, "_本批刚刚禁用选择整行", False) and not getattr(上下文, "页面恢复失败", False):
                        上下文._本批刚刚禁用选择整行 = False
                        连续空转 += 1
                        if 连续空转 >= self.批量刷墙最多连续空转:
                            # 兜底：无论什么原因，连续几轮一块都没刷成就停，不能整晚空转。
                            上下文.置脚本状态(
                                f"批量刷墙：连续 {连续空转} 轮没有刷成一块，本批停止（已升级 {已升级块数} 块）"
                            )
                            break
                        上下文.置脚本状态("批量刷墙：已切换为逐块升级，继续消耗剩余资源刷墙")
                        continue
                    if getattr(上下文, "刷墙需要资源", False):
                        return True
                    if getattr(上下文, "刷墙无空闲建筑工人", False):
                        上下文.置脚本状态(
                            f"刷墙结束：无空闲建筑工人（本轮已升级 {已升级块数} 块）"
                        )
                        break
                    上下文.置脚本状态("本次刷墙未完成升级，结束本轮墙体扫描")
                    break
                已升级块数 += max(1, int(getattr(self, "_本次选中块数", 1) or 1))
                连续空转 = 0
                上下文._最近存在合法消耗 = True
                上下文._本次顺手刷墙成功块数 = 已升级块数
                if 目标上限 is not None and 已升级块数 >= 目标上限:
                    上下文.置脚本状态(
                        f"已达到单次刷墙上限（{已升级块数}/{目标上限} 块），结束本轮顺手刷墙"
                    )
                    break
                if self._剩下的不够一块(上下文):
                    上下文.置脚本状态(f"刷墙：剩下能用的金币、圣水不够再刷一批，本批共升级 {已升级块数} 块")
                    上下文.刷墙需要资源 = True
                    break

            return True

    def 刷一次墙(self):
        上下文 = self.上下文

        上下文.置脚本状态("开始刷一块墙：扫描主世界可见墙段")
        if self.进入城墙界面(上下文) is False:
            上下文.页面恢复失败 = True
            上下文.置脚本状态("准备刷墙时未确认主世界画面，停止墙体扫描")
            return False
        # 实机 rc179：新版城墙升级同样占用建筑工人；全忙时确认后只会弹出
        # “空出一个建筑工人？[12💎]”。打开建造菜单前先读右下 HUD 计数，
        # 确认 0 空闲就直接跳过（城墙戒指按用户要求保持不用）。
        if self._检查主世界建筑工人空闲(上下文) is False:
            return False
        try:
            # 先刷新右上角实际资源。资源 OCR 失败时数据库会保留上一份
            # 已确认快照，但那份快照可能已经过期；刷墙绝不能拿旧余额
            # 去点击资源升级卡，否则游戏会弹出“购买缺少资源？”并暴露
            # 宝石入口。这里必须 fail-closed：本轮只安全结束，下一轮
            # 重新确认资源后再扫描墙体。
            资源刷新成功 = bool(更新家乡资源状态任务(上下文).执行())
        except Exception as 异常:
            资源刷新成功 = False
            上下文.置脚本状态(f"刷墙前资源刷新失败，禁止使用旧资源快照：{异常}")
        if not 资源刷新成功 or getattr(上下文, "_最近资源识别成功", None) is False:
            上下文.置脚本状态(
                "刷墙前资源 OCR 未确认，禁止读取旧余额、点击升级入口或使用宝石"
            )
            return False
        开始找墙时间 = time.monotonic()
        已尝试点 = []
        本次墙体记录 = []
        当前金币, 当前圣水 = self.获取当前墙体资源(上下文)
        if 当前金币 is None or 当前圣水 is None:
            上下文.置脚本状态(
                "城墙本轮未确认金币/圣水余额，不判定资源不足，不点击升级或宝石入口；稍后重试"
            )
            return False

        if self._明知不够一块(上下文, 当前金币, 当前圣水):
            上下文.刷墙需要资源 = True
            return False
        from 模块 import 刷墙工人

        if 刷墙工人.刚翻过没墙(getattr(上下文, "数据库", None)) and self._墙多半都满了():
            上下文.置脚本状态("刷墙：半小时内翻过建造菜单，没有能升的墙，不再翻")
            return False

        # 王或研究缺哪种资源，获取当前墙体资源 已把那种的可用额算成 0；另一种的余量照常刷，
        # 快满（90% 以上）的部分也照常刷，免得浪费。不再整批暂停（Claude 验收 K1 时改）。

        # 首选建造菜单定位城墙：不依赖墙的颜色/形状，成片墙阵也能找到。
        已经建造菜单选墙 = self._菜单翻完没墙 = False
        try:
            if self.通过建造菜单选中城墙(上下文):
                已经建造菜单选墙 = True
                结果 = self._升级已选中城墙(上下文, 当前金币, 当前圣水)
                if 结果 is not None:
                    if 结果:
                        上下文.脚本延时(900)
                    if 结果 and getattr(self, "_批内延迟复位视距", False):
                        # rc183/rc184：同一批的下一块墙仍从建造菜单选（整批结束时统一拉远），
                        # 但第 1 块升级后必须先收起底部城墙选中栏，否则第 2 块开始前的主页
                        # 复核会因选中栏残留被拒。优先点纯草地/外围地形轻量取消选中；
                        # 若当前近景找不到安全空白点，则回退到完整视距复位+取消选中。
                        if self._批内轻量取消城墙选中(上下文):
                            self._待复位视距 = True
                        else:
                            self._建造菜单选墙后复位视距(上下文)
                            self._待复位视距 = False
                    else:
                        self._建造菜单选墙后复位视距(上下文)
                        self._待复位视距 = False
                    return bool(结果)
                上下文.置脚本状态("建造菜单选中的目标未确认是城墙，改用地图扫描")
                self._安全关闭非城墙选中面板(上下文)
        except SystemExit:
            raise
        except Exception as 异常:
            上下文.置脚本状态(f"建造菜单找墙失败：{异常}，改用地图扫描")
        if 已经建造菜单选墙 or getattr(self, "_待复位视距", False):
            # 选墙后游戏把相机拉近到该墙；地图扫描和后续任务都需要最远视距。
            self._建造菜单选墙后复位视距(上下文)
            self._待复位视距 = False
        中断页面 = getattr(self, "_建造菜单中断原因", "")
        if 中断页面:
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                f"刷墙因{中断页面}中止：不改用地图扫描，交给断线恢复流程"
            )
            return False
        if getattr(上下文, "刷墙需要资源", False) or getattr(上下文, "页面恢复失败", False) or self._菜单翻完没墙:
            return False
        # 翻建造菜单时偶尔会点开英雄等升级详情（12/17 09:36），不关掉的话地图扫描的
        # 每一下都会被拦，菜单也留在屏幕上。刷墙时没有英雄任务，红叉可以直接关。
        关闭误开 = getattr(上下文, "关闭误开的窗口", None)
        if callable(关闭误开):
            try:
                关闭误开("刷墙前收起误开的详情窗", 允许关英雄详情=True)
            except Exception:
                记录当前异常()

        # 旧实现只 OCR “城墙”文字，但文字只有在点击墙段后才会出现，
        # 因此永远没有第一步。现在先用边缘/颜色生成墙段候选，再用
        # 点击后的“城墙”文字和升级面板双重确认，候选失败就换点。
        for 轮次 in range(self.墙体搜索最大轮数):
            if time.monotonic() - 开始找墙时间 >= self.墙体搜索超时秒:
                break

            屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            候选点列表 = self.生成城墙候选点(屏幕图像)
            候选点列表 = [
                点 for 点 in 候选点列表
                if not any((点[0] - 旧点[0]) ** 2 + (点[1] - 旧点[1]) ** 2 < 14 ** 2
                           for 旧点 in 已尝试点)
            ]
            上下文.置脚本状态(
                f"第{轮次 + 1}轮识别到{len(候选点列表)}个墙段候选点"
            )

            当前基准画面 = 屏幕图像
            for 候选序号, (x, y) in enumerate(候选点列表, 1):
                if time.monotonic() - 开始找墙时间 >= self.墙体搜索超时秒:
                    break
                已尝试点.append((x, y))
                上下文.置脚本状态(
                    f"尝试选择墙段 {x},{y}（第{候选序号}个候选）"
                )
                if 上下文.点击(x, y, 延时=180, 是否精确点击=True) is False:
                    上下文.置脚本状态(
                        f"墙段{x},{y}选择点击未被安全输入层接受，停止本轮扫描"
                    )
                    return False
                上下文.脚本延时(self.墙体点击后等待毫秒)
                点击前画面 = 当前基准画面
                点击后画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)

                # 断线弹窗是可恢复状态：只点击“重新载入游戏”，不关闭
                # 应用、不进入商店，然后交回登录检测重新确认主页。
                需要重载, (重载x, 重载y), _ = self.模板识别.执行匹配(
                    点击后画面,
                    "重新载入游戏.bmp|连接中断.bmp",
                    相似度阈值=0.85,
                )
                if not 需要重载:
                    需要重载, (重载x, 重载y) = self._检测断线弹窗(点击后画面)
                if 需要重载:
                    上下文.置脚本状态(
                        "刷墙扫描发现游戏断线弹窗，仅点击重新载入并恢复主页；不关闭游戏"
                    )
                    if not self._安全重载断线弹窗(上下文, 重载x, 重载y):
                        return False
                    上下文.脚本延时(5000)
                    try:
                        from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
                        检测游戏登录状态任务(上下文).执行(首次登录=False)
                    except Exception as 异常:
                        上下文.置脚本状态(f"断线恢复后的主页检测失败：{异常}")
                    return False

                # 候选点来自视觉推断，不能假定每个候选仍在主世界地图内。
                # 实机已复现误点飞艇入口后切到夜世界；若继续做城墙 OCR，
                # 后续坐标会被当成夜世界墙体并继续发送错误点击。
                if not self._候选点击后确认主世界(上下文):
                    return False

                # 没有看到选择面板时跳过昂贵 OCR；点击前后仍各只截一次
                # 图，保证真正的墙面板出现时不会漏掉。
                if not self._选择面板明显变化(点击前画面, 点击后画面):
                    当前基准画面 = 点击后画面
                    continue

                当前基准画面 = 点击后画面

                ocr结果 = self.执行OCR识别(上下文, 屏幕图像=点击后画面)
                墙体项 = next(
                    (项 for 项 in (ocr结果 or [])
                     if len(项) >= 2 and self.文本是否城墙(项[1])),
                    None,
                )
                if 墙体项 is None:
                    # 边缘/Hough 候选也可能落在英雄或普通建筑上。它们
                    # 不会触发升级，但会留下选中面板；若直接继续下一点，
                    # 下一次点击可能发生在错误面板上，停止时还会把面板
                    # 留在屏幕。只用安全地图空白点取消，再重新取基准图。
                    if not self._安全关闭非城墙选中面板(上下文):
                        return False
                    当前基准画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                    continue

                墙体状态 = self.解析城墙状态(ocr结果, 当前金币, 当前圣水)
                墙体记录 = {
                    "坐标": [int(x), int(y)],
                    "等级": 墙体状态["等级"],
                    "状态": 墙体状态["状态"],
                    "金币费用": 墙体状态["金币费用"],
                    "圣水费用": 墙体状态["圣水费用"],
                }
                本次墙体记录.append(墙体记录)
                上下文.置脚本状态(
                    f"墙体候选位置{x},{y}：等级={墙体记录['等级'] or '未知'}，"
                    f"状态={墙体记录['状态']}"
                )
                # 当前墙体面板会保留在屏幕底部；若直接点击下一个候选点，
                # CoC 可能仍返回旧面板，OCR 就会把旧墙体重复记录到新坐标。
                # 先用地图空白点关闭已确认面板，再重新取基准画面，保证
                # 每个坐标都对应一次真实的新选择。
                if not self._安全关闭已确认面板(上下文):
                    return False
                当前基准画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)

            if 本次墙体记录:
                self.记录墙体扫描状态(上下文, 本次墙体记录)
                if self.执行最低等级墙(上下文, 本次墙体记录):
                    上下文.脚本延时(900)
                    return True
                if getattr(上下文, "刷墙需要资源", False):
                    return False

            if 轮次 + 1 < self.墙体搜索最大轮数:
                self.滑动屏幕(上下文, random.randint(0, 5))
                上下文.置脚本状态("当前区域未确认可升级墙段，平移村庄继续搜索")

        if not getattr(上下文, "刷墙需要资源", False):
            上下文.置脚本状态("未找到可升级城墙：已扫描可见墙段和多个村庄区域")
        return False

    def _检查主世界建筑工人空闲(self, 上下文) -> bool | None:
        """读取右下 HUD 建筑工人计数；False=确认全部忙碌，None=无法确认（交给确认后护栏）。"""
        from 任务流程.世界跳转.新版界面坐标 import 新版工人计数OCR区域, 锚定
        from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务

        上下文.刷墙无空闲建筑工人 = False
        try:
            区域 = 锚定(新版工人计数OCR区域)
            结果 = 基础任务.执行OCR识别(self, 区域)
            try:
                空闲, 总数 = 更新工人状态任务.解析工人计数(结果, 区域[0], None, 取最左=True)
            except ValueError:
                # 与工人状态任务相同的增强回退：Otsu 二值 + 3 倍放大再 OCR。
                增强结果 = 更新工人状态任务._放大工人区域OCR(self, 区域)
                空闲, 总数 = 更新工人状态任务.解析工人计数(增强结果, 区域[0], None, 取最左=True)
        except Exception as 异常:
            上下文.置脚本状态(
                f"刷墙前未读到建筑工人计数（{异常}），继续由确认后建筑工人/宝石护栏兜底"
            )
            return None
        if not (0 <= 空闲 <= 总数 <= 7 and 总数 > 0):
            return None
        try:
            # rc296：读到的数写回去，派工检查才知道有人空着。
            上下文.数据库.更新状态(
                "工人状态", {"空闲工人": 空闲, "工人总数": 总数, "更新时间": time.time()}
            )
        except Exception:
            记录当前异常()
        if 空闲 <= 0:
            上下文.刷墙无空闲建筑工人 = True
            上下文.置脚本状态(
                f"主世界建筑工人全部忙碌（{空闲}/{总数}），跳过刷墙："
                "不打开建造菜单、不使用宝石或城墙戒指"
            )
            return False
        上下文.置脚本状态(f"刷墙前建筑工人可用：{空闲}/{总数}")
        return True

    def _批内轻量取消城墙选中(self, 上下文) -> bool:
        """批量刷墙块间轻量收起选中栏：点确认纯草地或外围地形空白点，不做耗时拉远。"""
        点击 = getattr(上下文, "点击", None)
        if not callable(点击):
            return False
        if self._安全地图点击关闭面板(上下文, 点击, 延时=220):
            上下文.脚本延时(180)
            上下文._城墙选中未取消 = False
            上下文.置脚本状态("批量刷墙：已轻量点击纯草地收起城墙选中栏，准备下一块")
            return True
        from 任务流程.建造菜单公共 import _点外围地形取消选中
        if _点外围地形取消选中(上下文, "主世界批量刷墙", 上下文.置脚本状态):
            上下文.脚本延时(180)
            上下文._城墙选中未取消 = False
            return True
        return False

    def _建造菜单选墙后复位视距(self, 上下文) -> bool:
        return self._公共_选墙后复位视距(上下文, "刷墙")

    def _安全重载断线弹窗(self, 上下文, x: int, y: int) -> bool:
        """断线恢复按钮被输入层拒绝时立即停止，禁止在未知页面继续流程。"""
        try:
            if 上下文.点击已确认安全按钮(x, y, 延时=180) is False:
                上下文.置脚本状态(
                    "刷墙断线恢复按钮输入被拒绝，停止墙体扫描"
                )
                上下文.页面恢复失败 = True
                return False
            return True
        except Exception as 异常:
            上下文.置脚本状态(f"刷墙断线恢复按钮点击失败：{异常}，停止墙体扫描")
            上下文.页面恢复失败 = True
            return False

    def _安全关闭非城墙选中面板(self, 上下文) -> bool:
        """非城墙候选只取消选中，不发送 ESC/BACK，也不触碰商店。"""
        return self._安全关闭已确认面板(
            上下文,
            日志内容="候选点未确认城墙，已安全取消选中面板",
            错误前缀="非城墙候选",
        )

    def _安全地图点击关闭面板(self, 上下文, 点击, 延时: int) -> bool:
        """点击地图空白关闭选中面板，并兼容安全层先清理覆盖弹窗。

        普通任务点击经过输入护栏时，若画面上恰好有已确认的活动/奖励
        面板，护栏会先关闭面板并拒绝原点击。这不是地图点击失败；如果
        此时仍确认在主世界，允许只重试一次同一个地图空白点。重试前
        重新走 ``上下文.点击``，所以宝石、商店、断线和未知页面仍然是
        fail-closed，不会绕过任何安全检查。
        """
        空白点 = self._寻找地图空白点(上下文)
        if 空白点 is None:
            上下文.置脚本状态("关闭面板：当前画面找不到确认为空草地的位置，不发送点击")
            return False
        上下文.置脚本状态(f"关闭面板：点空草地{空白点[0]},{空白点[1]}")
        结果 = 点击(*空白点, 延时=延时, 是否精确点击=True)
        if 结果 is not False:
            return True

        if getattr(上下文, "页面恢复失败", False):
            return False
        识别函数 = getattr(上下文, "识别点击画面", None)
        if not callable(识别函数):
            return False
        try:
            try:
                页面结果 = 识别函数(强制=True)
            except TypeError:
                页面结果 = 识别函数()
        except Exception:
            记录当前异常()
            return False
        if not (
            getattr(页面结果, "页面", "") == "主世界主页"
            and getattr(页面结果, "世界", "") == "主世界"
            and float(getattr(页面结果, "可信度", 0.0) or 0.0) >= 0.60
        ):
            return False
        上下文.置脚本状态(
            "安全层已先清理主世界覆盖弹窗，重新确认主页后重试地图空白点击"
        )
        空白点 = self._寻找地图空白点(上下文)
        if 空白点 is None:
            return False
        return 点击(*空白点, 延时=延时, 是否精确点击=True) is not False

    @staticmethod
    def 查找空白草地(屏幕图像) -> tuple[int, int] | None:
        """在当前画面里找一块确认是安全空地的位置，用来取消选中。

        旧实现固定点击左上 (90,80)；建造菜单把视角拉近到墙阵后，那里
        恰好是商人摊位，会打开宝石商店。这里采用三级安全空地策略，严格避开
        顶部/左右 HUD、商人摊位与底部操作条：
        1. 优先 36×36 严格纯绿草地（绿占比>=0.96，纹理<=14）；
        2. 退回 24×24 纯绿草地（绿占比>=0.88，纹理<=18），应对墙阵放大后草地较窄；
        3. 退回 26×26 极平坦纯色地面（纹理<=9，边缘均值<=8），兼容雪地/暗色场景。
        """
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim != 3:
            return None
        高度, 宽度 = 屏幕图像.shape[:2]
        if 高度 < 400 or 宽度 < 700 or 屏幕图像.shape[2] != 3 or 屏幕图像.dtype != np.uint8:
            return None
        # 黑白帧、淡入、遮罩和缺乏地图细节的加载页不能作为关闭面板的依据。
        采样 = 屏幕图像[80:390:4, 110:700:4]
        if 采样.std() < 12 or np.mean(采样.max(axis=2) > 100) < 0.08:
            return None
        hsv图像 = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
        灰度 = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2GRAY)
        if 灰度[85:390:4, 110:700:4].std() < 12:
            return None
        绿色 = (
            (hsv图像[:, :, 0] >= 28) & (hsv图像[:, :, 0] <= 92)
            & (hsv图像[:, :, 1] >= 65) & (hsv图像[:, :, 2] >= 65)
        )

        def _在禁区(x: int, y: int) -> bool:
            # 避开右上资源栏与宝石按钮、左上头像/聊天、底部操作条
            if x >= 560 and y <= 170:
                return True
            if x <= 110 or x >= 705:
                return True
            if y <= 82 or y >= 388:
                return True
            return False

        # 第 1 档：严格 36×36 纯绿草地
        最佳 = None
        for y in range(100, 381, 10):
            for x in range(150, 671, 10):
                if _在禁区(x, y):
                    continue
                绿块 = 绿色[y - 18:y + 18, x - 18:x + 18]
                if 绿块.mean() < 0.96:
                    continue
                纹理 = float(灰度[y - 18:y + 18, x - 18:x + 18].std())
                if 纹理 > 14:
                    continue
                评分 = 纹理 + abs(x - 400) / 100
                if 最佳 is None or 评分 < 最佳[0]:
                    最佳 = (评分, x, y)
        if 最佳 is not None:
            return (最佳[1], 最佳[2])

        # 第 2 档：缩小窗口 24×24 纯绿草地（放大的紧凑墙阵常见）
        for y in range(95, 378, 8):
            for x in range(118, 692, 8):
                if _在禁区(x, y):
                    continue
                绿块 = 绿色[y - 12:y + 12, x - 12:x + 12]
                if 绿块.mean() < 0.88:
                    continue
                纹理 = float(灰度[y - 12:y + 12, x - 12:x + 12].std())
                if 纹理 > 18:
                    continue
                评分 = 纹理 + abs(x - 400) / 100
                if 最佳 is None or 评分 < 最佳[0]:
                    最佳 = (评分, x, y)
        if 最佳 is not None:
            return (最佳[1], 最佳[2])

        # 第 3 档：雪地/特殊主题的极平坦空地（非建筑、非文字、极低梯度）
        地图 = 灰度[85:390, 110:700]
        if 地图.std() < 15 or np.mean(地图 < 35) > 0.45:
            return None
        边缘 = cv2.Canny(灰度, 50, 120)
        for y in range(105, 366, 10):
            for x in range(135, 650, 10):
                if _在禁区(x, y):
                    continue
                块 = 灰度[y - 13:y + 13, x - 13:x + 13]
                纹理 = float(块.std())
                if 纹理 > 9.0 or not 90 <= 块.mean() <= 245:
                    continue
                边密度 = float(边缘[y - 13:y + 13, x - 13:x + 13].mean())
                if 边密度 > 8.0:
                    continue
                评分 = 纹理 + 边密度 + abs(x - 400) / 100
                if 最佳 is None or 评分 < 最佳[0]:
                    最佳 = (评分, x, y)
        return (最佳[1], 最佳[2]) if 最佳 else None

    def _寻找地图空白点(self, 上下文) -> tuple[int, int] | None:
        try:
            图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            return None
        return self.查找空白草地(图像)

    def _安全关闭已确认面板(
        self,
        上下文,
        日志内容="已确认墙体面板已安全关闭，准备尝试下一个候选",
        错误前缀="已选中面板",
    ) -> bool:
        """只用地图空白点关闭选择面板，不发送 ESC/BACK。"""
        点击 = getattr(上下文, "点击", None)
        if not callable(点击):
            上下文.置脚本状态(f"{错误前缀}未找到安全地图点击入口，停止继续扫描")
            上下文.页面恢复失败 = True
            return False
        try:
            结果 = self._安全地图点击关闭面板(上下文, 点击, 220)
            if 结果 is False:
                上下文.置脚本状态(
                    f"{错误前缀}的安全取消点击未被输入层接受，停止继续扫描"
                )
                上下文.页面恢复失败 = True
                return False
            上下文.脚本延时(180)
            上下文.置脚本状态(日志内容)
            return True
        except Exception as 异常:
            上下文.置脚本状态(f"取消{错误前缀}失败：{异常}，停止继续扫描")
            上下文.页面恢复失败 = True
            return False

    def _候选点击后确认主世界(self, 上下文) -> bool:
        """确认候选点击没有把刷墙流程带到夜世界或其它页面。"""
        识别函数 = getattr(上下文, "识别点击画面", None)
        if not callable(识别函数):
            # 旧测试替身没有页面识别器时保持兼容；正式运行上下文一定
            # 提供该接口，真实设备因此始终走下面的页面护栏。
            return True
        try:
            try:
                结果 = 识别函数(强制=True)
            except TypeError:
                结果 = 识别函数()
        except Exception as 异常:
            上下文.置脚本状态(f"墙段点击后的主世界复核失败：{异常}，停止继续扫描")
            上下文.页面恢复失败 = True
            return False

        页面 = str(getattr(结果, "页面", "") or "")
        世界 = str(getattr(结果, "世界", "") or "")
        可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
        if 页面 == "主世界主页" and 世界 == "主世界" and 可信度 >= 0.60:
            return True

        if 页面 == "夜世界主页" or 世界 == "夜世界":
            上下文.置脚本状态(
                "墙段候选点击后误入夜世界，停止城墙OCR并尝试切回主世界"
            )
            try:
                from 任务流程.世界跳转.到主世界任务 import 到主世界任务
                if 到主世界任务(上下文).执行():
                    上下文.置脚本状态("刷墙误入夜世界后已切回主世界，结束本轮扫描")
                    return False
            except Exception as 异常:
                上下文.置脚本状态(f"误入夜世界后的主世界恢复失败：{异常}")
            上下文.页面恢复失败 = True
            return False

        上下文.置脚本状态(
            f"墙段点击后未确认主世界（页面={页面 or '未知'}，世界={世界 or '未知'}，"
            f"置信度={可信度:.2f}），停止继续扫描"
        )
        上下文.页面恢复失败 = True
        return False


    def 检查功能开启(self, 上下文) -> bool:
        """检查是否开启刷墙功能"""

        是否开启 = 上下文.数据库.获取设置().开启刷墙
        if not 是否开启:
            上下文.置脚本状态("刷墙功能已关闭（请在任务计划勾选“刷墙”，配置会自动保存）")
            return False
        else:
            return True

    def _标记资源不足并返回主世界(self, 上下文, 原因: str = "") -> None:
        """资源不足时执行唯一允许的转场：关闭墙体面板并切换刷资源。

        这里故意不点击任何资源、宝石、商店或立即完成入口。即使主世界
        刷资源任务没有在任务计划中勾选，主任务线程也会根据这个标志直接
        启动一次主世界刷资源流程。
        """
        上下文.刷墙需要资源 = True
        if 原因:
            上下文.置脚本状态(f"{原因}；禁止使用宝石，禁止进入商店")
        else:
            上下文.置脚本状态("城墙升级资源不足；禁止使用宝石，禁止进入商店")

        # 选中的城墙面板会遮挡主世界操作区。这里绝不发送 Android BACK/ESC：
        # 实机测试表明该版本墙体选择面板收到 BACK 会弹出“确认退出游戏”，
        # 而不是关闭墙体面板。改用地图左上方经过输入护栏的空白点关闭面板，
        # 再强制复核必须回到主世界，失败就停止而不继续点击。
        点击 = getattr(上下文, "点击", None)
        if not callable(点击):
            上下文.置脚本状态(
                "未找到安全地图点击入口，禁止发送ESC，保持当前画面"
            )
            return
        try:
            结果 = self._安全地图点击关闭面板(上下文, 点击, 350)
            if 结果 is False:
                上下文.置脚本状态(
                    "关闭城墙面板的安全地图点击未被输入层接受，禁止启动刷资源"
                )
                上下文.页面恢复失败 = True
                return
        except Exception as 异常:
            上下文.置脚本状态(f"关闭城墙面板的安全地图点击失败：{异常}")
            上下文.页面恢复失败 = True
            return
        # 镜头拉近时空地旁边可能就是商人，窗口约半秒后才弹出来。
        关闭误开 = getattr(上下文, "关闭误开的窗口", None)
        if callable(关闭误开):
            上下文.脚本延时(600)
            关闭误开("退出城墙面板")
        复核函数 = getattr(上下文, "识别点击画面", None)
        if callable(复核函数):
            try:
                复核结果 = 复核函数(强制=True)
                if 复核结果 is not None and 复核结果.页面 != "主世界主页":
                    上下文.置脚本状态(
                        f"关闭城墙面板后未确认主世界（当前={复核结果.页面}），"
                        "停止后续点击"
                    )
                    上下文.页面恢复失败 = True
                    return
            except Exception as 异常:
                上下文.置脚本状态(f"关闭城墙面板后的主页复核失败：{异常}")
                上下文.页面恢复失败 = True
                return
        上下文.置脚本状态("已用安全地图点击退出城墙面板，准备启动主世界刷资源任务")

    @staticmethod
    def 选择可安全使用的升级资源(
            当前金币: int | None,
            当前圣水: int | None,
            金币费用: int | None,
            圣水费用: int | None,
            有金币按钮: bool,
            有圣水按钮: bool,
            *,
            允许资源: tuple[str, ...] | set[str] | None = None,
    ) -> str | None:
        """只返回已确认余额足够的资源类型，余额不足时返回 None。

        当 ``允许资源`` 不为空时，只允许使用集合中指定的满仓/达标货币，
        不跨用未满仓的另一种货币。资源费用或余额无法确认时也不返回可点击项，
        确保不会把资源入口误点成宝石购买/立即完成入口。
        """
        允许集合 = set(允许资源) if 允许资源 else None
        可用资源 = []
        if (
            (允许集合 is None or "金币" in 允许集合)
            and 有金币按钮
            and 金币费用 is not None
            and 当前金币 is not None
            and int(当前金币) >= int(金币费用)
        ):
            可用资源.append(("金币", int(当前金币)))
        if (
            (允许集合 is None or "圣水" in 允许集合)
            and 有圣水按钮
            and 圣水费用 is not None
            and 当前圣水 is not None
            and int(当前圣水) >= int(圣水费用)
        ):
            可用资源.append(("圣水", int(当前圣水)))
        if not 可用资源:
            return None
        return max(可用资源, key=lambda 项目: 项目[1])[0]


    @staticmethod
    def _自动更新最低刷墙门槛(
        上下文,
        金币费用: int | None,
        圣水费用: int | None = None,
        *,
        等级: int | None = None,
    ) -> tuple[int, int] | None:
        """记住当前检测到的单块最低城墙费用，并自动同步为刷墙起始金币/圣水（每日刷新）。"""
        def _有效单块价(值) -> int | None:
            try:
                数 = int(值)
            except (TypeError, ValueError):
                return None
            return 数 if 1_000 <= 数 <= 15_000_000 else None

        金价 = _有效单块价(金币费用)
        水价 = _有效单块价(圣水费用)
        最低金 = 金价 if 金价 is not None else 水价
        最低水 = 水价 if 水价 is not None else 最低金
        if 最低金 is None or 最低水 is None:
            return None

        今日 = time.strftime("%Y-%m-%d")
        数据库 = getattr(上下文, "数据库", None)
        if 数据库 is not None and callable(getattr(数据库, "更新状态", None)):
            try:
                数据库.更新状态(
                    "城墙最低价格",
                    {
                        "日期": 今日,
                        "金币": 最低金,
                        "圣水": 最低水,
                        "等级": int(等级) if 等级 else None,
                        "更新时间": time.time(),
                    },
                )
            except Exception:
                记录当前异常()

        已变更 = False
        if 数据库 is not None and callable(getattr(数据库, "获取设置", None)):
            try:
                设置 = 数据库.获取设置()
                if 设置 is not None:
                    旧金 = int(getattr(设置, "刷墙起始金币", 0) or 0)
                    旧水 = int(getattr(设置, "刷墙起始圣水", 0) or 0)
                    if 旧金 != 最低金 or 旧水 != 最低水:
                        设置.刷墙起始金币 = 最低金
                        设置.刷墙起始圣水 = 最低水
                        已变更 = True
                        if callable(getattr(数据库, "保存设置", None)):
                            数据库.保存设置(设置)
                    上下文设置 = getattr(上下文, "设置", None)
                    if 上下文设置 is not None and 上下文设置 is not 设置:
                        上下文设置.刷墙起始金币 = 最低金
                        上下文设置.刷墙起始圣水 = 最低水
            except Exception:
                记录当前异常()

        if 已变更 and callable(getattr(上下文, "置脚本状态", None)):
            等级文 = f"（{等级}级）" if 等级 else ""
            上下文.置脚本状态(
                f"刷墙最低门槛已自动校准为当前最便宜城墙费用{等级文}："
                f"金币 {最低金:,} / 圣水 {最低水:,}（每天自动刷新）"
            )
        return (最低金, 最低水)

    def 已够资源升级(self)-> bool:
        上下文=self.上下文
        更新成功 = 更新家乡资源状态任务(上下文).执行()
        当前金币, 当前圣水 = self.获取当前墙体资源(上下文)
        if not 更新成功 and (当前金币 is None or 当前圣水 is None):
            上下文.置脚本状态(
                "刷墙前资源 OCR 未确认，暂停刷墙；不把未知余额当作 0，也不使用宝石"
            )
            return False
        if 当前金币 is None or 当前圣水 is None:
            上下文.置脚本状态("刷墙前缺少完整资源状态，暂停刷墙且不点击任何资源入口")
            return False
        设置 = 上下文.数据库.获取设置()
        刷墙起始金币 = 设置.刷墙起始金币
        刷墙起始圣水 = 设置.刷墙起始圣水

        # 每天首次刷墙检查自动进场刷新一次“当前最低城墙费用”
        获取完整状态 = getattr(上下文.数据库, "获取最新完整状态", None)
        状态数据 = (getattr(获取完整状态(), "状态数据", None) or {}) if callable(获取完整状态) else None
        if isinstance(状态数据, dict):
            今日 = time.strftime("%Y-%m-%d")
            价格记录 = 状态数据.get("城墙最低价格")
            上次日期 = str(价格记录.get("日期") or "") if isinstance(价格记录, dict) else ""
            需要每日刷新 = (
                (bool(上次日期) and 上次日期 != 今日)
                or (not 上次日期 and 刷墙起始金币 == 100000 and 刷墙起始圣水 == 100000)
            )
            if 需要每日刷新 and not getattr(上下文, "_今日已尝试刷新最低墙价", False):
                上下文._今日已尝试刷新最低墙价 = True
                上下文.置脚本状态("今日首次刷墙检查：自动进场核验并刷新当前最低城墙费用")
                return True

        if 当前金币 >= 刷墙起始金币:
            上下文.置脚本状态("金币满足用户设定的条件,开始刷墙")
            return True
        elif 当前圣水 >= 刷墙起始圣水:
            上下文.置脚本状态("圣水满足用户设定的条件,开始刷墙")
            return True
        else:
            # 单边资源即将满仓（如圣水要满了但金币还没满）：避免浪费直接开刷，且开刷后顺手双币一起消耗
            try:
                from 模块.运行节流与复盘 import 金水是否达到刷墙阈值

                阈值比例 = int(getattr(设置, "刷墙资源阈值比例", 90) or 90)
                家乡资源 = (状态数据 or {}).get("家乡资源") or {"金币": 当前金币, "圣水": 当前圣水, "识别成功": True}
                历史峰值 = (状态数据 or {}).get("家乡资源历史峰值") or {}
                达标, 命中说明 = 金水是否达到刷墙阈值(家乡资源, 阈值比例=阈值比例, 历史峰值=历史峰值)
                if 达标:
                    上下文.置脚本状态(
                        f"单边资源接近满仓（{', '.join(命中说明)}），避免溢出浪费立即开刷（金水顺手一起刷到不够资源）"
                    )
                    return True
            except Exception:
                记录当前异常()
            上下文.置脚本状态(
                f"未到达刷墙要求,设定的条件为金币达到{刷墙起始金币},或圣水达到{刷墙起始圣水}"
            )
            return False

    def 进入城墙界面(self, 上下文):
        """准备在主世界直接扫描墙段。

        旧版点击 (353, 13) 假定存在“城墙列表”入口，但当前版本该位置
        不是稳定入口，点击后也不会产生可供 OCR 的墙体列表。任务计划在
        进入本任务前已经调用到主世界，因此这里仅等待画面稳定，不再误点
        顶部 UI；找不到墙时由主流程负责平移和重试。
        """
        上下文.置脚本状态("主世界画面已稳定，准备识别墙段")
        上下文.脚本延时(800)
        return True



    @staticmethod
    def _检测断线弹窗(屏幕图像: np.ndarray) -> tuple[bool, tuple[int, int]]:
        from 模块.检测.公共图像判断 import 检测断线弹窗
        return 检测断线弹窗(屏幕图像, 登录=False)

    @staticmethod
    def _选择面板明显变化(点击前画面: np.ndarray, 点击后画面: np.ndarray) -> bool:
        """只比较底部升级面板区，快速判断是否值得调用 OCR。"""
        if (
            not isinstance(点击前画面, np.ndarray)
            or not isinstance(点击后画面, np.ndarray)
            or 点击前画面.shape != 点击后画面.shape
            or 点击前画面.ndim != 3
        ):
            return True
        高度 = 点击后画面.shape[0]
        上边 = max(0, min(高度 - 1, round(高度 * 0.64)))
        前景 = 点击前画面[上边:]
        后景 = 点击后画面[上边:]
        if 前景.size == 0:
            return True
        差异 = cv2.absdiff(前景, 后景)
        变化比例 = float(np.mean(np.max(差异, axis=2) > 22))
        平均变化 = float(np.mean(差异))
        return 变化比例 >= 0.02 or 平均变化 >= 5.0

    def 执行OCR识别(self, 上下文, 屏幕图像=None) -> list:
        """执行屏幕OCR识别"""

        try:
            # 选中墙后标题/升级面板可能出现在底部或右侧，不能再限制在
            # 219,57,595,398；使用完整逻辑画布，OCR 坐标天然为绝对坐标。
            if 屏幕图像 is None:
                屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            # 城墙标题、费用和确认按钮都位于面板区域。每个候选墙段
            # 都会触发一次 OCR，长期把整张 800×600 画面送入 ONNX 会
            # 放大内存峰值，曾出现 bad allocation/进程无日志退出。限定
            # 到面板区域，同时把 OCR 坐标恢复成 800×600 绝对坐标，
            # 不改变既有解析逻辑。确认页标题贴近顶部，不能从 y=40
            # 开始裁剪，否则“將城升至…”会被漏掉并误判为已提交。
            偏移x, 偏移y = 0, 0
            待识别图像 = 屏幕图像
            if (
                isinstance(屏幕图像, np.ndarray)
                and 屏幕图像.ndim == 3
                and 屏幕图像.shape[0] >= 550
                and 屏幕图像.shape[1] >= 790
            ):
                偏移x, 偏移y = 120, 0
                待识别图像 = np.ascontiguousarray(
                    屏幕图像[偏移y:550, 偏移x:790]
                )
            上下文.置脚本状态(
                f"城墙OCR开始：区域={偏移x},{偏移y},{偏移x + 待识别图像.shape[1]},"
                f"{偏移y + 待识别图像.shape[0]}"
            )
            ocr结果, _ = self.ocr引擎(待识别图像)
            ocr结果 = ocr结果 or []
            if 偏移x or 偏移y:
                恢复结果 = []
                for 识别项 in ocr结果:
                    if len(识别项) < 2:
                        continue
                    修复项 = list(识别项)
                    try:
                        修复项[0] = [
                            [float(点[0]) + 偏移x, float(点[1]) + 偏移y]
                            for 点 in 识别项[0]
                        ]
                    except (TypeError, ValueError, IndexError):
                        continue
                    恢复结果.append(修复项)
                ocr结果 = 恢复结果
            if (
                isinstance(屏幕图像, np.ndarray)
                and 屏幕图像.ndim == 3
                and not any(len(项) >= 2 and self.文本是否城墙(项[1]) for 项 in ocr结果)
            ):
                ocr结果 = ocr结果 + self._识别墙体标题(屏幕图像)
            上下文.置脚本状态(f"城墙OCR完成：识别到{len(ocr结果)}项")
            return ocr结果
        except Exception as e:
            判断内存异常 = getattr(上下文, "是否内存异常", None)
            触发内存保护 = getattr(上下文, "触发内存保护", None)
            if callable(判断内存异常) and 判断内存异常(e) and callable(触发内存保护):
                触发内存保护("城墙OCR", e)
            上下文.置脚本状态(f"OCR识别失败: {str(e)}")
            return []

    def _识别墙体标题(self, 屏幕图像) -> list:
        """只对标题横条做一次小图 OCR，返回绝对坐标结果。"""
        左, 上, 右, 下 = self.墙体标题区域
        高度, 宽度 = 屏幕图像.shape[:2]
        右, 下 = min(右, 宽度), min(下, 高度)
        if 右 <= 左 or 下 <= 上:
            return []
        try:
            结果, _ = self.ocr引擎(np.ascontiguousarray(屏幕图像[上:下, 左:右]))
        except Exception:
            记录当前异常()
            return []
        恢复 = []
        for 项 in 结果 or []:
            if len(项) < 2 or not self.文本是否城墙(项[1]):
                continue
            try:
                框 = [[float(点[0]) + 左, float(点[1]) + 上] for 点 in 项[0]]
            except (TypeError, ValueError, IndexError):
                continue
            恢复.append([框, 项[1], 项[2] if len(项) > 2 else 0.0])
        return 恢复

    @classmethod
    def 文本是否城墙(cls, 文本) -> bool:
        """兼容简体/繁体、英文及实机 OCR 漏字的城墙标题。

        国际服实机中 RapidOCR 偶尔会把 ``城墙（16级）`` 识别成
        ``城（16级）``。只放宽这种“单独的城字 + 等级”完整标题，
        不接受任意包含“城”的建筑名称，避免把部落城堡等误当成墙。
        """
        文本 = str(文本 or "").replace(" ", "").replace("級", "级").lower()
        if any(关键词 in 文本 for 关键词 in cls.墙体关键词):
            return True
        return bool(re.fullmatch(r"城[（(]?\d{1,2}级[）)]?[-—]?", 文本))

    @staticmethod
    def _规范OCR文本(文本) -> str:
        return str(文本 or "").replace(" ", "").replace("级", "級").lower()

    def 解析城墙等级(self, ocr结果) -> int | None:
        """从选中墙体的标题提取等级，例如“城墙（16级-）”或被 OCR 拆成相邻两框的“城墙”+“6级”。"""
        # 1) 优先同框匹配（城墙（6级）、城墙6级、Wall Lv.6 等）
        for 识别项 in ocr结果 or []:
            if len(识别项) < 2 or not self.文本是否城墙(识别项[1]):
                continue
            文本 = self._规范OCR文本(识别项[1])
            匹配 = re.search(
                r"(?:城墙|城牆|围墙|围牆|walls?|城)\D{0,14}"
                r"(\d{1,2})\s*(?:級|lvl|level)",
                文本,
                re.IGNORECASE,
            )
            if 匹配:
                try:
                    return int(匹配.group(1))
                except (TypeError, ValueError):
                    pass

        # 2) 兼容实机 RapidOCR 把“城墙（6级）”拆成相邻两个框（例如 “城墙” 在左、“6级” 在右或正下方）
        def _取框(原始框):
            if not isinstance(原始框, (list, tuple)) or len(原始框) < 4:
                return None
            try:
                xs = [float(p[0]) for p in 原始框]
                ys = [float(p[1]) for p in 原始框]
                return min(xs), min(ys), max(xs), max(ys)
            except (TypeError, ValueError, IndexError):
                return None

        城墙框们: list[tuple[float, float, float, float]] = []
        等级框们: list[tuple[int, float, float, float, float]] = []
        for 识别项 in ocr结果 or []:
            if len(识别项) < 2:
                continue
            框 = _取框(识别项[0])
            if 框 is None:
                continue
            原文本 = 识别项[1]
            规范 = self._规范OCR文本(原文本)
            if self.文本是否城墙(原文本):
                城墙框们.append(框)
            纯级 = re.fullmatch(
                r"[（(]?\s*(\d{1,2})\s*(?:級|lvl|level)[）)]?[-—]?",
                规范,
                re.IGNORECASE,
            )
            if 纯级:
                try:
                    级 = int(纯级.group(1))
                    if 1 <= 级 <= 25:
                        等级框们.append((级, *框))
                except (TypeError, ValueError):
                    pass

        if 城墙框们 and 等级框们:
            # 优先底部选中标题条（y>=340），其次地图悬浮标签
            候选匹配: list[tuple[int, float, int]] = []
            for wx1, wy1, wx2, wy2 in 城墙框们:
                wcx, wcy = (wx1 + wx2) / 2.0, (wy1 + wy2) / 2.0
                标题优先 = 0 if wcy >= 340 else 1
                for 级, lx1, ly1, lx2, ly2 in 等级框们:
                    lcx, lcy = (lx1 + lx2) / 2.0, (ly1 + ly2) / 2.0
                    # 同行紧邻右侧：如 '城墙' (354..391, 389..412) + '6级' (401..434, 388..411)
                    if abs(lcy - wcy) <= 22 and -12 <= (lx1 - wx2) <= 95:
                        候选匹配.append((标题优先, abs(lx1 - wx2) + abs(lcy - wcy), 级))
                    # 悬浮标签正下方：'城墙' 在上、'6级' 在下
                    elif abs(lcx - wcx) <= 45 and -8 <= (ly1 - wy2) <= 36:
                        候选匹配.append((标题优先 + 1, abs(ly1 - wy2) + abs(lcx - wcx), 级))
            if 候选匹配:
                候选匹配.sort(key=lambda t: (t[0], t[1]))
                return 候选匹配[0][2]

        return None

    def 解析城墙状态(self, ocr结果, 当前金币=None, 当前圣水=None) -> dict:
        """判断墙段是可升级、满级、资源不足还是需要再次确认。

        只有 OCR 同时提供升级入口或费用证据时才会判定为可操作，避免把
        选中面板上的普通按钮当作升级按钮。
        """
        文本列表 = [
            self._规范OCR文本(项[1])
            for 项 in (ocr结果 or [])
            if len(项) >= 2
        ]
        合并文本 = " ".join(文本列表)
        等级 = self.解析城墙等级(ocr结果)
        金币费用, 圣水费用 = self.解析城墙升级费用(ocr结果)
        # 主世界资源/建造区域也可能被 OCR 识别为“建造和升级”。
        # 没有“城墙（等级）”标题时，不能把这类文字当成已打开的墙体面板。
        有城墙等级标题 = 等级 is not None
        已满级 = any(
            self._规范OCR文本(关键词) in 合并文本
            for 关键词 in self.墙体满级关键词
        )
        有升级入口 = any(
            "升级" in 文本 or "升級" in 文本 or "upgrade" in 文本
            for 文本 in 文本列表
        )

        if 已满级 and 有城墙等级标题:
            状态 = "已满级"
        else:
            可用资源结果 = []
            if 金币费用 is not None and 当前金币 is not None:
                可用资源结果.append(int(当前金币) >= 金币费用)
            if 圣水费用 is not None and 当前圣水 is not None:
                可用资源结果.append(int(当前圣水) >= 圣水费用)

            if 有城墙等级标题 and 可用资源结果 and any(可用资源结果) and 有升级入口:
                状态 = "可升级"
            elif 可用资源结果 and not any(可用资源结果):
                状态 = "资源不足"
            elif 有城墙等级标题 and 有升级入口:
                # 费用 OCR 可能短暂丢失；保留入口证据，交给执行阶段的
                # 图标匹配和二次 OCR 再确认。
                状态 = "可升级"
            else:
                状态 = "待确认"

        return {
            "等级": 等级,
            "状态": 状态,
            "金币费用": 金币费用,
            "圣水费用": 圣水费用,
        }

    @staticmethod
    def 选择最低等级墙段(墙体记录) -> list[dict]:
        """返回未满级墙段，最低等级优先；未知等级放在最后。

        资源不足的低等级墙不能被更高等级墙越过，调用方会据此转入刷资源。
        """
        return sorted(
            [记录 for 记录 in (墙体记录 or []) if 记录.get("状态") != "已满级"],
            key=lambda 记录: (
                记录.get("等级") is None,
                记录.get("等级") if 记录.get("等级") is not None else 10_000,
                记录.get("坐标", [10_000, 10_000]),
            ),
        )

    def _要给工人留底(self, 上下文) -> bool | float:
        """rc296：刷墙一定要有空闲工人，这个工人接着要去升建筑，别把他要的圣水刷光。

        12/18 23:05 圣水 1836 万全刷了墙，23:40 派工时「暗黑法术工厂」差 60 万升不了。
        只在自动派工人的号上留；上次检查说没有能升的建筑就不留。
        """
        try:
            from 任务流程.日常 import 日常公共
            from 模块 import 账号模式

            设置 = getattr(上下文, "设置", None)
            if getattr(设置, "是否保持实验室工人不闲", False) is not True:
                return False
            if not 账号模式.允许托管派工人(getattr(上下文, "账号模式", 账号模式.大号), 设置):
                return False
            from 模块 import 刷墙工人

            # rc398：菜单里没有短活的，这个工人接着就去升大的，照升建筑的留三成
            # 还没翻过菜单、不知道有没有短活时也先留三成，不然刷到剩一成，翻完没有短活就升不起大的
            if 刷墙工人.该留(上下文) and not 刷墙工人.刚翻过没短活(上下文.数据库) and getattr(上下文, "_先别刷光", False) is not True:
                return 刷墙工人.短活时留底比例      # rc303：这个工人接下来只做便宜的短活
            return not 日常公共.读取任务记录(上下文.数据库, "keep_busy").get("工人没得升")
        except Exception:
            记录当前异常()
            return False

    def 获取当前墙体资源(self, 上下文) -> tuple[int | None, int | None]:
        try:
            状态 = 上下文.数据库.获取最新完整状态()
            资源 = (状态.状态数据 or {}).get("家乡资源")
            if not isinstance(资源, dict):
                return None, None
            if any(字段 not in 资源 for 字段 in ("金币", "圣水")):
                return None, None
            资源 = dict(资源)
            上限 = getattr(self, "_余额上限", None) or {}
            for 字段, 值 in 上限.items():
                try:
                    if 字段 in 资源 and int(资源[字段] or 0) > int(值):
                        if callable(getattr(上下文, "置脚本状态", None)):
                            上下文.置脚本状态(
                                f"刷墙余额：资源栏{字段}读数 {int(资源[字段]):,} 还没扣掉刚才的花费，"
                                f"按本批账本 {int(值):,} 算"
                            )
                        资源[字段] = max(0, int(值))
                except (TypeError, ValueError):
                    continue
            self._最近原始余额 = {"金币": 资源.get("金币"), "圣水": 资源.get("圣水")}
            from 模块.资源分配 import 分配资源, 读取预算档案
            from 模块 import 刷墙工人
            档 = 读取预算档案(上下文)
            预算 = 分配资源(档 if isinstance(档, dict) else {}, 资源,
                          资源.get("储罐参考上限") or {}, getattr(上下文, "账号模式", None),
                          给工人留底=self._要给工人留底(上下文), 王先不留=刷墙工人.王先不留(上下文))
            if getattr(self, "_预算日志", None) != 预算["说明"] and callable(getattr(上下文, "置脚本状态", None)):
                self._预算日志 = 预算["说明"]
                上下文.置脚本状态(预算["说明"])
            self._升级缺资源 = 预算["需要攒资源"]
            可用 = dict(预算["刷墙可用"])
            from 模块 import 吩咐

            for 币, 留 in 吩咐.要留的(资源).items():       # 你点名要先升的，钱先给它留着
                if 币 in 可用 and 可用[币] is not None:
                    可用[币] = max(0, min(int(可用[币]), int(资源.get(币) or 0) - 留))
            return 可用["金币"], 可用["圣水"]
        except (AttributeError, KeyError, TypeError, ValueError):
            return None, None

    def 记录墙体扫描状态(self, 上下文, 墙体记录):
        上下文.刷墙墙体记录 = list(墙体记录)
        try:
            上下文.数据库.更新状态(
                "城墙识别",
                {"墙体": 墙体记录, "说明": "本轮可见墙段的位置、等级和升级状态"},
            )
        except Exception:
            # 状态记录失败不应阻断实际升级。
            记录当前异常()

    def 执行最低等级墙(self, 上下文, 墙体记录) -> bool:
        """重新选中最低等级墙段，二次确认后只点击一次升级入口。"""
        当前金币, 当前圣水 = self.获取当前墙体资源(上下文)
        候选记录 = self.选择最低等级墙段(墙体记录)
        if not 候选记录:
            return False

        for 记录 in 候选记录:
            x, y = 记录["坐标"]
            if 记录.get("状态") == "资源不足":
                self._标记资源不足并返回主世界(
                    上下文,
                    f"最低等级墙段{x},{y}（{记录.get('等级') or '未知'}级）资源不足",
                )
                return False
            if 记录.get("状态") != "可升级":
                上下文.置脚本状态(f"墙段{x},{y}状态为{记录.get('状态') or '未知'}，切换下一个候选墙段")
                continue
            上下文.置脚本状态(
                f"选择最低等级墙段{x},{y}（{记录.get('等级') or '未知'}级），二次确认升级"
            )
            if 上下文.点击(x, y, 延时=180, 是否精确点击=True) is False:
                上下文.置脚本状态(
                    f"最低等级墙段{x},{y}二次选择点击未被安全输入层接受"
                )
                return False
            if not self._候选点击后确认主世界(上下文):
                return False
            最新OCR = []
            最新状态 = {"状态": "待确认"}
            # 点击墙段后面板有短暂动画；只重新读取画面，不重复点击墙段。
            # 这样既能等到真实面板出现，也能避免把主世界 OCR 误判成升级面板。
            for 面板重试次数 in range(3):
                上下文.脚本延时(
                    self.墙体点击后等待毫秒 if 面板重试次数 == 0 else 300
                )
                最新OCR = self.执行OCR识别(上下文)
                最新状态 = self.解析城墙状态(最新OCR, 当前金币, 当前圣水)
                if 最新状态["状态"] in {"已满级", "资源不足", "可升级"}:
                    break
                if 面板重试次数 < 2:
                    上下文.置脚本状态(
                        f"墙段{x},{y}面板未稳定，第{面板重试次数 + 1}次重试OCR"
                    )
            if 最新状态["状态"] == "已满级":
                上下文.置脚本状态(f"墙段{x},{y}已满级，切换下一个最低等级墙段")
                continue
            if 最新状态["状态"] == "资源不足":
                self._标记资源不足并返回主世界(
                    上下文,
                    f"墙段{x},{y}资源不足",
                )
                return False
            if 最新状态["状态"] != "可升级":
                上下文.置脚本状态(f"墙段{x},{y}未确认升级入口，切换下一个候选墙段")
                continue

            成功 = self.执行升级(
                上下文,
                x - 10,
                y - 10,
                x + 10,
                y + 10,
                已选中=True,
                OCR结果=最新OCR,
            )
            if 成功:
                self.记录城墙升级提交(
                    上下文,
                    x,
                    y,
                    最新状态.get("等级"),
                )
                return True
            if getattr(上下文, "刷墙安全中止", False):
                上下文.置脚本状态(
                    "城墙升级触发宝石安全中止，本轮不再重试墙段，避免重复点击"
                )
                return False
            if getattr(上下文, "页面恢复失败", False):
                上下文.置脚本状态(
                    "城墙升级后的页面未恢复，本轮不再继续点击墙段"
                )
                return False

        return False

    def 记录城墙升级提交(self, 上下文, x, y, 升级前等级):
        """记录已通过确认页的提交结果，避免把“点击”误报成“完成”。

        城墙升级提交后会进入计时状态，升级后的等级不能在同一帧安全地
        伪造为已完成。因此这里同时保存升级前等级和可推导的预计等级，
        并使用“已提交升级”这一明确状态，下一轮扫描再以真实 OCR 校正。
        """
        try:
            旧等级 = int(升级前等级)
        except (TypeError, ValueError):
            旧等级 = None
        记录 = {
            "坐标": [int(x), int(y)],
            "升级前等级": 旧等级,
            "升级后预期等级": (旧等级 + 1) if 旧等级 is not None else None,
            "状态": "已提交升级",
        }
        try:
            上下文.数据库.更新状态(
                "城墙升级记录",
                记录,
            )
        except Exception:
            # 状态持久化失败不能回滚游戏内已经确认的提交，也不能触发
            # 第二次点击；下一轮扫描会重新从画面确认墙体等级。
            记录当前异常()
        if 旧等级 is None:
            上下文.置脚本状态(
                f"城墙升级已提交：位置{x},{y}，升级前等级未知；下一轮用OCR复核"
            )
        else:
            上下文.置脚本状态(
                f"城墙升级已提交：位置{x},{y}，{旧等级}级→预计{旧等级 + 1}级；下一轮用OCR复核"
            )

    @staticmethod
    def 解析OCR坐标(坐标点列表, 偏移=(0, 0)) -> tuple[int, int, int, int]:
        """把 OCR 四边形坐标转成稳定的绝对包围框。"""
        if not 坐标点列表 or len(坐标点列表) < 2:
            raise ValueError("OCR 坐标为空")
        所有x = [int(点[0]) for 点 in 坐标点列表]
        所有y = [int(点[1]) for 点 in 坐标点列表]
        偏移x, 偏移y = int(偏移[0]), int(偏移[1])
        左上x = max(0, min(800, min(所有x) + 偏移x))
        左上y = max(0, min(600, min(所有y) + 偏移y))
        右下x = max(左上x + 1, min(800, max(所有x) + 偏移x))
        右下y = max(左上y + 1, min(600, max(所有y) + 偏移y))
        return 左上x, 左上y, 右下x, 右下y

    def 生成城墙候选点(self, 屏幕图像: np.ndarray) -> list[tuple[int, int]]:
        """从村庄画面提取墙段候选点。

        城墙在不同等级下颜色会变化，因此不依赖单一模板；使用金色/灰色
        边缘和等距去重生成候选，真正是否为墙由点击后的 OCR 再确认。
        """
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim != 3:
            return []
        高度, 宽度 = 屏幕图像.shape[:2]
        if 高度 < 80 or 宽度 < 120:
            return []

        区域左, 区域上, 区域右, 区域下 = self.墙体搜索区域
        区域右 = min(区域右, 宽度)
        区域下 = min(区域下, 高度)
        if 区域右 <= 区域左 or 区域下 <= 区域上:
            return []
        裁剪 = 屏幕图像[区域上:区域下, 区域左:区域右]
        hsv图像 = cv2.cvtColor(裁剪, cv2.COLOR_BGR2HSV)

        # 兼容常见灰黑墙体和金色墙顶；只用于排序，不直接判定墙。
        金色掩码 = cv2.inRange(
            hsv图像,
            # 绿色草地在 HSV 中也接近 40°；收窄色相并提高饱和度，
            # 避免整片地图被当作“金色墙顶”。
            np.array([8, 90, 80], dtype=np.uint8),
            np.array([35, 255, 255], dtype=np.uint8),
        )
        灰色掩码 = cv2.inRange(
            hsv图像,
            np.array([0, 0, 28], dtype=np.uint8),
            np.array([179, 145, 205], dtype=np.uint8),
        )
        # 高等级城墙在国际服常见蓝紫色/青色外沿，不能只靠旧的
        # 金色/灰色掩码，否则 Hough 会更偏向建筑和资源图标的边缘。
        蓝紫色掩码 = cv2.inRange(
            hsv图像,
            np.array([88, 55, 42], dtype=np.uint8),
            np.array([179, 255, 235], dtype=np.uint8),
        )
        灰度 = cv2.cvtColor(裁剪, cv2.COLOR_BGR2GRAY)
        边缘 = cv2.Canny(灰度, 60, 170)
        线性掩码 = cv2.bitwise_or(边缘, 金色掩码)
        线性掩码 = cv2.bitwise_or(
            线性掩码,
            cv2.Canny(蓝紫色掩码, 40, 120),
        )
        线性掩码 = cv2.morphologyEx(
            线性掩码,
            cv2.MORPH_CLOSE,
            cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)),
        )
        线段列表 = cv2.HoughLinesP(
            线性掩码,
            1,
            np.pi / 180,
            threshold=14,
            minLineLength=16,
            maxLineGap=5,
        )
        # 蓝紫墙沿在建筑遮挡下通常只有短而断续的边缘；单独用较低
        # 阈值再跑一次颜色边缘 Hough，随后仍统一按距离去重和 OCR
        # 确认，避免把短墙段直接丢在综合线段阈值之外。
        彩色线段列表 = cv2.HoughLinesP(
            cv2.Canny(蓝紫色掩码, 40, 120),
            1,
            np.pi / 180,
            threshold=8,
            minLineLength=18,
            maxLineGap=8,
        )
        if 彩色线段列表 is not None:
            if 线段列表 is None:
                线段列表 = 彩色线段列表
            else:
                线段列表 = np.concatenate((线段列表, 彩色线段列表), axis=0)
        候选评分 = []
        if 线段列表 is not None:
            for 线段 in 线段列表[:, 0]:
                x1, y1, x2, y2 = [int(值) for 值 in 线段]
                长度 = math.hypot(x2 - x1, y2 - y1)
                角度 = abs(math.degrees(math.atan2(y2 - y1, x2 - x1))) % 180
                # 等距视角下的墙线通常是斜线；过滤水平文字和竖直 UI。
                if 长度 < 16 or not (18 <= 角度 <= 72 or 108 <= 角度 <= 162):
                    continue
                # 墙段经常被建筑或树木遮住，线段两端附近比中点更容易
                # 落在可点击的墙块上；增加采样位置，但仍由后续 OCR
                # 确认，不能直接把边缘当成墙。
                for 比例 in (0.20, 0.35, 0.50, 0.65, 0.80):
                    x = round(x1 + (x2 - x1) * 比例) + 区域左
                    y = round(y1 + (y2 - y1) * 比例) + 区域上
                    半径 = 6
                    局部金色 = 金色掩码[
                        max(0, y - 区域上 - 半径):min(区域下 - 区域上, y - 区域上 + 半径 + 1),
                        max(0, x - 区域左 - 半径):min(区域右 - 区域左, x - 区域左 + 半径 + 1),
                    ]
                    局部灰色 = 灰色掩码[
                        max(0, y - 区域上 - 半径):min(区域下 - 区域上, y - 区域上 + 半径 + 1),
                        max(0, x - 区域左 - 半径):min(区域右 - 区域左, x - 区域左 + 半径 + 1),
                    ]
                    局部蓝紫色 = 蓝紫色掩码[
                        max(0, y - 区域上 - 半径):min(区域下 - 区域上, y - 区域上 + 半径 + 1),
                        max(0, x - 区域左 - 半径):min(区域右 - 区域左, x - 区域左 + 半径 + 1),
                    ]
                    金色比例 = float(np.count_nonzero(局部金色)) / max(1, 局部金色.size)
                    灰色比例 = float(np.count_nonzero(局部灰色)) / max(1, 局部灰色.size)
                    蓝紫色比例 = float(np.count_nonzero(局部蓝紫色)) / max(1, 局部蓝紫色.size)
                    # 降低长度权重，避免长建筑边缘长期霸占前 12 个点；
                    # 墙顶的颜色/纹理证据优先，同时保留足够长的线段。
                    评分 = (
                        长度 * 0.32
                        + 金色比例 * 100
                        + 灰色比例 * 30
                        # 当前国际服高等级城墙的蓝紫外沿是最有区分度的
                        # 证据，权重高于建筑长度和泛金色装饰。
                        + 蓝紫色比例 * 180
                    )
                    候选评分.append((评分, x, y))

        候选评分.sort(reverse=True)
        结果 = []
        # 仅按分数取前 12 个点时，候选可能全部集中在一个建筑边缘，
        # 导致真实墙段所在区域完全没有机会被点击。第一遍按 3×3
        # 空间网格取每格最佳点，第二遍再按分数补齐，特意保留 3 个
        # 名额给同一网格内相邻的墙段，既控制 OCR 次数，又避免真实墙
        # 与建筑边缘落在同一格时被唯一候选遮掉；最终仍必须经过城墙
        # OCR 安全确认。
        网格列数, 网格行数 = 3, 3
        已覆盖网格 = set()
        区域宽度 = max(1, 区域右 - 区域左)
        区域高度 = max(1, 区域下 - 区域上)

        def 添加候选(x, y, 网格键=None):
            if not (区域左 <= x < 区域右 and 区域上 <= y < 区域下):
                return False
            if any(左 <= x < 右 and 上 <= y < 下 for 左, 上, 右, 下 in self.墙体搜索禁区):
                return False
            if any((x - 旧x) ** 2 + (y - 旧y) ** 2 < 16 ** 2 for 旧x, 旧y in 结果):
                return False
            结果.append((x, y))
            if 网格键 is not None:
                已覆盖网格.add(网格键)
            return True

        for _, x, y in 候选评分:
            网格x = min(
                网格列数 - 1,
                max(0, int((x - 区域左) * 网格列数 / 区域宽度)),
            )
            网格y = min(
                网格行数 - 1,
                max(0, int((y - 区域上) * 网格行数 / 区域高度)),
            )
            网格键 = (网格x, 网格y)
            if 网格键 in 已覆盖网格:
                continue
            if 添加候选(x, y, 网格键) and len(结果) >= self.墙体搜索每轮最大候选数:
                break

        if len(结果) < self.墙体搜索每轮最大候选数:
            for _, x, y in 候选评分:
                if 添加候选(x, y) and len(结果) >= self.墙体搜索每轮最大候选数:
                    break

        # 低画质/缩放状态下 Hough 可能没有稳定直线，改用角点作为保底；
        # 这些点仍然必须经过点击后的“城墙” OCR 确认，不会直接升级。
        if not 结果:
            角点列表 = cv2.goodFeaturesToTrack(
                灰度,
                maxCorners=self.墙体搜索每轮最大候选数 * 2,
                qualityLevel=0.02,
                minDistance=18,
                blockSize=5,
            )
            if 角点列表 is not None:
                for 角点 in 角点列表:
                    x = int(round(float(角点[0][0]))) + 区域左
                    y = int(round(float(角点[0][1]))) + 区域上
                    if 区域左 <= x < 区域右 and 区域上 <= y < 区域下:
                        结果.append((x, y))
                    if len(结果) >= self.墙体搜索每轮最大候选数:
                        break

        return 结果

    @classmethod
    def 解析建造菜单城墙条目(
        cls,
        ocr结果,
        偏移=(0, 0),
        *,
        仅限明确城墙词: bool = False,
    ) -> list[dict]:
        """从“建筑和英雄”列表 OCR 中找出城墙分组条目。

        城墙名称常被 OCR 读成“城X207”“诚×108”，首字不可靠；主世界城墙是唯一
        以几十上百个为一组出现的建筑，因此默认可用“×数量≥15”兜底。当
        ``仅限明确城墙词=True`` 时，必须由 OCR 明确识别出城墙关键词（城墙/城牆/
        围墙/wall），避免误命中邻近建筑条目。点击坐标严格取该条目自身 OCR
        文本框的精确几何中心，费用取条目下方同一行的数字，按费用从低到高排序。
        """
        偏移x, 偏移y = 偏移
        文本项 = []
        for 项 in ocr结果 or []:
            if len(项) < 2:
                continue
            try:
                框 = 项[0]
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                if not xs or not ys:
                    continue
                min_x, max_x = min(xs) + 偏移x, max(xs) + 偏移x
                min_y, max_y = min(ys) + 偏移y, max(ys) + 偏移y
                中心x = (min_x + max_x) / 2.0
                中心y = (min_y + max_y) / 2.0
            except (TypeError, ValueError, ZeroDivisionError, IndexError):
                continue
            文本项.append(
                (
                    str(项[1] or "").replace(" ", ""),
                    中心x,
                    中心y,
                    (round(min_x), round(min_y), round(max_x), round(max_y)),
                )
            )
        from 任务流程.建筑升级.升级安全识别 import _规范文本
        规范危险词 = tuple(_规范文本(词) for 词 in cls.建造菜单危险词)
        条目 = []

        def 还没摆出来(x, y):
            """「[新] 城墙×10　免费」点下去是摆放新墙，不是升级；认名字下面的「新」和价格栏的「免费」。"""
            return any(
                (len(文) <= 3 and "新" in 文 and abs(a - x) <= 48 and 4 <= b - y <= 34)
                or (_规范文本(文) in ("免费", "免費") and a - x >= 80 and 0 <= b - y <= 34)
                for 文, a, b, _框 in 文本项
            )

        for 文本, x, y, 边界框 in 文本项:
            规范文本 = _规范文本(文本)
            if any(词 and 词 in 规范文本 for 词 in 规范危险词):
                continue
            清洗文本 = 文本
            for 排除词 in cls.建造菜单城墙排除词:
                清洗文本 = 清洗文本.replace(排除词, "")
            小写文本 = 清洗文本.lower()
            命中城墙关键词 = any(词 in 小写文本 for 词 in cls.墙体关键词)
            匹配 = re.search(r"[×xX]\s*(\d{1,4})$", 文本)
            数量 = int(匹配.group(1)) if 匹配 else None
            # 1. 名称明确包含“城墙/城牆/围墙/wall”时，解除残墙 < 15 块的硬门槛；
            # 2. 非严格模式下 OCR 把“城墙”错读成“驰/诚”等时，仍可用“×数量 ≥ 15”兜底识别。
            if not 命中城墙关键词:
                if 仅限明确城墙词 or 数量 is None or 数量 < cls.建造菜单城墙最少数量:
                    continue
            if 还没摆出来(x, y):
                continue
            费用 = None
            for 其它文本, _其它x, 其它y, _其它框 in 文本项:
                if 0 < 其它y - y <= 40:
                    数值 = cls.OCR文本数字(其它文本)
                    if 数值 is not None and 数值 >= 1000:
                        费用 = 数值
                        break
            条目.append({
                "文本": 文本,
                "数量": 数量 if 数量 is not None else 1,
                "坐标": (round(x), round(y)),
                "框": 边界框,
                "费用": 费用,
            })
        return sorted(条目, key=lambda 项: (项["费用"] is None, 项["费用"] or 0))

    def _获取建造菜单最新画面(self, 上下文):
        return self._公共_获取建造菜单最新画面(上下文)

    def _提取建造菜单ROI(self, 图像):
        return self._公共_提取建造菜单ROI(图像)

    def _等待建造菜单静止(
        self,
        上下文,
        *,
        初始等待毫秒: int = 350,
        最大复检次数: int = 4,
        复检间隔毫秒: int = 180,
        静止阈值: float = 1.5,
    ) -> bool:
        return self._公共_等待建造菜单静止(
            上下文,
            初始等待毫秒=初始等待毫秒,
            最大复检次数=最大复检次数,
            复检间隔毫秒=复检间隔毫秒,
            静止阈值=静止阈值,
            保活说明="刷墙建造菜单等待静止",
        )

    def _识别建造菜单(self, 上下文, *, 屏幕图像=None) -> list:
        return self._公共_识别建造菜单(
            上下文,
            屏幕图像=屏幕图像,
            失败日志前缀="建造菜单OCR失败",
        )

    def _点击建造菜单安全点(self, 上下文, x: int, y: int, 延时: int = 700) -> bool:
        return self._公共_点击建造菜单安全点(上下文, x, y, 延时=延时)

    def _快速滑动建造菜单(
        self,
        上下文,
        起点坐标: tuple[int, int],
        终点坐标: tuple[int, int],
        时长毫秒: int = 420,
    ) -> None:
        self._公共_快速滑动建造菜单(
            上下文,
            起点坐标,
            终点坐标,
            时长毫秒=时长毫秒,
            保活说明="刷墙建造菜单等待静止",
        )

    def _确认建造菜单条目稳定(
        self,
        上下文,
        条目列表: list[dict],
        *,
        静止阈值: float = 1.5,
    ) -> list[dict]:
        return self._公共_确认建造菜单条目稳定(
            上下文,
            条目列表,
            解析函数=self.解析建造菜单城墙条目,
            静止阈值=静止阈值,
            保活说明="刷墙建造菜单等待静止",
        )

    def _定位建造菜单关闭点(self, 上下文, ocr结果) -> tuple[int, int] | None:
        return self._公共_定位建造菜单关闭点(上下文, ocr结果)

    def _关闭建造菜单(self, 上下文) -> None:
        self._公共_关闭建造菜单(
            上下文,
            关闭延时=700,
            ESC说明="关闭主世界建造菜单",
        )

    @classmethod
    def _读取墙组滑动记忆(cls, 上下文) -> int:
        if not cls.启用墙组滑动记忆:
            return 0
        try:
            次数 = int(getattr(上下文, "_主世界墙组滑动次数", 0) or 0)
        except (TypeError, ValueError):
            return 0
        # 只预滑到“前一屏”，留一屏给 OCR 确认，避免刚好滑过头。
        return max(0, min(cls.建造菜单最大滑动次数, 次数) - 1)

    def 通过建造菜单选中城墙(self, 上下文) -> bool:
        """MAA 式：右下“建造”→列表里找城墙分组→点击后游戏自动选中一段墙。

        成功时城墙面板已经打开（建造菜单已关闭），可直接 OCR 和升级。
        点击城墙分组只会选中墙段；其它建筑条目会直接弹出升级确认框，
        所以只点击按关键词或数量确认是城墙分组的条目。
        """
        上下文.置脚本状态("刷墙：打开右下角建造菜单查找城墙")
        self._公共_重置建造菜单中断()
        点到 = 上下文.点击(*self.建造按钮, 延时=1000, 是否精确点击=True) is not False
        if not 点到:
            # 12/22 20:50：菜单滑出来那一瞬间被认成「战斗结算」，点击算没成，其实菜单已经开了。
            # 过了结算保护的 2.5 秒再看一眼，开着就接着用。
            上下文.脚本延时(2600)
        结果 = self._识别建造菜单(上下文)
        if self._公共_检测建造菜单中断弹窗(上下文):
            return False
        if not 点到 and not self._建造菜单任意标签已打开(结果):
            return False
        if not self._建造菜单任意标签已打开(结果):
            上下文.置脚本状态("建造菜单未确认打开，改用地图扫描城墙")
            return False
        if not self._确认建造菜单目标标签(结果, "建筑和英雄"):
            from 任务流程.世界跳转.新版界面坐标 import 获取建造菜单标签坐标

            建筑标签 = 获取建造菜单标签坐标("建筑和英雄", 夜世界=False)
            if 建筑标签 is not None and 上下文.点击(建筑标签[0], 建筑标签[1], 延时=700, 是否精确点击=True) is not False:
                结果 = self._识别建造菜单(上下文)
            if not self._确认建造菜单目标标签(结果, "建筑和英雄"):
                上下文.置脚本状态("建造菜单未停在建筑和英雄标签，安全关闭并改用地图扫描城墙")
                self._关闭建造菜单(上下文)
                return False
        最新帧 = self._公共_获取建造菜单最新画面(上下文)
        if self._建造菜单过滤器已激活(最新帧, 结果):
            上下文.置脚本状态("检测到主世界建造菜单过滤器处于激活态，安全关闭并改用地图扫描城墙")
            self._关闭建造菜单(上下文)
            return False
        上次文本 = None
        保活 = getattr(上下文, "保活心跳", None)
        停止事件 = getattr(上下文, "停止事件", None)
        # rc183：记住上次在第几次滑动后看到城墙分组，先不做 OCR 直接快速滑到
        # 前一屏（每屏 OCR 约 2-3 秒，实机滚动 19-39 秒/块）。位置变了（滑过头）
        # 就向上回滚重新逐屏扫描；只影响“看哪一屏”，点击前的条目解析/稳定
        # 复核/危险词检查完全不变。
        预滑次数 = self._读取墙组滑动记忆(上下文)
        if 预滑次数 and self.解析建造菜单城墙条目(结果):
            预滑次数 = 0
        if 预滑次数 > 0:
            上下文.置脚本状态(f"刷墙：按上次位置先快速滑动建造菜单 {预滑次数} 屏再识别")
            for _ in range(预滑次数):
                if 停止事件 is not None and 停止事件.is_set():
                    return False
                self._快速滑动建造菜单(上下文, (692, 500), (692, 140), 时长毫秒=420)
            if self._公共_检测建造菜单中断弹窗(上下文):
                return False
            结果 = self._识别建造菜单(上下文)
        已回滚 = 预滑次数 <= 0
        本次滑动次数 = 预滑次数
        if 预滑次数 > 0 and not self.解析建造菜单城墙条目(结果):
            # rc183 实机 H183F：快速滑动的惯性距离不稳定，记忆位置时多时少。
            # 滑过头时旧逻辑一路滑到列表底部、再甩回顶部重新逐屏扫描（实测多花
            # 约 77 秒）。先向上逐屏回看（最多预滑屏数），找不到再从当前位置
            # 继续向下正常扫描；只改“看哪一屏”，点击前复核完全不变。
            # 记忆只预滑到“前一屏”，正常情况下再向下一屏就能看到墙组。
            self._快速滑动建造菜单(上下文, (692, 500), (692, 140), 时长毫秒=420)
            本次滑动次数 += 1
            if self._公共_检测建造菜单中断弹窗(上下文):
                return False
            结果 = self._识别建造菜单(上下文)
        if 预滑次数 > 0 and not self.解析建造菜单城墙条目(结果):
            上下文.置脚本状态("刷墙：记忆位置附近没有城墙分组，先向上逐屏回看")
            上一屏 = 菜单文字(结果)
            for _ in range(预滑次数 + 1):
                if 停止事件 is not None and 停止事件.is_set():
                    return False
                self._快速滑动建造菜单(上下文, (692, 140), (692, 500), 时长毫秒=420)
                本次滑动次数 -= 1
                if self._公共_检测建造菜单中断弹窗(上下文):
                    return False
                结果 = self._识别建造菜单(上下文)
                if self.解析建造菜单城墙条目(结果):
                    break
                当前屏 = 菜单文字(结果)
                if 当前屏 == 上一屏:
                    break
                上一屏 = 当前屏
            已回滚 = True
            本次滑动次数 = max(0, 本次滑动次数)
        for _次数 in range(self.建造菜单最大滑动次数 * 2 + 2):
            if 停止事件 is not None and 停止事件.is_set():
                return False
            if callable(保活):
                保活("刷墙建造菜单搜索")
            # 每轮（含滑动后的新帧）先排除断线/维护弹窗，命中立即中止。
            if self._公共_检测建造菜单中断弹窗(上下文):
                return False
            条目 = self.解析建造菜单城墙条目(结果)
            if 条目:
                # 低等级墙通常紧跟在后面；城墙条目贴近列表底部时再小幅
                # 上移一次，确保同时看到所有城墙分组后再选最便宜的。
                # 滑动后必须用最新鲜一帧重新 OCR，绝不沿用滚动前的旧坐标。
                if max(项["坐标"][1] for 项 in 条目) > 470:
                    self._快速滑动建造菜单(上下文, (692, 420), (692, 280), 时长毫秒=350)
                    结果 = self._识别建造菜单(上下文)
                    条目 = self.解析建造菜单城墙条目(结果)
                    if not 条目:
                        上次文本 = 菜单文字(结果)
                        continue
                条目 = self._确认建造菜单条目稳定(上下文, 条目)
                if not 条目:
                    上次文本 = 菜单文字(结果)
                    continue
                目标 = 条目[0]
                from 任务流程.建筑升级.升级安全识别 import _规范文本
                目标规范文本 = _规范文本(目标.get("文本", ""))
                if any(_规范文本(词) in 目标规范文本 for 词 in self.建造菜单危险词 if _规范文本(词)):
                    上下文.置脚本状态("建造菜单候选命中危险词，取消点击")
                    self._关闭建造菜单(上下文)
                    return False
                from 模块 import 刷墙工人

                刷墙工人.翻到墙(getattr(上下文, "数据库", None))
                上下文.置脚本状态(
                    f"建造菜单找到城墙分组：{'、'.join(项['文本'] for 项 in 条目)}；"
                    f"选择费用最低的 {目标['文本']}（{目标['费用'] or '费用未知'}，坐标={目标['坐标']}）"
                )
                if 目标.get("费用"):
                    self._自动更新最低刷墙门槛(上下文, 目标.get("费用"), 目标.get("费用"))
                if not self._点击建造菜单安全点(上下文, *目标["坐标"], 延时=1200):
                    return False
                上下文._主世界墙组滑动次数 = int(本次滑动次数)
                self._关闭建造菜单(上下文)
                return True
            当前文本 = 菜单文字(结果)
            if 当前文本 == 上次文本:
                if not 已回滚:
                    已回滚 = True
                    上下文._主世界墙组滑动次数 = 0
                    上下文.置脚本状态("刷墙：按记忆位置未找到城墙分组，回滚到列表顶部重新逐屏扫描")
                    for _ in range(预滑次数 + 2):
                        if 停止事件 is not None and 停止事件.is_set():
                            return False
                        self._快速滑动建造菜单(上下文, (692, 140), (692, 500), 时长毫秒=420)
                    本次滑动次数 = 0
                    上次文本 = None
                    结果 = self._识别建造菜单(上下文)
                    continue
                break
            if 本次滑动次数 >= self.建造菜单最大滑动次数 and 已回滚:
                break
            上次文本 = 当前文本
            self._快速滑动建造菜单(上下文, (692, 500), (692, 140), 时长毫秒=420)
            本次滑动次数 += 1
            结果 = self._识别建造菜单(上下文)
        # 12/25 10:42 新号的墙刚好全刷完：改去地图上乱点着找，点到左上角的头像弹了窗，停进待命。
        # 小村子的菜单只有一两页，档案里墙都到顶的更不用说：翻到底没有就是没有，不去扫地图。
        self._菜单翻完没墙 = self._墙多半都满了()
        上下文.置脚本状态("建造菜单从头翻到底都没有城墙：" + (
            "这一本的墙都升满了，半小时后再看" if self._菜单翻完没墙 else "可能漏看了，改用地图扫描"))
        from 模块 import 刷墙工人

        刷墙工人.没翻到墙(getattr(上下文, "数据库", None))
        self._关闭建造菜单(上下文)
        return False

    @staticmethod
    def _等待底部操作条稳定(
        上下文,
        最多检测次数: int = 4,
        间隔毫秒: int = 160,
        稳定阈值: float = 3.0,
    ) -> bool:
        """选墙后等待底部操作条滑入动画静止，避免点击仍在移动的按钮。"""
        op = getattr(上下文, "op", None)
        取图 = getattr(op, "获取屏幕图像cv", None)
        if not callable(取图):
            return True
        延时 = getattr(上下文, "脚本延时", None)
        上一帧 = None
        for _ in range(max(2, int(最多检测次数))):
            try:
                try:
                    当前帧 = 取图(220, 420, 680, 565, 强制刷新=True)
                except TypeError:
                    当前帧 = 取图(220, 420, 680, 565)
            except Exception:
                记录当前异常()
                return True
            if not isinstance(当前帧, np.ndarray) or 当前帧.size == 0:
                return True
            if 上一帧 is not None and 上一帧.shape == 当前帧.shape:
                差异 = float(
                    np.mean(
                        np.abs(
                            当前帧.astype(np.float32) - 上一帧.astype(np.float32)
                        )
                    )
                )
                if 差异 < float(稳定阈值):
                    return True
            上一帧 = 当前帧
            if callable(延时):
                try:
                    延时(间隔毫秒)
                except Exception:
                    记录当前异常()
        return False

    def _核验OCR回退资源按钮(
        self,
        上下文,
        资源类型: str,
        候选点: tuple[int, int],
        费用框: tuple[int, int, int, int] | None = None,
        OCR结果=None,
    ) -> tuple[bool, tuple[int, int], str]:
        """对 OCR 仅靠费用框 y2+38 偏移推算出的按钮做图标/色块二次核验，严禁点空或点城墙戒指。"""
        cx, cy = int(候选点[0]), int(候选点[1])
        # 1. 严禁触碰城墙戒指 / 壁垒之戒入口
        for 识别项 in OCR结果 or []:
            if len(识别项) < 2:
                continue
            文本 = self._规范OCR文本(识别项[1])
            if not any(词 in 文本 for 词 in ("戒指", "壁垒", "壁壘", "ring")):
                continue
            try:
                rx1, ry1, rx2, ry2 = self.解析OCR坐标(识别项[0])
            except Exception:
                记录当前异常()
                continue
            if abs(((rx1 + rx2) // 2) - cx) <= 70 and 380 <= ((ry1 + ry2) // 2) <= 550:
                return False, (0, 0), "命中城墙戒指禁区"

        # 2. 截取按钮卡片邻域做资源图标低阈值复核或资源色块核验
        op = getattr(上下文, "op", None)
        取图 = getattr(op, "获取屏幕图像cv", None)
        if not callable(取图):
            return False, (0, 0), "无法截取按钮区域"
        try:
            全图 = 取图(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            全图 = None
        if not isinstance(全图, np.ndarray) or 全图.ndim < 3 or 全图.shape[0] < 520 or 全图.shape[1] < 660:
            return False, (0, 0), "截图无效"

        高, 宽 = 全图.shape[:2]
        上 = max(0, min(cy - 65, (费用框[1] - 10) if 费用框 else cy - 65))
        下 = min(高, cy + 36)
        左 = max(0, cx - 50)
        右 = min(宽, cx + 50)
        if 右 <= 左 or 下 <= 上:
            return False, (0, 0), "候选区域越界"
        卡片图 = 全图[上:下, 左:右]

        # 2a. 低阈值模板复核（0.55），命中直接确认并微调中心
        金币模板, 圣水模板 = self.获取城墙升级资源模板()
        目标模板 = 金币模板 if 资源类型 == "金币" else 圣水模板
        模板引擎 = getattr(self, "模板识别", None)
        if 模板引擎 is not None and callable(getattr(模板引擎, "执行匹配", None)):
            try:
                命中, (tx, ty), 分数 = 模板引擎.执行匹配(卡片图, 目标模板, 0.55)
                if 命中 and float(分数 or 0.0) >= 0.55:
                    修正点 = (
                        min(650, max(340, 左 + int(tx) - 20)),
                        min(520, max(460, 上 + int(ty) + 26)),
                    )
                    return True, 修正点, f"图标复核({float(分数):.2f})"
            except Exception:
                记录当前异常()

        # 2b. 资源色块核验（金币=黄/金，圣水=紫/品红）
        hsv = cv2.cvtColor(卡片图, cv2.COLOR_BGR2HSV)
        if 资源类型 == "金币":
            掩码 = cv2.inRange(
                hsv,
                np.array([12, 75, 110], dtype=np.uint8),
                np.array([42, 255, 255], dtype=np.uint8),
            )
        else:
            掩码 = cv2.inRange(
                hsv,
                np.array([125, 65, 95], dtype=np.uint8),
                np.array([170, 255, 255], dtype=np.uint8),
            )
        色块占比 = float(np.count_nonzero(掩码)) / max(1, 掩码.size)
        if 色块占比 >= 0.03:
            return True, (cx, cy), f"色块复核({色块占比:.3f})"
        if 费用框 is not None:
            # 现在的卡片上资源图标很小，只占整张卡 1%~2%；直接看费用数字右边那一小块。
            _, 费上, 费右, 费下 = 费用框
            图标 = 掩码[max(0, 费上 - 4 - 上):max(0, 费下 + 4 - 上), max(0, 费右 - 12 - 左):max(0, 费右 + 14 - 左)]
            图标占比 = float(np.count_nonzero(图标)) / max(1, 图标.size)
            if 图标占比 >= 0.10:
                return True, (cx, cy), f"费用旁图标复核({图标占比:.2f})"
        return False, (0, 0), f"未检出{资源类型}按钮色块/图标({色块占比:.3f})"

    def _尝试选择整行升级(
        self,
        上下文,
        ocr结果,
        墙体状态: dict,
        当前金币: int,
        当前圣水: int,
    ) -> list | None:
        """批量刷墙且余粮充裕（默认够十块，提速模式够四块）时，安全点击「选择整行」一次升一整排城墙。

        任何校验不通过均返回 None（不强点、不碰宝石/城墙戒指），由调用方退回单块升级。
        """
        if not getattr(self, "_批内延迟复位视距", False):
            return None
        if getattr(上下文, "_本批禁用选择整行", False):
            return None
        费用们 = [f for f in (墙体状态.get("金币费用"), 墙体状态.get("圣水费用")) if f and int(f) > 0]
        if not 费用们:
            return None
        单块费用 = min(int(f) for f in 费用们)
        提速 = getattr(getattr(上下文, "设置", None), "批量刷墙提速", False) is True
        if max(int(当前金币 or 0), int(当前圣水 or 0)) < 单块费用 * (4 if 提速 else 10):
            return None

        整行点 = None
        for 识别项 in ocr结果 or []:
            if len(识别项) < 2:
                continue
            文 = self._规范OCR文本(识别项[1])
            if not any(词 in 文 for 词 in ("选择整行", "選擇整行", "selectrow")):
                continue
            try:
                x1, y1, x2, y2 = self.解析OCR坐标(识别项[0])
            except Exception:
                记录当前异常()
                continue
            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
            if 240 <= cx <= 420 and 465 <= cy <= 535:
                整行点 = (cx, cy)
                break
        if 整行点 is None:
            return None

        点击 = getattr(上下文, "点击", None)
        if not callable(点击):
            return None
        if 点击(整行点[0], 整行点[1], 延时=650, 是否精确点击=True) is False:
            return None
        行ocr = self.执行OCR识别(上下文)
        if not 行ocr:
            上下文._本批禁用选择整行 = True
            return None
        行状态 = self.解析城墙状态(行ocr, 当前金币, 当前圣水)
        限定资源 = getattr(上下文, "_满仓刷墙限定资源", None)
        限定集合 = set(限定资源) if 限定资源 else None
        行可安全用 = 行状态.get("状态") == "可升级"
        if 行可安全用 and 限定集合:
            行金够 = ("金币" in 限定集合 and 行状态.get("金币费用") and int(当前金币) >= int(行状态["金币费用"]))
            行水够 = ("圣水" in 限定集合 and 行状态.get("圣水费用") and int(当前圣水) >= int(行状态["圣水费用"]))
            if not (行金够 or 行水够):
                行可安全用 = False
        if not 行可安全用:
            # 整行总价超过当前余额或不符合单边满仓限定货币：本批停用整行选择，后续安全退回单块升级
            上下文._本批禁用选择整行 = True
            上下文.置脚本状态(
                f"批量刷墙：整行总费用超出当前可用余额（{行状态.get('金币费用')}/{行状态.get('圣水费用')}），改回逐块升级"
            )
            return None
        上下文.置脚本状态(
            f"批量刷墙提速：已选中整行城墙（费用 金币={行状态.get('金币费用')} 圣水={行状态.get('圣水费用')}），直接整行升级！"
        )
        return 行ocr

    @staticmethod
    def _墙多半都满了() -> bool:
        """6 本以下的小村子，或者账号档案里的墙都到这一本的顶了。大号漏看一次很常见，不算。"""
        from 模块 import 本级进度, 账号档案

        try:
            if 账号档案.是小村子():
                return True
            档 = 账号档案.读取最新()
            墙们 = 档.某类("城墙") if 档 is not None else []
            顶 = 本级进度.每本上限(档.大本营)["城墙"].get("城墙", (0, 0))[1] if 墙们 else 0
            return bool(墙们) and 0 < 顶 <= min(墙.等级 for 墙 in 墙们)
        except Exception:
            记录当前异常()
            return False

    def _明知不够一块(self, 上下文, 当前金币, 当前圣水) -> bool:
        """今天读过墙价，扣掉要留的以后两种都不够一块：不用翻菜单（12/23 09:37 白翻 35 秒）。"""
        try:
            价 = (上下文.数据库.获取最新完整状态().状态数据 or {}).get("城墙最低价格") or {}
            金价, 水价 = int(价.get("金币") or 0), int(价.get("圣水") or 0)
            if 价.get("日期") != time.strftime("%Y-%m-%d") or 金价 <= 0 or 水价 <= 0:
                return False      # 每天头一次照旧进去看一眼最便宜的墙多少钱
            if int(当前金币) >= 金价 or int(当前圣水) >= 水价:
                return False
        except (AttributeError, TypeError, ValueError):
            return False
        上下文.置脚本状态(
            f"刷墙：扣掉要留的，金币 {int(当前金币):,}、圣水 {int(当前圣水):,} 都不够一块（{min(金价, 水价):,}），不翻菜单了"
        )
        return True

    def _剩下的不够一块(self, 上下文) -> bool:
        """rc296：这一批花完后两种货币都不够一块，就不用再翻一次建造菜单（约 20 秒）。"""
        单价 = getattr(self, "_本批单价", None)
        if not 单价 or not getattr(self, "_余额上限", None):
            return False
        # 一次能刷一大批以后，为剩下的一块再翻一遍菜单（45 秒）不值得，留给下一批；
        # 够两块就值得（12/21 19:43 剩 868 万圣水没刷，仓库早满了二十多分钟）。
        块 = 2 if getattr(self, "_本次选中块数", 1) > 1 else 1
        金币, 圣水 = self.获取当前墙体资源(上下文)
        if 金币 is None or 圣水 is None:
            return False
        return max(int(金币), int(圣水)) < int(单价) * 块

    def _找面板按钮(self, ocr结果, 词表) -> list[tuple[int, int]]:
        """城墙操作条（800×600，y≈475~530）里带这些字的按钮位置，从左到右。"""
        点们 = []
        for 识别项 in ocr结果 or []:
            if len(识别项) < 2:
                continue
            文 = self._规范OCR文本(识别项[1])
            if not any(词 in 文 for 词 in 词表):
                continue
            try:
                x1, y1, x2, y2 = self.解析OCR坐标(识别项[0])
            except Exception:
                记录当前异常()
                continue
            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
            if 180 <= cx <= 620 and 475 <= cy <= 530:
                点们.append((cx, cy))
        return sorted(点们)

    def _读选中块数(self, ocr结果, 单价: int, 预期: int | None = None) -> int | None:
        """用总价除以单价算选中了几块（标题「x11」常被读成「×1」，价格两边都有，更可靠）。"""
        总价们 = [int(v) for v in self.解析城墙升级费用(ocr结果) if v]
        if not 总价们 or 单价 <= 0:
            return None
        if 预期 and 预期 > 0:
            from 工具包.工具函数 import 合并相邻重复数字

            if 预期 * 单价 in 总价们 or any(
                合并相邻重复数字(v) == 合并相邻重复数字(预期 * 单价) for v in 总价们
            ):
                return 预期
        总价 = max(总价们)
        return 总价 // 单价 if 总价 % 单价 == 0 else None

    def _尝试加选多块(self, 上下文, ocr结果, 墙体状态: dict, 当前金币, 当前圣水):
        """rc296：用「升级更多」的 +10 / +1 / -1 一次选够买得起的块数，一次升完。

        12/18 23:15 实机一块一块刷要 30 秒一块，每打一场就多花 3~8 分钟；
        23:36 实测加到 26 块一次升完只要十几秒。
        返回 OCR 结果=已选好；None=没动过面板，照旧办法；False=动过面板但没选成。
        """
        if not getattr(self, "_批内延迟复位视距", False) or getattr(上下文, "_本批禁用加选", False):
            return None
        价们 = [int(v) for v in (墙体状态.get("金币费用"), 墙体状态.get("圣水费用")) if v and int(v) > 0]
        if not 价们:
            return None
        单价 = max(价们)
        self._本批单价 = min(价们)
        块数 = 0
        for 字段, 余额 in (("金币", 当前金币), ("圣水", 当前圣水)):
            if 墙体状态.get(f"{字段}费用"):
                块数 = max(块数, int(余额 or 0) // 单价)
        块数 = min(块数, int(self.加选最多块数))
        剩余 = getattr(self, "_本批剩余块数", None)
        if 剩余 is not None:
            块数 = min(块数, int(剩余))
        if callable(getattr(上下文, "_顺手刷墙已降到阈值以下", None)):
            块数 = min(块数, 10)      # 有保底阈值时每 10 块复核一次余额
        if 块数 < 2:
            return None
        更多 = self._找面板按钮(ocr结果, ("升级更多", "升級更多", "upgrademore"))
        点击 = getattr(上下文, "点击", None)
        if not 更多 or not callable(点击):
            return None
        if 点击(*更多[0], 延时=600, 是否精确点击=True) is False:
            return None

        上下文._本批禁用加选 = True      # 中途失败就保持停用，选好了再打开
        现在, 补过几次, 上次偏少 = 1, 0, None
        for _ in range(8):
            最新 = self.执行OCR识别(上下文)
            加 = self._找面板按钮(最新, ("添加", "add"))
            减 = self._找面板按钮(最新, ("移除", "remove"))
            读数 = self._读选中块数(最新, 单价, 现在)
            # 12/25 14:20 主号：已经选够 3 块（总价对得上），只因为有一个「添加」没读出来就整批放弃，又乱找了两分钟
            if 读数 is None or (len(加) < 2 and 读数 < 块数):
                上下文.脚本延时(350)      # 面板还在切换，或价格正在跳
                continue
            if 读数 < 现在:
                if 读数 != 上次偏少:
                    上次偏少 = 读数       # 价格可能还在跳，再读一次
                    上下文.脚本延时(350)
                    continue
                补过几次 += 1
                if 补过几次 >= 2:
                    块数 = min(块数, 读数)    # 补了也加不上去：这一级只剩这么多
            上次偏少 = None
            现在 = 读数
            差 = 块数 - 现在
            if 差 == 0 and 现在 > 1 and 减 and self._选多了(上下文, 最新, 墙体状态, 当前金币, 当前圣水, 现在 * 单价):
                上下文.置脚本状态(f"批量刷墙：{现在} 块的价格发红，钱不够，减一块再看")
                块数, 差 = 块数 - 1, -1
            if 差 == 0:
                上下文._本批禁用加选 = False
                self._本次选中块数 = 现在
                上下文.置脚本状态(
                    f"批量刷墙：「升级更多」一次选中 {现在} 块（单价 {单价:,}，共 {现在 * 单价:,}）"
                )
                return 最新
            if 差 > 0:
                十, 个 = divmod(差, 10)
                步骤 = [(加[0], 十), (加[1], 个)]
                # 多加 10 再减回来点得少；+10 会因超出仓库容量变灰，补的时候就老实加。
                if 个 > 5 and 减 and not 补过几次:
                    步骤 = [(加[0], 十 + 1), (减[0], 10 - 个)]
            elif 减:
                步骤 = [(减[0], min(30, -差))]
            else:
                break
            for 点, 次数 in 步骤:
                for _ in range(次数):
                    if 点击(*点, 延时=160, 是否精确点击=True) is False:
                        上下文.置脚本状态("批量刷墙：加选按钮点击没被接受，本批改回旧办法")
                        return False
            现在 = 块数
            上下文.脚本延时(350)
        读到 = "、".join(str(项[1]) for 项 in 最新 or () if len(项) >= 2)[:160]
        上下文.置脚本状态(f"批量刷墙：没能确认选中了几块（要 {块数} 块，读到：{读到}），本批改回旧办法")
        return False

    def _选多了(self, 上下文, ocr结果, 墙体状态, 当前金币, 当前圣水, 总价: int) -> bool:
        """账上够付这么多块的那几种钱，价格全发红：游戏里其实不够，要少选几块。"""
        红 = self._费用字发红(上下文, ocr结果)
        付得起 = [种 for 种, 余额 in (("金币", 当前金币), ("圣水", 当前圣水))
               if 墙体状态.get(f"{种}费用") and int(余额 or 0) >= 总价]
        return bool(付得起) and all(红.get(种) for 种 in 付得起)

    def _没等级也确定是城墙(self, ocr结果, 墙体状态, 当前金币, 当前圣水) -> bool:
        """从建造菜单的城墙分组点进来、底部标题是城墙、费用付得起、升级按钮也在：不靠等级也能升。"""
        def 高(项):
            try:
                return min(float(点[1]) for 点 in 项[0])
            except (TypeError, ValueError, IndexError):
                return 0.0

        标题 = any(len(项) >= 2 and self.文本是否城墙(项[1]) and "×" not in str(项[1]) and 高(项) >= 325 for 项 in ocr结果)
        入口 = any("升级" in str(项[1]).replace("級", "级") and 高(项) >= 400 for 项 in ocr结果 if len(项) >= 2)
        付得起 = any(费 is not None and 有 is not None and int(有) >= 费 for 费, 有 in (
            (墙体状态["金币费用"], 当前金币), (墙体状态["圣水费用"], 当前圣水)))
        return 标题 and 入口 and 付得起

    def _升级已选中城墙(self, 上下文, 当前金币, 当前圣水):
        """对已经选中的墙段做确认和升级。返回 None 表示画面不是城墙面板。"""
        标记过渡 = getattr(上下文, "标记过渡画面保护", None)
        if callable(标记过渡):
            try:
                标记过渡("选墙镜头拉近", 时长秒=2.0)
            except Exception:
                记录当前异常()
        上下文.脚本延时(self.墙体点击后等待毫秒)
        self._等待底部操作条稳定(上下文)
        if not self._候选点击后确认主世界(上下文):
            return False
        ocr结果 = self.执行OCR识别(上下文)
        if not any(len(项) >= 2 and self.文本是否城墙(项[1]) for 项 in ocr结果 or []):
            return None
        self._选中墙等级 = None      # 上一块的不算
        墙体状态 = self.解析城墙状态(ocr结果, 当前金币, 当前圣水)
        # 标题里的「（14级）」有时读不出来，以前就当没确认、关掉不刷（12/23 副号 9 次里 3 次，钱和工人都空着）。
        for _ in range(2):
            if 墙体状态["状态"] != "待确认":
                break
            上下文.脚本延时(700)
            再读 = self.执行OCR识别(上下文)
            if any(len(项) >= 2 and self.文本是否城墙(项[1]) for 项 in 再读 or []):
                ocr结果 = 再读
                墙体状态 = self.解析城墙状态(ocr结果, 当前金币, 当前圣水)
        if 墙体状态["状态"] == "待确认":
            上下文.置脚本状态("选中城墙后没读到等级，读到的是：" + "、".join(
                str(项[1]) for 项 in ocr结果 if len(项) >= 2)[:160])
            if self._没等级也确定是城墙(ocr结果, 墙体状态, 当前金币, 当前圣水):
                墙体状态["状态"] = "可升级"
        上下文.置脚本状态(
            f"建造菜单选中城墙：等级={墙体状态['等级'] or '未知'}，状态={墙体状态['状态']}，"
            f"费用 金币={墙体状态['金币费用']} 圣水={墙体状态['圣水费用']}"
        )
        self._选中墙等级 = 墙体状态["等级"]
        # 用单块最低城墙费用自动校准刷墙起始门槛（切勿用整行总价）
        self._自动更新最低刷墙门槛(
            上下文,
            墙体状态.get("金币费用"),
            墙体状态.get("圣水费用"),
            等级=墙体状态.get("等级"),
        )
        if 墙体状态["状态"] == "资源不足":
            self._标记资源不足并返回主世界(
                上下文, f"最便宜的城墙（{墙体状态['等级'] or '未知'}级）资源不足"
            )
            return False
        if 墙体状态["状态"] != "可升级":
            self._安全关闭已确认面板(上下文)
            return False
        最终ocr = ocr结果
        多选ocr = self._尝试加选多块(上下文, ocr结果, 墙体状态, 当前金币, 当前圣水)
        if 多选ocr is False:
            上下文._本批刚刚禁用选择整行 = True
            self._安全关闭已确认面板(上下文)
            return False
        之前已停用整行 = bool(getattr(上下文, "_本批禁用选择整行", False))
        行ocr = 多选ocr or self._尝试选择整行升级(上下文, ocr结果, 墙体状态, 当前金币, 当前圣水)
        if 行ocr is not None:
            最终ocr = 行ocr
        elif not 之前已停用整行 and getattr(上下文, "_本批禁用选择整行", False):
            # 只有这一次刚点过「选择整行」才需要关掉重选；本批早已停用整行时直接逐块升级。
            # 2026-12-16 23:00 起这里每块都关面板重来，10 小时转了 325 轮一块没刷。
            # 刚点过“选择整行”但整行费用偏高：安全取消选中并标记立即继续逐块升级（绝不因回退就整批停刷）
            上下文._本批刚刚禁用选择整行 = True
            self._安全关闭已确认面板(上下文)
            return False
        self._当前是整行 = 行ocr is not None
        try:
            if self.执行升级(上下文, 0, 0, 0, 0, 已选中=True, OCR结果=最终ocr):
                self.记录城墙升级提交(上下文, 0, 0, 墙体状态.get("等级"))
                return True
        finally:
            self._当前是整行 = False
        return False

    def 处理已选中的城墙(self, 上下文, ocr结果, 目标点: tuple[int, int]) -> bool:
        """点击候选点后确认标题确实是城墙，再读取升级面板。"""
        墙体项 = next(
            (项 for 项 in (ocr结果 or [])
             if len(项) >= 2 and self.文本是否城墙(项[1])),
            None,
        )
        if 墙体项 is None:
            return False
        上下文.置脚本状态(
            f"已确认城墙候选点{目标点[0]},{目标点[1]}，读取升级资源按钮"
        )
        x, y = int(目标点[0]), int(目标点[1])
        return self.执行升级(
            上下文,
            x - 10,
            y - 10,
            x + 10,
            y + 10,
            已选中=True,
            OCR结果=ocr结果,
        )

    @staticmethod
    def OCR文本数字(文本, 最低: int = 10_000) -> int | None:
        """读取升级费用；兼容 OCR 把 5/0 识别成 S/o 的情况。比「最低」还小的当成没读全。"""
        文本 = str(文本 or "").replace(" ", "").replace(",", "")
        if not 文本:
            return None
        # RapidOCR 在当前测试服截图中偶尔把“5,000,000”读成
        # “000000S”，把首位 5 放到了末尾；先还原这个特例再做字符替换。
        if (
            len(文本) >= 5
            and 文本[-1:] in {"s", "S"}
            and 文本[:-1].isdigit()
            and set(文本[:-1]) == {"0"}
        ):
            文本 = 文本[-1:] + 文本[:-1]
        if re.fullmatch(r"G[0oO]{5,}", 文本):
            文本 = "6" + 文本[1:]      # “6000000”偶尔读成“G000000”
        文本 = 文本.translate(str.maketrans({"o": "0", "O": "0", "s": "5", "S": "5"}))
        数字 = re.sub(r"[^0-9]", "", 文本)
        if not 数字:
            return None
        try:
            数值 = int(数字)
        except ValueError:
            return None
        return 数值 if 最低 <= 数值 <= 100_000_000 else None

    def _这面墙几级(self, ocr结果) -> int | None:
        """标题上写的等级；「升级更多」那一页标题读不到，就用刚选中时读到的。"""
        等级 = self.解析城墙等级(ocr结果)
        return getattr(self, "_选中墙等级", None) if 等级 is None else 等级

    def _墙价最低(self, ocr结果) -> int:
        """1～3 级的墙一块只要 1000～1 万；再高的都是五位数以上，小于 1 万就是没读全。

        12/25 新号 2 本：面板上写着 1000，被当成没读到价钱，钱满着、两个工人闲着也刷不了墙，卡着升不了 3 本。
        """
        return 1_000 if self._是低级墙(self._这面墙几级(ocr结果)) else 10_000

    def _是低级墙(self, 等级: int | None) -> bool:
        """标题里细细的「1」常常读不到（「城墙级」）：那就看这个号几本，3 本以下的墙全是低级墙。"""
        return 等级 <= self.低级墙最高 if 等级 is not None else 0 < self._几本() <= self.低级墙最高

    @staticmethod
    def _几本() -> int:
        from 模块 import 账号档案

        try:
            return int(账号档案.自己几本() or 0)
        except Exception:
            记录当前异常()
            return 0

    def _只收金币(self, ocr结果) -> bool:
        """低级墙只有一张「升级」卡，收的是金币，不管它在左边还是右边。4～8 级的要亲眼看到只有一张才算。"""
        等级 = self._这面墙几级(ocr结果)
        if self._是低级墙(等级):
            return True
        return 0 < (self._几本() if 等级 is None else 等级) <= 8 and len(self._升级卡们(ocr结果)) == 1

    def _升级卡们(self, ocr结果) -> list[int]:
        """操作条上写着「升级」的卡片在哪（中心 x）；「升级更多」「选择整行」不算。"""
        果 = []
        for 识别项 in ocr结果 or []:
            try:
                x1, y1, x2, _y2 = self.解析OCR坐标(识别项[0])
                文 = self._规范OCR文本(识别项[1])
            except (TypeError, ValueError, IndexError):
                continue
            if y1 >= 470 and re.fullmatch(r"[升开][级級极極]", 文):
                果.append((x1 + x2) // 2)
        return 果

    def 解析城墙升级费用(self, ocr结果) -> tuple[int | None, int | None]:
        """按升级按钮的左右相对位置读取金币/圣水费用（同时兼容单块 5 按钮与「选择整行」3 按钮居中排版）。"""
        最低 = self._墙价最低(ocr结果)
        候选费用: list[tuple[float, int]] = []
        for 识别项 in ocr结果 or []:
            if len(识别项) < 2:
                continue
            try:
                x1, y1, x2, y2 = self.解析OCR坐标(识别项[0])
            except Exception:
                记录当前异常()
                continue
            # 实机 800×600 城墙面板的费用文字上沿通常在 420～428；
            # 旧的 430 下限会漏掉真实的 10,000,000/5,000,000 费用。
            if y1 < 395 or y2 > 500:
                continue
            数值 = self.OCR文本数字(识别项[1], 最低)
            if 数值 is None:
                continue
            中心x = (x1 + x2) / 2.0
            if not (250.0 <= 中心x <= 680.0):
                continue
            候选费用.append((中心x, 数值))

        if not 候选费用:
            return None, None

        候选费用.sort(key=lambda 项: 项[0])
        去重费用: list[tuple[float, int]] = []
        for cx, 数值 in 候选费用:
            if 去重费用 and abs(cx - 去重费用[-1][0]) < 28.0:
                continue
            去重费用.append((cx, 数值))

        # 实机「选择整行」后底部只有 3 个居中按钮（整排旋转 x≈315，金币升级 x≈404，圣水升级 x≈486），
        # 两个按钮都在旧硬编码分界线 528 左侧！按左右相对顺序归位：左=金币，右=圣水。
        if len(去重费用) >= 2 and (去重费用[-1][0] - 去重费用[0][0]) >= 40.0:
            金费, 水费 = 去重费用[0][1], 去重费用[-1][1]
            if 金费 != 水费:
                # rc281：城墙两种货币价格一样；12/18 13:43 金币 11 250 000 被 OCR 吞掉一个 1 读成
                # 1 250 000（圣水那边读对了）。压掉相邻重复数字后相同就是吞字，按大的算。
                from 工具包.工具函数 import 合并相邻重复数字

                if 合并相邻重复数字(金费) == 合并相邻重复数字(水费):
                    金费 = 水费 = max(金费, 水费)
            return 金费, 水费

        单cx, 单值 = 去重费用[0]
        if 单cx < 528.0 or self._只收金币(ocr结果):
            return 单值, None
        return None, 单值

    @staticmethod
    def 获取城墙升级资源模板() -> tuple[str, str]:
        """返回主世界城墙面板的资源按钮模板。

        城墙升级只发生在主世界。这里不能根据“是否刷主世界”选择模板，
        因为该开关只控制主世界刷资源任务；用户可以关闭刷资源而单独开启刷墙。
        旧逻辑在这种配置下会误用夜世界模板，导致两个按钮都匹配失败。
        """
        return (
            "升级建筑的金币小图标.bmp|升级建筑的金币小图标1.bmp",
            "升级建筑的圣水小图标.bmp|升级建筑的圣水小图标1.bmp",
        )

    def 识别城墙升级资源按钮(self, 上下文, OCR结果=None) -> dict:
        """在主世界城墙面板中定位金币/圣水升级入口。

        首选历史上最稳定的按钮区域；如果游戏 UI 因窗口缩放或版本差异
        发生轻微偏移，再使用扩大的兼容区域。返回的点击点是升级按钮中心
        附近的安全位置，而不是资源小图标本身。
        """
        金币图片, 圣水图片 = self.获取城墙升级资源模板()
        搜索区域列表 = (
            (276, 440, 626, 468),
            (250, 425, 650, 525),
            (133, 428, 677, 491),
        )

        for 区域左, 区域上, 区域右, 区域下 in 搜索区域列表:
            区域图像 = 上下文.op.获取屏幕图像cv(
                区域左, 区域上, 区域右, 区域下
            )
            if 区域图像 is None or getattr(区域图像, "size", 0) == 0:
                continue

            有金币图标, (金币x, 金币y), _ = self.模板识别.执行匹配(
                区域图像, 金币图片, 0.9
            )
            有圣水图标, (圣水x, 圣水y), _ = self.模板识别.执行匹配(
                区域图像, 圣水图片, 0.9
            )
            if not 有金币图标 and not 有圣水图标:
                continue

            # 模板返回的是小图标中心；按钮可点击中心在其左下方。
            金币点击点 = (
                区域左 + 金币x - 27,
                区域上 + 金币y + 30,
            ) if 有金币图标 else (0, 0)
            圣水点击点 = (
                区域左 + 圣水x - 27,
                区域上 + 圣水y + 30,
            ) if 有圣水图标 else (0, 0)
            上下文.置脚本状态(
                "城墙升级入口匹配（主世界模板）："
                f"金币={'成功' if 有金币图标 else '失败'}，"
                f"圣水={'成功' if 有圣水图标 else '失败'}，"
                f"搜索区域={区域左},{区域上},{区域右},{区域下}"
            )
            return {
                "金币": 有金币图标,
                "金币点击点": 金币点击点,
                "圣水": 有圣水图标,
                "圣水点击点": 圣水点击点,
            }

        # 当前测试服的升级卡片会把资源图标放大并叠加半透明背景，旧的
        # 小图标模板在实机上最高只有约 0.7 匹配度，导致明明能看到两张
        # “5000000 + 升级”卡片却报告“无法定位升级按钮”。优先使用本次
        # 已经完成的面板 OCR，按“升级”文字和费用文字所在卡片反推出
        # 点击中心；坐标只允许落在两张资源升级卡片的中下部，绝不会
        # 触及“商店”或“宝石”入口。
        if OCR结果 is None:
            OCR结果 = self.执行OCR识别(上下文)

        def 规范升级文字(文本) -> str:
            return (
                self._规范OCR文本(文本)
                .replace("极", "级")
                .replace("極", "級")
                # 2026-12-13 实机：圣水卡上的“升级”五次有三次读成“开级”。
                .replace("开級", "升級")
            )

        OCR金币点击点 = None
        OCR圣水点击点 = None
        OCR金币费用框 = None
        OCR圣水费用框 = None
        OCR升级文字候选: list[tuple[int, int]] = []
        费用框候选: list[tuple[float, tuple[int, int, int, int]]] = []
        最低 = self._墙价最低(OCR结果)
        卡片分栏中线 = 660 if self._只收金币(OCR结果) else 528      # 只有一张金币卡时没有「右边是圣水」
        for 识别项 in OCR结果 or []:
            if len(识别项) < 2:
                continue
            try:
                x1, y1, x2, y2 = self.解析OCR坐标(识别项[0])
            except (TypeError, ValueError, IndexError):
                continue
            文本 = 规范升级文字(识别项[1])
            中心x = (x1 + x2) // 2
            if (
                y1 >= 470
                and "升" in 文本
                and ("级" in 文本 or "級" in 文本)
                # 新版城墙操作条中，“升级更多”按钮位于金币升级左侧（中心x≈400），
                # 含“升级”二字但上方无费用数字；若误将其当成金币入口，点击后只会
                # 进入多墙选择条（移除城墙/添加城墙）而不弹出二次确认框。
                and not any(排除词 in 文本 for 排除词 in ("更多", "整行", "全部", "more", "row"))
            ):
                OCR升级文字候选.append((中心x, min(520, max(460, (y1 + y2) // 2))))
                continue

            数值 = self.OCR文本数字(识别项[1], 最低)
            if 数值 is None or not (395 <= y1 <= 475):
                continue
            if 250 <= 中心x <= 680:
                费用框候选.append(((x1 + x2) / 2.0, (x1, y1, x2, y2)))

        费用框候选.sort(key=lambda 项: 项[0])
        去重框: list[tuple[float, tuple[int, int, int, int]]] = []
        for cx, 框 in 费用框候选:
            if 去重框 and abs(cx - 去重框[-1][0]) < 28.0:
                continue
            去重框.append((cx, 框))
        if len(去重框) >= 2 and (去重框[-1][0] - 去重框[0][0]) >= 40.0:
            OCR金币费用框 = 去重框[0][1]
            OCR圣水费用框 = 去重框[-1][1]
            卡片分栏中线 = int(round((去重框[0][0] + 去重框[-1][0]) / 2.0))
        elif len(去重框) == 1:
            if 去重框[0][0] < 卡片分栏中线:
                OCR金币费用框 = 去重框[0][1]
            else:
                OCR圣水费用框 = 去重框[0][1]

        def _匹配卡片升级文字(费用框, 左边界: int, 右边界: int) -> tuple[int, int] | None:
            if 费用框 is not None:
                费用中心x = (费用框[0] + 费用框[2]) // 2
                同卡片 = [
                    点 for 点 in OCR升级文字候选
                    if abs(点[0] - 费用中心x) <= 55
                ]
                if 同卡片:
                    return min(同卡片, key=lambda 点: abs(点[0] - 费用中心x))
            区间候选 = [
                点 for 点 in OCR升级文字候选
                if 左边界 <= 点[0] < 右边界
            ]
            return 区间候选[-1] if 区间候选 else None

        OCR金币点击点 = _匹配卡片升级文字(OCR金币费用框, 330, 卡片分栏中线)
        OCR圣水点击点 = _匹配卡片升级文字(OCR圣水费用框, 卡片分栏中线, 660)

        核验说明 = []
        if OCR金币点击点 is None and OCR金币费用框 is not None:
            x1, y1, x2, y2 = OCR金币费用框
            候选金币点 = (
                (x1 + x2) // 2,
                min(520, max(460, y2 + 38)),
            )
            通过, 修正点, 原因 = self._核验OCR回退资源按钮(
                上下文, "金币", 候选金币点, OCR金币费用框, OCR结果
            )
            if 通过:
                OCR金币点击点 = 修正点
                核验说明.append(f"金币:{原因}")
            else:
                核验说明.append(f"金币拒绝:{原因}")
        if OCR圣水点击点 is None and OCR圣水费用框 is not None:
            x1, y1, x2, y2 = OCR圣水费用框
            候选圣水点 = (
                (x1 + x2) // 2,
                min(520, max(460, y2 + 38)),
            )
            通过, 修正点, 原因 = self._核验OCR回退资源按钮(
                上下文, "圣水", 候选圣水点, OCR圣水费用框, OCR结果
            )
            if 通过:
                OCR圣水点击点 = 修正点
                核验说明.append(f"圣水:{原因}")
            else:
                核验说明.append(f"圣水拒绝:{原因}")

        if OCR金币点击点 is not None or OCR圣水点击点 is not None:
            附注 = f"（{'；'.join(核验说明)}）" if 核验说明 else ""
            上下文.置脚本状态(
                "城墙升级入口匹配（OCR兼容回退）："
                f"金币={'成功' if OCR金币点击点 is not None else '失败'}，"
                f"圣水={'成功' if OCR圣水点击点 is not None else '失败'}{附注}"
            )
            return {
                "金币": OCR金币点击点 is not None,
                "金币点击点": OCR金币点击点 or (0, 0),
                "圣水": OCR圣水点击点 is not None,
                "圣水点击点": OCR圣水点击点 or (0, 0),
            }

        OCR摘要列表 = []
        for 项 in (OCR结果 or []):
            if len(项) < 2:
                continue
            try:
                左, 上, _, _ = self.解析OCR坐标(项[0])
            except (TypeError, ValueError, IndexError):
                continue
            OCR摘要列表.append(f"{str(项[1])[:24]}@{左},{上}")
        OCR摘要 = "；".join(OCR摘要列表)[:700]
        上下文.置脚本状态(
            "城墙升级入口匹配失败：已尝试主世界资源按钮模板和兼容区域"
            + (f"；OCR摘要={OCR摘要}" if OCR摘要 else "；OCR摘要为空")
        )
        return {
            "金币": False,
            "金币点击点": (0, 0),
            "圣水": False,
            "圣水点击点": (0, 0),
        }

    def 定位城墙升级确认按钮(self, ocr结果) -> tuple[int, int] | None:
        """从确认框 OCR 定位“确认”，只接受底部操作区的按钮。"""
        for 识别项 in ocr结果 or []:
            if len(识别项) < 2:
                continue
            文本 = self._规范OCR文本(识别项[1])
            if "确认" not in 文本 and "confirm" not in 文本:
                continue
            try:
                x1, y1, x2, y2 = self.解析OCR坐标(识别项[0])
            except Exception:
                记录当前异常()
                continue
            if 430 <= y1 <= 540 and x2 > 500:
                return ((x1 + x2) // 2, (y1 + y2) // 2)
        return None

    @classmethod
    def _建筑工人不可用(cls, ocr结果) -> bool:
        """识别“升级时间无/建筑工人忙”，避免点击后弹出宝石提示。"""
        for 识别项 in ocr结果 or []:
            if len(识别项) < 2:
                continue
            文本 = cls._规范OCR文本(识别项[1])
            if any(片段 in 文本 for 片段 in ("升级时间", "升級时间", "升级時間", "升級時間")) and any(
                词 in 文本 for 词 in ("无", "無", "none", "n/a", "不可用")
            ):
                return True
            if ("建筑工人" in 文本 or "建築工人" in 文本) and any(
                词 in 文本 for 词 in ("忙", "占用", "不可用", "busy")
            ):
                return True
        return False

    def 定位城墙升级确认资源按钮(self, ocr结果) -> tuple[int, int] | None:
        """OCR 漏识别“确认”时，按右下角资源费用反推确认按钮中心。

        测试服字体下“确认”经常被识别成无关汉字，但确认框标题和
        5,000,000 资源费用仍然稳定可见。只接受右下角、底部的资源数字，
        不会把顶部资源栏或宝石数量当成确认按钮。
        """
        for 识别项 in ocr结果 or []:
            if len(识别项) < 2:
                continue
            try:
                x1, y1, x2, y2 = self.解析OCR坐标(识别项[0])
            except Exception:
                记录当前异常()
                continue
            if x1 < 480 or y1 < 500 or y2 > 570:
                continue
            if self.OCR文本数字(识别项[1], self._墙价最低(ocr结果)) is None:
                continue
            # 费用数字位于绿色确认按钮的下半部，点击其上方按钮主体。
            return ((x1 + x2) // 2, max(480, y1 - 18))
        return None

    @staticmethod
    def _规范城墙升级确认标题(文本) -> str:
        """兼容测试服中文字体把“墙/升/至”识别成近形字。"""
        return (
            str(文本 or "")
            .replace(" ", "")
            .replace("瘤", "墙")
            .replace("牆", "墙")
            .replace("將", "将")
            .replace("確認", "确认")
            .replace("確", "确")
            .replace("開", "升")
            .replace("开", "升")
            .replace("級", "级")
            # 当前国际服测试画面偶尔把标题“將城牆升至”漏识别为
            # “將城升至”。只有在确认标题短语中补回“墙”，不影响
            # 普通建筑/资源文字。
            .replace("将城升至", "将城墙升至")
            .replace("将城升到", "将城墙升到")
            .replace("城升至", "墙升至")
            .replace("城升到", "墙升到")
            .lower()
        )

    def _是否主页右侧商店HUD图标(self, 识别项) -> bool:
        """排除中央刷墙确认窗背后露出的主世界最右侧「商店」HUD 图标（实机 04:06 坐落 (759,326)）。"""
        if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
            return False
        规范 = self._规范OCR文本(识别项[1]).lower()
        if 规范 not in {"商店", "shop"}:
            return False
        try:
            x1, y1, x2, y2 = self.解析OCR坐标(识别项[0])
        except Exception:
            return False
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        return cx >= 680 and 260 <= cy <= 400

    def _定位确认弹窗取消按钮(self, ocr结果) -> tuple[int, int] | None:
        """定位整行/单块确认窗左侧橙色「取消」按钮，触发高风险中止时安全关窗不留残余弹窗。"""
        for 识别项 in ocr结果 or []:
            if len(识别项) < 2:
                continue
            文本 = self._规范OCR文本(识别项[1]).lower()
            if len(文本) > 6 or not any(词 in 文本 for 词 in ("取消", "cancel")):
                continue
            try:
                x1, y1, x2, y2 = self.解析OCR坐标(识别项[0])
            except Exception:
                continue
            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
            if 220 <= cx <= 400 and 345 <= cy <= 445:
                return (cx, cy)
        return None

    def 定位整行城墙确认按钮(self, ocr结果) -> tuple[int, int] | None:
        """定位整行城墙升级二次确认弹窗（「升级城墙 / 您确定要花费...升级选中的城墙吗？」）右侧「确定」按钮。"""
        for 识别项 in ocr结果 or []:
            if len(识别项) < 2:
                continue
            文本 = self._规范OCR文本(识别项[1]).translate(_繁简表)
            if len(文本) > 5:
                continue
            if not any(词 in 文本 for 词 in ("确定", "确认", "confirm", "ok")):
                continue
            if "取消" in 文本:
                continue
            try:
                x1, y1, x2, y2 = self.解析OCR坐标(识别项[0])
            except Exception:
                记录当前异常()
                continue
            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
            if 420 <= cx <= 560 and 345 <= cy <= 445:
                return (cx, cy)
        return None

    def 确认城墙升级提交(self, 上下文) -> bool:
        """处理资源按钮之后出现的升级确认框（单块确认框 + 整行确认弹窗），并验证确认框已消失。"""
        上下文.置脚本状态("城墙升级确认OCR开始")
        确认OCR = self.执行OCR识别(上下文)
        if not 确认OCR:
            # OCR 没有返回结果时不能把“未知”当成已提交，否则确认框
            # 会留在屏幕上，下一轮可能把普通坐标误当成升级入口。
            上下文.置脚本状态("城墙升级确认OCR无结果，保留确认框并结束本轮")
            return False
        if self._建筑工人不可用(确认OCR):
            上下文.置脚本状态(
                "确认页识别到建筑工人全部忙碌，禁止点击确认和使用宝石"
            )
            上下文.刷墙安全中止 = True
            关闭详情 = getattr(上下文, "关闭升级详情弹窗", None)
            if callable(关闭详情):
                try:
                    关闭详情()
                except Exception as 异常:
                    上下文.置脚本状态(f"忙碌建筑工人确认页安全关闭失败：{异常}")
            return False
        合并文本 = " ".join(
            self._规范城墙升级确认标题(项[1])
            for 项 in (确认OCR or [])
            if len(项) >= 2 and not self._是否主页右侧商店HUD图标(项)
        )
        # 严禁触碰任何宝石/商店/城墙戒指/立即完成确认弹窗
        if any(
            词 in 合并文本
            for 词 in ("宝石", "寶石", "商店", "shop", "购买", "購買", "城墙戒指", "城牆戒指", "立即完成", "立刻完成", "￥", "$")
        ):
            上下文.置脚本状态("城墙升级确认页出现宝石/商店/戒指高风险词，拒绝点击并安全退出")
            上下文.刷墙安全中止 = True
            取消点 = self._定位确认弹窗取消按钮(确认OCR)
            if 取消点 is not None:
                try:
                    上下文.点击(取消点[0], 取消点[1], 延时=400, 是否精确点击=True)
                except Exception:
                    记录当前异常()
            return False
        是整行确认框 = (
            ("升级城墙" in 合并文本 or "升级选中的城墙" in 合并文本)      # 标题偶尔读不出来，正文那句也算
            and any(词 in 合并文本 for 词 in ("升级选中的城墙", "您确定要花费", "确定要花费", "花费"))
            and ("金币" in 合并文本 or "圣水" in 合并文本 or "gold" in 合并文本 or "elixir" in 合并文本)
        )
        有升级确认框 = (
            是整行确认框
            or "将城墙升至" in 合并文本
            or "将墙升至" in 合并文本
            or "城墙升至" in 合并文本
            or ("upgrade" in 合并文本 and "wall" in 合并文本)
        )
        确认点 = (
            self.定位整行城墙确认按钮(确认OCR)
            if 是整行确认框
            else self.定位城墙升级确认按钮(确认OCR)
        )
        if 有升级确认框 and 确认点 is None and not 是整行确认框:
            确认点 = self.定位城墙升级确认资源按钮(确认OCR)
        if not 有升级确认框 and 确认点 is None:
            # 资源入口点击后即使 OCR 没有识别到标题，也不能把未知画面
            # 当作“已经提交”。实机测试服曾把真实标题识别成“將城升至”，
            # 旧分支会因此误报成功并把确认框留在屏幕上。宁可保留当前
            # 面板等待下一轮复核，也绝不放行后续任务或触发宝石路径。
            保存现场 = getattr(上下文, "保存待命现场截图", None)
            if callable(保存现场):
                try:
                    保存现场("城墙升级确认页证据不足")
                except Exception:
                    记录当前异常()
            上下文.置脚本状态(
                "城墙升级确认页证据不足，未确认二次确认框或已提交；"
                "已留存现场截图并保留当前画面，停止本轮"
            )
            return False
        if 确认点 is None:
            上下文.置脚本状态("已出现城墙升级确认框，但未定位到确认按钮")
            return False

        上下文.置脚本状态(
            f"定位{'整行' if 是整行确认框 else ''}城墙升级确认按钮{确认点[0]},{确认点[1]}，提交升级"
        )
        上下文._城墙升级确认中 = True
        try:
            点击安全 = getattr(上下文, "点击已确认安全按钮", None)
            if 是整行确认框 and callable(点击安全):
                点击成功 = 点击安全(确认点[0], 确认点[1], 延时=650)
            else:
                点击成功 = 上下文.点击(
                    确认点[0],
                    确认点[1],
                    延时=650,
                    是否精确点击=True,
                )
            if 点击成功 is False:
                上下文.置脚本状态(
                    "城墙升级确认按钮未被安全输入层接受，未确认升级提交"
                )
                return False
            上下文.置脚本状态("城墙升级确认按钮已点击，开始验证确认框消失")
            无确认页证据次数 = 0
            for _ in range(3):
                上下文.脚本延时(300)
                验证OCR = self.执行OCR识别(上下文)
                验证文本 = " ".join(
                    self._规范城墙升级确认标题(项[1])
                    for 项 in (验证OCR or [])
                    if len(项) >= 2 and not self._是否主页右侧商店HUD图标(项)
                )
                # 建筑工人/宝石提示会覆盖确认页，但底下的“将城墙升至…”
                # 仍然可被 OCR 读到。因此危险文字必须优先于确认标题判断，
                # 否则会把上层宝石提示误当作“确认框还在”而一直卡住。
                # 实机 rc179（2026-12）：新版城墙升级同样占用建筑工人。全部
                # 忙碌时点确认后弹出“所有建筑工人都很忙！立刻完成建筑工人手上
                # 的一项工作，空出一个建筑工人？[12💎]”，宝石只是图标，文字里
                # 没有“宝石”，旧词表漏判为“确认框仍在”。忙碌提示同样按宝石
                # 危险页处理：只允许护栏安全 ESC，绝不点击宝石按钮。
                if any(
                    词 in 验证文本
                    for 词 in (
                        "宝石", "寶石", "使用宝石", "使用寶石",
                        "立即完成", "立刻完成", "商店", "shop",
                        "都很忙", "都很忙碌", "空出一个建筑工人", "空出一個建築工人",
                    )
                ) or self._建筑工人不可用(验证OCR):
                    检查危险页 = getattr(上下文, "检查宝石商店危险页面", None)
                    if callable(检查危险页):
                        # 通用护栏默认会跳过城墙确认阶段，以避免把资源
                        # 图标误报为宝石。此处已有 OCR 明确危险文字，临时
                        # 解除该标志，只允许护栏执行安全 ESC，不允许点击。
                        try:
                            上下文._城墙升级确认中 = False
                            检查危险页(强制=True)
                        except Exception as 异常:
                            上下文.置脚本状态(f"宝石提示安全退出失败，保留当前画面：{异常}")
                        finally:
                            上下文._城墙升级确认中 = True
                    上下文.置脚本状态(
                        "确认后出现建筑工人宝石提示，已禁止使用宝石；"
                        "本次升级未提交，停止复核并交给下一轮任务"
                    )
                    上下文.刷墙安全中止 = True
                    return False
                确认框仍在 = (
                    "将城墙升至" in 验证文本
                    or "将墙升至" in 验证文本
                    or "城墙升至" in 验证文本
                    or ("升级城墙" in 验证文本 and ("升级选中的城墙" in 验证文本 or "确定要花费" in 验证文本))
                    or ("升级选中的城墙" in 验证文本 and "花费" in 验证文本)
                    or ("upgrade" in 验证文本 and "wall" in 验证文本)
                    # 标题偶发漏字时，底部“升级时间 + 费用”仍是确认页
                    # 的结构证据；不能只因标题一帧漏识别就触发宝石护栏。
                    or ("升级时间" in 验证文本 and self.OCR文本数字(验证文本) is not None)
                )
                if 确认框仍在:
                    无确认页证据次数 = 0
                    continue

                无确认页证据次数 += 1
                if 无确认页证据次数 < 2:
                    continue
                识别页面 = getattr(上下文, "识别点击画面", None)
                页面结果 = 识别页面(强制=True) if callable(识别页面) else None
                if 页面结果 is None or getattr(页面结果, "页面", "") == "主世界主页":
                    上下文.置脚本状态("城墙升级确认已提交")
                    return True
            上下文.置脚本状态("城墙升级确认框仍在，未确认升级提交")
            return False
        finally:
            上下文._城墙升级确认中 = False

    def 处理OCR结果(self, 上下文, ocr结果) -> bool:
        """解析OCR结果并处理,并尝试升级城墙,返回false则升级失败"""
        for 识别项 in ocr结果:
            if len(识别项) < 2:
                continue
            文本内容 = 识别项[1]
            if not self.文本是否城墙(文本内容):
                continue

            # 获取坐标信息
            try:
                # 当前执行OCR识别返回的是完整画布坐标；同时保留该方法
                # 对外的兼容性，避免再把右下角硬编码到 595。
                左上x, 左上y, 右下x, 右下y = self.解析OCR坐标(识别项[0])
            except Exception as e:
                上下文.置脚本状态(f"坐标解析失败: {str(e)}")
                continue



            # 检查升级能力
            if not self.检查升级条件(上下文, 左上x, 左上y, 右下x, 右下y):
                return False

            # 执行升级操作
            return self.执行升级(上下文, 左上x, 左上y, 右下x, 右下y)

        return False

    from 模块.检测.公共图像判断 import 是否包含指定颜色_HSV as _颜色判断
    是否包含指定颜色_HSV = staticmethod(_颜色判断)

    def 检查升级条件(self, 上下文, x1, y1, x2, y2) -> bool:
        """检查资源是否足够"""
        try:
            # 颜色块检测（模拟FindColorBlock）
            区域图像 = 上下文.op.获取屏幕图像cv(x1, y1, x2, y2)

            是否有红色调偏粉色块=self.是否包含指定颜色_HSV(
                区域图像, (250, 135, 124),
                色差H=10, 色差S=10, 色差V=10,
                最少像素数=150
            )
            if 是否有红色调偏粉色块:  # 根据实际情况调整阈值
                self._标记资源不足并返回主世界(
                    上下文,
                    "识别到城墙升级资源不足",
                )
                return False
            return True
        except Exception as e:
            上下文.置脚本状态(f"资源检查失败: {str(e)}")
            return False

    def _整行买不起改逐块(self, 上下文, 原因: str) -> bool:
        """选中的是整行且买不起：本批停用整行，收起选中，下一轮改成一块一块刷。

        rc272：12/18 08:28 整行 1125 万两种货币都不够，以前直接当「资源不足」结束这一批，
        金币其实还够刷 10 块单墙。
        """
        if not getattr(self, "_当前是整行", False):
            return False
        上下文._本批禁用选择整行 = True
        上下文._本批禁用加选 = True
        上下文._本批刚刚禁用选择整行 = True
        上下文.置脚本状态(f"批量刷墙：{原因}，本批改回逐块升级")
        self._安全关闭已确认面板(上下文)
        return True

    def _记一笔城墙花费(self, 上下文, 资源: str | None, 费用) -> None:
        """刷成之后把这种货币的余额上限压到「刷之前 - 费用」。"""
        try:
            原 = (getattr(self, "_最近原始余额", None) or {}).get(资源)
            if 资源 not in ("金币", "圣水") or 原 is None or not 费用:
                return
            剩 = max(0, int(原) - int(费用))
            上限 = getattr(self, "_余额上限", None)
            if not isinstance(上限, dict):
                上限 = {}
                self._余额上限 = 上限
            上限[资源] = min(剩, int(上限.get(资源, 剩)))
            上下文.置脚本状态(f"刷墙记账：花了{资源} {int(费用):,}，本批{资源}最多按 {上限[资源]:,} 算")
        except (TypeError, ValueError):
            记录当前异常()

    def _费用字发红(self, 上下文, OCR结果) -> dict:
        """看城墙操作条上金币/圣水两个价格字是不是红色（红=这种货币不够）。"""
        结果 = {"金币": False, "圣水": False}
        try:
            图 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            return 结果
        if not isinstance(图, np.ndarray) or 图.ndim != 3 or 图.size == 0:
            return 结果
        hsv = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
        比x = 图.shape[1] / 800.0
        比y = 图.shape[0] / 600.0
        候选: list[tuple[float, float]] = []
        最低 = self._墙价最低(OCR结果)
        for 识别项 in OCR结果 or []:
            if len(识别项) < 2:
                continue
            try:
                x1, y1, x2, y2 = self.解析OCR坐标(识别项[0])
            except Exception:
                continue
            if y1 < 395 or y2 > 500:
                continue
            if self.OCR文本数字(识别项[1], 最低) is None:
                continue
            中心x = (x1 + x2) / 2.0
            if not (250.0 <= 中心x <= 680.0):
                continue
            框 = hsv[int(y1 * 比y):int(y2 * 比y) + 1, int(x1 * 比x):int(x2 * 比x) + 1]
            if 框.size == 0:
                continue
            # 城墙操作条的红字偏粉（实机 S≈110~128），比研究窗的红字淡，S 门槛取 90；白字 S≈0。
            红 = (
                ((框[:, :, 0] <= 10) | (框[:, :, 0] >= 170))
                & (框[:, :, 1] >= 90) & (框[:, :, 2] >= 130)
            )
            候选.append((中心x, float(红.mean())))
        if not 候选:
            return 结果
        候选.sort(key=lambda 项: 项[0])
        去重: list[tuple[float, float]] = []
        for cx, 红比 in 候选:
            if 去重 and abs(cx - 去重[-1][0]) < 28.0:
                continue
            去重.append((cx, 红比))
        if len(去重) >= 2 and (去重[-1][0] - 去重[0][0]) >= 40.0:
            结果["金币"] = 去重[0][1] >= 0.15
            结果["圣水"] = 去重[-1][1] >= 0.15
        else:
            cx, 红比 = 去重[0]
            结果["金币" if cx < 528.0 or self._只收金币(OCR结果) else "圣水"] = 红比 >= 0.15
        return 结果

    def 执行升级(
            self,
            上下文,
            x1,
            y1,
            x2,
            y2,
            已选中: bool = False,
            OCR结果=None,
    ) -> bool:
        """执行升级操作"""
        try:
            if not 已选中:
                # 旧的建议列表流程传入的是目标框，需要先点击选中。
                中心x = (x1 + x2) // 2 + random.randint(-5, 5)
                中心y = (y1 + y2) // 2 + random.randint(-5, 5)
                if 上下文.点击(中心x, 中心y, 延时=1500) is False:
                    上下文.置脚本状态("城墙升级入口点击未被安全输入层接受")
                    return False
            else:
                # 直接扫描墙段时目标已经被点击；再次点击可能会关闭面板或
                # 进入“选择一列”，所以只等待升级面板稳定。
                上下文.置脚本状态("城墙面板已打开，不重复点击墙段")
                上下文.脚本延时(350)

            # # 选择升级资源
            # 当前金币 = 上下文.数据库.获取最新资源().get("金币", 0)
            # 当前圣水 = 上下文.数据库.获取最新资源().get("圣水", 0)


            当前金币, 当前圣水 = self.获取当前墙体资源(上下文)
            if 当前金币 is None or 当前圣水 is None:
                上下文.置脚本状态(
                    "资源余额未确认，禁止点击城墙升级入口、宝石入口或商店入口"
                )
                return False
            金币费用, 圣水费用 = self.解析城墙升级费用(OCR结果)
            按钮识别 = self.识别城墙升级资源按钮(上下文, OCR结果=OCR结果)
            # OCR 结果可能来自点击后的上一帧；按钮未定位时刷新最多两次。
            # 刷新期间不发送任何点击，失败则安全退出，绝不回退到宝石/商店。
            for 按钮重试次数 in range(2):
                if 按钮识别["金币"] or 按钮识别["圣水"]:
                    break
                上下文.置脚本状态(
                    f"城墙升级入口未稳定，第{按钮重试次数 + 1}次刷新面板OCR"
                )
                上下文.脚本延时(300)
                新OCR = self.执行OCR识别(上下文)
                if 新OCR:
                    OCR结果 = 新OCR
                按钮识别 = self.识别城墙升级资源按钮(
                    上下文, OCR结果=OCR结果
                )
            有金币图标 = 按钮识别["金币"]
            有圣水图标 = 按钮识别["圣水"]
            金币x, 金币y = 按钮识别["金币点击点"]
            圣水x, 圣水y = 按钮识别["圣水点击点"]

            if not 有金币图标 and not 有圣水图标:
                raise RuntimeError("无法定位主世界城墙升级按钮")

            # 测试服在建筑工人全部占用时仍会显示资源升级卡片；点击
            # 卡片不会开始升级，而是弹出“额外支付宝石”的提示。这个
            # 分支必须在发送资源按钮点击前拦截，不能等弹窗出现后再
            # 退出。面板关闭后交给下一轮重试，不使用宝石、不进商店。
            if self._建筑工人不可用(OCR结果):
                上下文.置脚本状态(
                    "识别到建筑工人不可用，跳过城墙升级入口；禁止使用宝石"
                )
                self._安全关闭非城墙选中面板(上下文)
                return False

            # rc272：价格字发红=游戏说这种货币不够，点下去只会弹「用宝石补足」。
            # 12/18 08:04 金币其实只剩 250 万，余额读数没跟上，整行 2150 万照点。
            发红 = self._费用字发红(上下文, OCR结果)
            for 字段 in ("金币", "圣水"):
                if 发红.get(字段):
                    上下文.置脚本状态(f"城墙{字段}价格字发红（{字段}不够），这次不用{字段}")
            if 发红.get("金币"):
                有金币图标 = False
            if 发红.get("圣水"):
                有圣水图标 = False
            if not 有金币图标 and not 有圣水图标:
                if self._整行买不起改逐块(上下文, "整行金币和圣水价格字都发红"):
                    return False
                self._标记资源不足并返回主世界(上下文, "城墙金币和圣水价格字都发红，资源不够")
                return False

            # 一旦开始刷墙（无论普通刷墙还是单边快满触发），不锁死另一种货币：
            # 优先花余额更高的货币（如快满的圣水），顺手把未满的金币也一并刷到不够资源为止。
            允许资源 = None

            安全资源 = self.选择可安全使用的升级资源(
                当前金币,
                当前圣水,
                金币费用,
                圣水费用,
                有金币图标,
                有圣水图标,
                允许资源=允许资源,
            )
            if 安全资源 is None:
                if self._整行买不起改逐块(上下文, "整行费用超过余额"):
                    return False
                self._标记资源不足并返回主世界(
                    上下文,
                    "没有确认到足够的城墙升级资源或升级费用",
                )
                return False

            # 此处已经通过资源余额、费用和按钮 OCR 三重确认，属于城墙面板
            # 内唯一允许的资源按钮输入。主页 HUD 可能仍露在面板后方，通用
            # 升级面板护栏会把它识别成“主页+升级详情”，因此仅在这一枚
            # 已验证按钮的点击期间放行，点击完成后立即恢复通用拦截。
            上下文._城墙升级资源点击中 = True
            try:
                if 安全资源 == "圣水":
                    上下文.置脚本状态("使用圣水升级")
                    点击成功 = 上下文.点击(圣水x, 圣水y, 延时=1000)
                else:
                    上下文.置脚本状态("使用金币升级")
                    点击成功 = 上下文.点击(金币x, 金币y, 延时=1000)
            finally:
                上下文._城墙升级资源点击中 = False
            if 点击成功 is False:
                上下文.置脚本状态(
                    "城墙升级资源入口点击未被安全输入层接受，未确认升级提交"
                )
                return False
            上下文.置脚本状态("城墙升级资源入口已点击，检查二次确认框")
            已提交 = self.确认城墙升级提交(上下文)
            if 已提交:
                self._记一笔城墙花费(上下文, 安全资源, 金币费用 if 安全资源 == "金币" else 圣水费用)
                from 模块 import 刷墙工人

                刷墙工人.记一笔(getattr(上下文, "数据库", None), "刷墙")
            return 已提交
        except Exception as e:
            上下文.置脚本状态(f"升级操作失败: {str(e)}")
            return False

    def 滑动屏幕(self, 上下文, 随机半径):
        """模拟滑动操作"""
        x = 399 if self.设置.是否刷主世界 else 450
        start_x = x + 随机半径
        start_y = 116 + 随机半径

        上下文.鼠标.移动到(start_x, start_y)
        上下文.鼠标.左键按下()

        for _ in range(10):
            上下文.鼠标.移动相对位置(0,random.randint(7,12))
            上下文.脚本延时(5)
        上下文.鼠标.左键抬起()

        上下文.脚本延时(random.randint(1000, 1500))

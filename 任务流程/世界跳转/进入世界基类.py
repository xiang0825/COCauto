from 工具包.异常记录 import 记录当前异常
import random
import time
from dataclasses import dataclass

import numpy as np

from 任务流程.基础任务框架 import 基础任务, 任务上下文
from 工具包.工具函数 import 生成贝塞尔轨迹
from 任务流程.世界跳转.世界识别器 import 世界识别器

from 模块.检测.模板匹配器 import 模板匹配引擎 as 模板匹配引擎  # noqa: F401  # 兼容旧模块导入路径
@dataclass
class 滑动配置:
    起点: tuple[int, int]
    终点: tuple[int, int]

class 进入世界任务基类(基础任务):
    # 世界切换船在当前国际服自适应画布中位于左下地图边缘。旧实现
    # 在全屏搜索 15~24 像素模板，容易把顶部资源/地图纹理当成船；
    # 这里限制搜索区，避免误点其它 UI。区域按 800×600 逻辑画布工作，
    # 由 ADB 屏幕层自动映射到任意实际分辨率。
    # 排除左下角护盾/攻城入口等固定 UI。拖动地图后，1280×720 实机
    # 的飞艇会落在 800×600 参考坐标约 x=225、y=417；旧区域只搜底边，
    # 会漏掉飞艇并把底部地图纹理当成入口。
    世界入口搜索区域 = (100, 350, 400, 590)
    # 旧船局部模板在首次主世界画面中容易得到 0.55~0.65 的地图纹理
    # 假分数；颜色/几何候选只用于记录和搜索线索，模板只保留高置信命中。
    世界入口最低分数 = 0.78
    # 镜头移动后飞艇可能离开原左下区域。子类可声明地图备用区；
    # 备用区仍只允许高置信模板命中，颜色候选绝不授权点击。
    世界入口备用搜索区域 = None
    # 入口素材来自旧版截图，和当前 MuMu 拉远后的飞艇尺寸并不一致。
    # 多尺度回退只给夜世界入口启用，并且限制在飞艇可能出现的海岸带；
    # 不能把整屏小图模板匹配结果直接当成可点击坐标。
    世界入口多尺度比例 = (0.50, 0.60, 0.70, 0.80, 0.90, 1.00, 1.20, 1.40)
    # 多尺度回退不得降低阈值：与固定模板同为 0.78，召回靠颜色复核补足。
    世界入口多尺度最低分数 = 0.78
    世界入口多尺度安全区域 = (120, 400, 340, 545)

    def __init__(self, 上下文: 任务上下文, 判断图标路径: str, 船模板路径: str, 状态文本: str,滑动参数: 滑动配置):
        super().__init__(上下文)
        self.判断图标路径 = 判断图标路径
        self.船模板路径 = 船模板路径
        self.状态文本 = 状态文本
        self.滑动配置 = 滑动参数
        self.世界识别 = 世界识别器(self.模板识别)
        self._上次世界识别日志 = None
        self._上次世界识别日志时间 = 0.0

    def 执行(self) -> bool:
        try:
            上下文 = self.上下文
            # 夜世界入口在转场动画或地图拖动帧中可能暂时不可见；该标志
            # 只表示“本轮没有找到入口”，不表示页面损坏。外层夜世界
            # 计划会据此退避后重试，避免把一次视觉漏检升级成线程异常。
            if self.状态文本 == "夜世界":
                setattr(上下文, "_夜世界入口暂不可用", False)
            # 活动/奖励面板会保留主世界 HUD，不能让世界识别器直接把
            # 背景主页当成可点击页面。先只关闭已经被专用检测器确认的
            # 右上角 X，失败或未识别时不发送任何额外输入。
            清理活动弹窗 = getattr(上下文, "清理主世界活动弹窗", None)
            if callable(清理活动弹窗) and 清理活动弹窗():
                上下文.置脚本状态("已关闭主世界活动/奖励弹窗，重新确认世界后再切换")
                上下文.脚本延时(500)
            关闭升级面板 = getattr(上下文, "关闭升级详情弹窗", None)
            if callable(关闭升级面板) and 关闭升级面板():
                上下文.置脚本状态("已关闭升级详情面板，重新确认世界后再切换")
                上下文.脚本延时(500)
            if getattr(上下文, "页面恢复失败", False):
                上下文.置脚本状态("切换世界前未确认主页，禁止入口点击")
                return False
            if bool(getattr(上下文, "_宝石保护已触发", False)) or self._存在内存保护(上下文):
                原因 = (
                    "宝石保护已触发"
                    if bool(getattr(上下文, "_宝石保护已触发", False))
                    else "内存保护已触发"
                )
                上下文.置脚本状态(f"{原因}，禁止进入{self.状态文本}或点击入口")
                return False
            if bool(getattr(上下文, "_城墙选中未取消", False)):
                from 任务流程.建造菜单公共 import 存在建筑选中操作条, 清除城墙选中标记

                if 存在建筑选中操作条(上下文) is False:
                    清除城墙选中标记(上下文, "新帧未见选中建筑操作条")
            if bool(getattr(上下文, "_城墙选中未取消", False)):
                # 城墙底部操作条会盖住船/入口，实机曾点到操作条“升级”打开升级窗。
                from 任务流程.建造菜单公共 import 选墙后复位视距并取消选中

                # 刷墙安全中止只约束刷墙任务本身；这里仍检查宝石保护与页面恢复失败，
                # 且复位前会用新帧确认是干净主页。
                选墙后复位视距并取消选中(上下文, "切换世界前", 检查刷墙中止=False)
                if bool(getattr(上下文, "_城墙选中未取消", False)) or getattr(
                    上下文, "页面恢复失败", False
                ):
                    上下文.置脚本状态("城墙选中状态未能取消，本轮不点击世界入口")
                    if self.状态文本 == "夜世界":
                        setattr(上下文, "_夜世界入口暂不可用", True)
                    return False
            if self.是否在目标世界():
                上下文.置脚本状态(f"已经在{self.状态文本}")
                return True
            if self._页面级确认目标世界(上下文):
                上下文.置脚本状态(f"页面识别已确认在{self.状态文本}，跳过入口点击")
                return True
            else:
                上下文.置脚本状态(f"开始尝试进入{self.状态文本}")

            按钮区域 = (0, 0, 800, 600)
            # MuMu 多显示截图、OCR 和受控拖动都可能让一轮搜索超过
            # 旧的 30 秒；飞艇常在最后一次拖动后才进入可见区域。给
            # 回切留出足够确认余量：MuMu display 的一条完整贝塞尔拖动
            # 可能需要约 4~8 秒，旧的 45 秒最多只覆盖部分安全路径，
            # 在拉远后的夜世界镜头中会把仍在画面外的飞艇误报为“未找到”。
            # 现在允许完整轮换一次有限路径（最多120秒），仍不会无限
            # 拖动；每次输入前继续经过前台、页面和异常详情护栏。
            超时时间 = 120
            开始时间 = time.time()
            未知页面轮次 = 0
            上次入口坐标 = None
            同一点点击次数 = 0
            误认入口坐标: list[tuple[int, int]] = []
            # rc182 #1：优先从上次成功命中入口前的拖动方向开始，而不是每次
            # 从第 0 条路径盲扫；无效拖动（地图无位移）的方向本轮不再重复。
            搜索滑动序号 = self._读取入口搜索记忆起点(上下文)
            最近拖动序号 = None
            无效拖动方向: set[int] = set()
            连续无效拖动 = 0
            同向无位移计数: dict[str, int] = {}
            本轮拖动次数 = 0
            二阶段切回尝试次数 = 0
            上次二阶段切回时间 = 0.0
            连续双低拖动次数 = 0
            已执行双低复位 = False

            while time.time() - 开始时间 < 超时时间:
                停止 = getattr(上下文, "停止事件", None)
                try:
                    if 停止 is not None and 停止.is_set():
                        上下文.置脚本状态(f"收到停止信号，中止进入{self.状态文本}")
                        return False
                except Exception:
                    记录当前异常()
                if bool(getattr(上下文, "_宝石保护已触发", False)) or self._存在内存保护(上下文):
                    原因 = (
                        "宝石保护已触发"
                        if bool(getattr(上下文, "_宝石保护已触发", False))
                        else "内存保护已触发"
                    )
                    上下文.置脚本状态(f"{原因}，中止进入{self.状态文本}")
                    return False
                保活 = getattr(上下文, "保活心跳", None)
                if callable(保活):
                    保活(f"等待进入{self.状态文本}")
                if callable(清理活动弹窗) and 清理活动弹窗():
                    上下文.置脚本状态("切换前再次关闭活动/奖励弹窗，暂停后重新识别")
                    上下文.脚本延时(500)
                if callable(关闭升级面板) and 关闭升级面板():
                    上下文.置脚本状态("切换前关闭升级详情面板，暂停后重新识别")
                    上下文.脚本延时(500)
                if getattr(上下文, "页面恢复失败", False):
                    上下文.置脚本状态("切换前面板处理后未确认主页，禁止入口点击")
                    return False
                if bool(getattr(上下文, "_城墙选中未取消", False)):
                    上下文.置脚本状态("建筑/城墙选中状态未取消，禁止继续点击世界入口")
                    if self.状态文本 == "夜世界":
                        setattr(上下文, "_夜世界入口暂不可用", True)
                    return False
                # 识别器在入口点击后的转场帧会返回 ``None`` 表示没有
                # 可靠证据；任务流程内部必须把它和字符串“未知”视为
                # 同一状态。若直接把 None 当作另一世界，下面会误发
                # 拖动，把转场画面拖乱并造成“回不去主世界”。
                当前世界 = self.识别当前世界().当前世界 or "未知"
                if 当前世界 == self.状态文本:
                    上下文.置脚本状态(f"成功进入{self.状态文本}")
                    return True
                if self._页面级确认目标世界(上下文):
                    上下文.置脚本状态(f"页面识别已确认成功进入{self.状态文本}")
                    return True

                # 未确认页面时绝不能点击、滑动或发送 ESC。过去这里会
                # 继续尝试拖动地图，启动中的 CoC 可能尚未完成渲染，任何
                # 手势都会把状态机带到不可复现的页面。连续短暂观察后安全
                # 停止，由上层记录现场，而不是“猜测”下一步操作。
                if 当前世界 == "未知":
                    未知页面轮次 += 1
                    上下文.置脚本状态(
                        f"世界未确认（第{未知页面轮次}/3次），禁止点击、滑动、ESC或返回键"
                    )
                    if 未知页面轮次 >= 3:
                        上下文.置脚本状态(
                            "世界识别连续失败，未发送任何输入；安全停止当前任务以保留游戏前台"
                        )
                        return False
                    上下文.脚本延时(1000)
                    continue

                屏幕图像 = 上下文.op.获取屏幕图像cv(*按钮区域)
                是否匹配, (x, y), 入口分数 = self.查找世界入口(屏幕图像)
                # 夜世界二阶段不存在回主世界飞艇，低分模板误匹配（如奥仔哨站/装饰）
                # 不得压过二阶段切回逻辑；仅保留高置信度（>=0.88）真实飞艇命中。
                if (
                    是否匹配
                    and self.状态文本 == "主世界"
                    and 当前世界 == "夜世界"
                    and float(入口分数) < 0.88
                    and self._是否处于夜世界二阶段(屏幕图像)
                ):
                    是否匹配 = False

                if 是否匹配 and any(
                    abs(int(x) - 坏x) <= 25 and abs(int(y) - 坏y) <= 25 for 坏x, 坏y in 误认入口坐标
                ):
                    是否匹配 = False
                if 是否匹配:
                    当前入口坐标 = (int(x), int(y))
                    if 当前入口坐标 == 上次入口坐标:
                        同一点点击次数 += 1
                    else:
                        上次入口坐标 = 当前入口坐标
                        同一点点击次数 = 1
                    # 真正的世界切换入口一次点击就应进入转场；同一
                    # 坐标连续两次仍停留在原世界，说明是低分误匹配或
                    # 入口被遮挡。
                    if 同一点点击次数 >= 2:
                        # rc265：以前在这里直接放弃，镜头偏到别处时（12/18 05:56 船不在画面里，
                        # 树林里一块误认成 0.78 分）每轮都点同一处、放弃、进待命。现在记下这个
                        # 位置不再点，接着拖地图找真入口；误认太多次才放弃。
                        误认入口坐标.append(当前入口坐标)
                        上次入口坐标 = None
                        同一点点击次数 = 0
                        if len(误认入口坐标) >= 3:
                            上下文.置脚本状态(
                                f"世界入口已误认 {len(误认入口坐标)} 处，点了都不转场，"
                                "停止入口点击并保留当前页面"
                            )
                            return False
                        上下文.置脚本状态(
                            f"同一世界入口{当前入口坐标[0]},{当前入口坐标[1]}连续点击后仍未转场，"
                            "当成误认，不再点这里，改为拖地图找"
                        )
                        continue
                    点击结果 = 上下文.点击(x, y)
                    if 点击结果 is False:
                        上下文.页面恢复失败 = True
                        上下文.置脚本状态(
                            f"世界入口{x},{y}未被输入层接受，停止继续切换和拖动"
                        )
                        return False
                    上下文.置脚本状态(
                        f"已确认世界入口（分数{入口分数:.2f}），尝试进入{self.状态文本}"
                    )
                    # 点击入口后先进入一个无输入确认窗口。转场动画可能
                    # 暂时保留上一世界资源栏；若立刻拖动地图，会把已经
                    # 成功切换的目标世界再次拖乱，随后永远等不到目标。
                    if self._等待目标世界确认(上下文):
                        self._记录入口搜索成功(
                            上下文, 最近拖动序号, 当前入口坐标, 开始时间, 本轮拖动次数
                        )
                        上下文.置脚本状态(f"入口转场确认成功进入{self.状态文本}")
                        return True
                    continue

                if self.状态文本 == "主世界" and 当前世界 == "夜世界":
                    需要一区复位, 复位原因 = self._是否需要强制一区锚点(
                        屏幕图像,
                        连续双低拖动次数=连续双低拖动次数,
                        已执行双低复位=已执行双低复位,
                    )
                else:
                    需要一区复位, 复位原因 = False, ""

                if 需要一区复位 and 复位原因 == "双低暗区":
                    已执行双低复位 = True
                    上下文.置脚本状态(
                        f"检测到镜头连续{连续双低拖动次数}次拖动处于双低暗区（无绿草/山洞岩与船），"
                        "尝试走建造菜单一阶段优先锚点安全复位镜头（最多1次）"
                    )
                    菜单复位 = getattr(self, "_通过建造菜单切回夜世界一阶段", None)
                    切回结果 = (
                        菜单复位(上下文)
                        if callable(菜单复位)
                        else self._尝试从夜世界二阶段切回一阶段(上下文, 屏幕图像)
                    )
                    if (
                        切回结果 == "中止"
                        or bool(getattr(上下文, "_城墙选中未取消", False))
                        or self._检查安全中止原因(上下文) is not None
                    ):
                        if bool(getattr(上下文, "_城墙选中未取消", False)):
                            上下文.置脚本状态(
                                "夜世界暗区锚点复位后建筑选中状态未取消，禁止继续点击世界入口"
                            )
                        return False
                    if 切回结果 == "成功":
                        连续双低拖动次数 = 0
                        无效拖动方向.clear()
                        同向无位移计数.clear()
                        连续无效拖动 = 0
                        搜索滑动序号 = 0
                        上次入口坐标 = None
                        同一点点击次数 = 0
                        开始时间 = time.time()
                        上下文.置脚本状态("已通过一阶段优先锚点复位镜头回一区，继续查找回主世界飞艇")
                    continue

                if 需要一区复位:
                    上限 = max(
                        0,
                        int(getattr(self, "夜世界二阶段切回最大尝试次数", 2) or 0),
                    )
                    冷却秒 = float(
                        getattr(self, "夜世界二阶段切回冷却秒", 8.0) or 0.0
                    )
                    if 二阶段切回尝试次数 >= 上限:
                        上下文.置脚本状态(
                            "当前停留在夜世界二阶段（奥仔前哨/山洞区域），切回一阶段已达上限"
                            f"（{二阶段切回尝试次数}/{上限}），停止无效找船拖动"
                        )
                        break
                    现在 = time.time()
                    if (
                        二阶段切回尝试次数 > 0
                        and 冷却秒 > 0
                        and (现在 - 上次二阶段切回时间) < 冷却秒
                    ):
                        等待毫秒 = int(
                            min(
                                2000,
                                max(200, (冷却秒 - (现在 - 上次二阶段切回时间)) * 1000),
                            )
                        )
                        上下文.脚本延时(等待毫秒)
                        continue
                    二阶段切回尝试次数 += 1
                    上次二阶段切回时间 = time.time()
                    上下文.置脚本状态(
                        "检测到处于夜世界二阶段（奥仔前哨/山洞区域，无回主世界船），"
                        f"尝试安全切回夜世界一阶段（第{二阶段切回尝试次数}/{上限}次）"
                    )
                    切回结果 = self._尝试从夜世界二阶段切回一阶段(上下文, 屏幕图像)
                    if (
                        切回结果 == "中止"
                        or bool(getattr(上下文, "_城墙选中未取消", False))
                        or self._检查安全中止原因(上下文) is not None
                    ):
                        if bool(getattr(上下文, "_城墙选中未取消", False)):
                            上下文.置脚本状态(
                                "夜世界二阶段切回后建筑选中状态未取消，禁止继续点击世界入口"
                            )
                        return False
                    if 切回结果 == "成功":
                        无效拖动方向.clear()
                        同向无位移计数.clear()
                        连续无效拖动 = 0
                        连续双低拖动次数 = 0
                        搜索滑动序号 = 0
                        上次入口坐标 = None
                        同一点点击次数 = 0
                        # 切回一阶段（含开/关建造菜单与复位视距）会消耗约 40~60 秒，
                        # 重置本轮找船超时计时起点，避免把后续海岸拖动搜索挤爆超时。
                        开始时间 = time.time()
                        上下文.置脚本状态("已切回夜世界一阶段，继续查找回主世界飞艇")
                    continue

                # 只有已确认处于另一世界时，才允许拖动地图寻找入口。
                # 这条路径没有任何 ESC/返回键恢复逻辑。
                上下文.置脚本状态(
                    f"当前已确认处于{当前世界}，未找到{self.状态文本}入口；仅拖动地图搜索"
                )
                上次入口坐标 = None
                同一点点击次数 = 0
                路径总数 = self._搜索路径数量()
                if 路径总数 > 0 and len(无效拖动方向) >= 路径总数:
                    上下文.置脚本状态(
                        f"所有{路径总数}个拖动方向均无地图位移，提前结束本轮{self.状态文本}入口搜索"
                    )
                    break
                for _ in range(max(1, 路径总数)):
                    if 路径总数 <= 0 or (搜索滑动序号 % 路径总数) not in 无效拖动方向:
                        break
                    搜索滑动序号 += 1
                本次序号 = (搜索滑动序号 % 路径总数) if 路径总数 > 0 else 0
                滑动参数 = self._获取本轮搜索滑动配置(搜索滑动序号)
                搜索滑动序号 += 1
                拖动前缩略 = self._地图区缩略图(屏幕图像)
                self.滑动屏幕(上下文, 滑动参数.起点, 滑动参数.终点)
                本轮拖动次数 += 1
                最近拖动序号 = 本次序号
                # 地图拖动不是无风险动作：实机复测中穿过基地中央的轨迹
                # 会打开野蛮人之王详情。拖动结束后立即做一次专用复核，
                # 只允许安全关闭右上角 X；若关闭后已回到目标主页就结束
                # 当前切换，否则禁止继续拖动，避免点到绿色资源确认按钮。
                关闭意外英雄详情 = getattr(
                    上下文, "关闭意外英雄升级详情弹窗", None
                )
                if callable(关闭意外英雄详情):
                    try:
                        已关闭详情 = bool(关闭意外英雄详情())
                    except Exception as 异常:
                        上下文.页面恢复失败 = True
                        上下文.置脚本状态(
                            f"拖动后英雄详情复核异常，停止世界入口搜索：{异常}"
                        )
                        return False
                    if 已关闭详情:
                        if self._页面级确认目标世界(上下文):
                            上下文.置脚本状态(
                                f"拖动误触详情后已恢复并确认{self.状态文本}主页"
                            )
                            return True
                        上下文.置脚本状态(
                            "拖动误触详情已关闭，但目标世界未确认；停止本轮搜索"
                        )
                        return False
                    if getattr(上下文, "_意外英雄详情已检测", False):
                        上下文.置脚本状态(
                            "拖动后确认处于英雄详情且未完成安全恢复，禁止继续拖动"
                        )
                        return False
                上下文.脚本延时(1000)
                if self._拖动无地图位移(上下文, 拖动前缩略):
                    无效拖动方向.add(本次序号)
                    连续无效拖动 += 1
                    当前方向 = self._滑动方向标签(滑动参数)
                    同向无位移计数[当前方向] = 同向无位移计数.get(当前方向, 0) + 1
                    上下文.置脚本状态(
                        f"第{本次序号 + 1}条拖动路径后地图无位移（已到边缘），本轮不再重复该方向"
                        f"（连续无效{连续无效拖动}次）"
                    )
                    if 同向无位移计数[当前方向] >= 2 and 路径总数 > 0:
                        路径列表 = getattr(self, "世界入口搜索滑动路径", None) or ()
                        for 索引, 候选路径 in enumerate(路径列表):
                            if self._滑动方向标签(候选路径) == 当前方向:
                                无效拖动方向.add(索引)
                        # 连续 2 步同向顶边无位移：立即跳到下一正交方向
                        当前轴 = "横" if 当前方向 in {"东", "西"} else "纵"
                        for 偏移 in range(路径总数):
                            候选序号 = (搜索滑动序号 + 偏移) % 路径总数
                            if 候选序号 in 无效拖动方向:
                                continue
                            候选方向 = self._滑动方向标签(路径列表[候选序号])
                            候选轴 = "横" if 候选方向 in {"东", "西"} else "纵"
                            if 候选轴 != 当前轴:
                                搜索滑动序号 = 候选序号
                                上下文.置脚本状态(
                                    f"{当前方向}向连续{同向无位移计数[当前方向]}次顶边无位移，"
                                    f"立即跳至正交方向（第{候选序号 + 1}条：{候选方向}）"
                                )
                                break
                    if 连续无效拖动 >= self.入口搜索连续无效拖动上限:
                        上下文.置脚本状态(
                            f"连续{连续无效拖动}次拖动地图无位移，停止空拖并进入退避"
                        )
                        break
                else:
                    连续无效拖动 = 0
                判双低 = getattr(self, "_是否处于双低暗区", None)
                if callable(判双低) and 判双低(屏幕图像):
                    连续双低拖动次数 += 1
                else:
                    连续双低拖动次数 = 0

            if self.状态文本 == "夜世界":
                setattr(上下文, "_夜世界入口暂不可用", True)
                退避秒 = self._登记入口搜索失败并取退避秒(上下文)
                请求等待 = getattr(上下文, "请求任务计划等待", None)
                if callable(请求等待):
                    请求等待(退避秒, "夜世界入口暂不可用")
                else:
                    上下文.任务计划等待秒 = max(
                        float(退避秒),
                        float(getattr(上下文, "任务计划等待秒", 0.0) or 0.0),
                    )
                    上下文._任务计划等待原因 = "夜世界入口暂不可用"
                上下文.置脚本状态(
                    f"本轮未确认夜世界入口，保持主世界并退避{int(退避秒)}秒后重试；"
                    "禁止继续读取夜世界资源或发送夜世界操作"
                )
                return False
            raise RuntimeError(f"操作超时：未找到{self.状态文本}入口")
        except Exception as e:
            记录当前异常()
            self.异常处理(e)
            return False


    # ------------------------------------------------------------------
    # rc184：安全中止检查与夜世界二阶段（奥仔前哨/山洞区域）切回一阶段导航钩子
    # ------------------------------------------------------------------
    夜世界二阶段切回最大尝试次数 = 2
    夜世界二阶段切回冷却秒 = 8.0

    @staticmethod
    def _存在内存保护(上下文) -> bool:
        if bool(getattr(上下文, "_内存保护已触发", False)):
            return True
        标志 = getattr(上下文, "内存保护标志", None)
        try:
            return bool(标志 is not None and 标志.is_set())
        except Exception:
            记录当前异常()
            return False

    @classmethod
    def _检查安全中止原因(cls, 上下文) -> str | None:
        停止 = getattr(上下文, "停止事件", None)
        try:
            if 停止 is not None and 停止.is_set():
                return "收到停止信号"
        except Exception:
            记录当前异常()
        if bool(getattr(上下文, "页面恢复失败", False)):
            return "页面恢复失败标记已置位"
        if bool(getattr(上下文, "_宝石保护已触发", False)):
            return "宝石保护已触发"
        if cls._存在内存保护(上下文):
            return "内存保护已触发"
        return None

    def _是否处于夜世界二阶段(self, 屏幕图像) -> bool:
        return False

    def _是否需要强制一区锚点(
        self, 屏幕图像, 连续双低拖动次数: int = 0, 已执行双低复位: bool = False
    ) -> tuple[bool, str]:
        if self._是否处于夜世界二阶段(屏幕图像):
            return True, "二阶段"
        return False, ""

    @staticmethod
    def _滑动方向标签(滑动: 滑动配置) -> str:
        try:
            dx = int(滑动.终点[0]) - int(滑动.起点[0])
            dy = int(滑动.终点[1]) - int(滑动.起点[1])
        except (AttributeError, TypeError, ValueError, IndexError):
            return "未知"
        if abs(dx) >= abs(dy):
            return "东" if dx < 0 else "西"
        return "北" if dy > 0 else "南"

    def _尝试从夜世界二阶段切回一阶段(self, 上下文, 屏幕图像) -> str:
        return "失败"

    def _页面级确认目标世界(self, 上下文) -> bool:
        """用点击护栏的页级结果补充世界资源识别的转场过渡帧。

        世界切换后的短暂画面可能同时保留上一世界资源栏和当前世界
        的主页 UI，单独依赖资源模板会把已经完成的切换误判为原世界。
        页级识别只有在明确得到目标主页、目标世界和足够置信度时才可
        确认，不会对未知页或战斗/结算页发送任何输入。
        """
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return False
        try:
            try:
                结果 = 识别(强制=True)
            except TypeError:
                结果 = 识别()
        except Exception as 异常:
            上下文.置脚本状态(f"页面级世界确认失败：{异常}")
            return False
        页面 = str(getattr(结果, "页面", "") or "")
        世界 = str(getattr(结果, "世界", "") or "")
        可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
        return (
            页面 == f"{self.状态文本}主页"
            and 世界 == self.状态文本
            and 可信度 >= 0.70
        )

    def _等待目标世界确认(self, 上下文, 尝试次数: int = 5) -> bool:
        """点击入口后用多帧确认目标世界，期间不发送任何输入。"""
        尝试次数 = max(1, int(尝试次数))
        for 序号 in range(尝试次数):
            try:
                if self.识别当前世界().当前世界 == self.状态文本:
                    return True
            except Exception as 异常:
                上下文.置脚本状态(f"入口转场世界识别失败：{异常}")
            if self._页面级确认目标世界(上下文):
                return True
            if 序号 + 1 < 尝试次数:
                上下文.脚本延时(500)
        return False

    # ------------------------------------------------------------------
    # rc182 #1：找船记忆、无效拖动检测与阶梯退避
    # ------------------------------------------------------------------
    入口搜索连续无效拖动上限 = 3
    入口搜索退避阶梯 = (60, 180, 300)
    # 拖动前后地图区缩略图平均差低于该值视为地图没有移动（到达边缘或
    # 输入层吞掉拖动）。正常拖动整幅地图平移，差值通常远大于 10。
    入口搜索无位移阈值 = 3.0
    入口搜索地图区 = (120, 120, 680, 520)

    def _入口搜索记忆表(self, 上下文) -> dict:
        表 = getattr(上下文, "_世界入口搜索记忆", None)
        if not isinstance(表, dict):
            表 = {}
            try:
                setattr(上下文, "_世界入口搜索记忆", 表)
            except Exception:
                记录当前异常()
        return 表

    def _搜索路径数量(self) -> int:
        路径列表 = getattr(self, "世界入口搜索滑动路径", None)
        try:
            return len(路径列表) if 路径列表 else 0
        except TypeError:
            return 0

    def _读取入口搜索记忆起点(self, 上下文) -> int:
        记忆 = self._入口搜索记忆表(上下文).get(self.状态文本)
        if not isinstance(记忆, dict):
            return 0
        序号 = 记忆.get("滑动序号")
        路径总数 = self._搜索路径数量()
        if 序号 is None or 路径总数 <= 0:
            return 0
        try:
            序号 = int(序号) % 路径总数
        except (TypeError, ValueError):
            return 0
        try:
            上下文.置脚本状态(
                f"沿用上次成功找到{self.状态文本}入口的拖动方向（第{序号 + 1}条）优先搜索"
            )
        except Exception:
            记录当前异常()
        return 序号

    def _记录入口搜索成功(self, 上下文, 滑动序号, 坐标, 开始时间, 拖动次数) -> None:
        耗时 = max(0.0, time.time() - float(开始时间 or time.time()))
        表 = self._入口搜索记忆表(上下文)
        旧 = 表.get(self.状态文本) if isinstance(表.get(self.状态文本), dict) else {}
        表[self.状态文本] = {
            # 未拖动就命中时保留上次方向，避免把有效记忆清空。
            "滑动序号": 滑动序号 if 滑动序号 is not None else 旧.get("滑动序号"),
            "坐标": tuple(int(v) for v in 坐标) if 坐标 else None,
            "时间": time.time(),
            "耗时秒": round(耗时, 2),
            "拖动次数": int(拖动次数 or 0),
        }
        try:
            setattr(上下文, "_世界入口连续失败次数", 0)
            统计 = getattr(上下文, "_世界入口找船耗时记录", None)
            if not isinstance(统计, list):
                统计 = []
                setattr(上下文, "_世界入口找船耗时记录", 统计)
            统计.append((self.状态文本, round(耗时, 2), int(拖动次数 or 0)))
            del 统计[:-50]
            上下文.置脚本状态(
                f"[找船] {self.状态文本}入口命中：耗时{耗时:.1f}s，拖动{int(拖动次数 or 0)}次"
            )
        except Exception:
            记录当前异常()

    def _登记入口搜索失败并取退避秒(self, 上下文) -> int:
        try:
            次数 = int(getattr(上下文, "_世界入口连续失败次数", 0) or 0) + 1
        except (TypeError, ValueError):
            次数 = 1
        try:
            setattr(上下文, "_世界入口连续失败次数", 次数)
        except Exception:
            记录当前异常()
        阶梯 = self.入口搜索退避阶梯
        return int(阶梯[min(len(阶梯), 次数) - 1])

    def _地图区缩略图(self, 屏幕图像):
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2 or 屏幕图像.size == 0:
            return None
        try:
            import cv2

            图像 = 屏幕图像
            if 图像.shape[1] != 800 or 图像.shape[0] != 600:
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            左, 上, 右, 下 = self.入口搜索地图区
            区域 = 图像[上:下, 左:右]
            if 区域.ndim == 3:
                区域 = cv2.cvtColor(区域, cv2.COLOR_BGR2GRAY)
            return cv2.resize(区域, (70, 50), interpolation=cv2.INTER_AREA).astype(np.int16)
        except Exception:
            记录当前异常()
            return None

    def _拖动无地图位移(self, 上下文, 拖动前缩略) -> bool:
        """拖动后地图区几乎不变即视为空拖；读图失败一律按“有位移”处理。"""
        if 拖动前缩略 is None:
            return False
        try:
            屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            return False
        拖动后缩略 = self._地图区缩略图(屏幕图像)
        if 拖动后缩略 is None or 拖动后缩略.shape != 拖动前缩略.shape:
            return False
        差值 = float(np.mean(np.abs(拖动后缩略 - 拖动前缩略)))
        return 差值 < float(self.入口搜索无位移阈值)

    def _获取本轮搜索滑动配置(self, 序号: int) -> 滑动配置:
        """返回不会触碰系统/功能栏的地图搜索方向。"""
        路径列表 = getattr(self, "世界入口搜索滑动路径", None)
        if not 路径列表:
            return self.滑动配置
        try:
            return 路径列表[int(序号) % len(路径列表)]
        except (TypeError, ValueError, IndexError):
            return self.滑动配置


    def 是否在目标世界(self) -> bool:
        """用资源栏和世界入口共同确认当前世界。

        旧实现把一个 15~19 像素的小图标放在整屏搜索，地图动画很容易
        误命中。现在世界识别器只搜索右上角资源栏和左下角入口，并记录
        主/夜两套分数；分数接近时返回 False，让执行流程先恢复页面，
        不在未知页面继续点击。
        """
        识别结果 = self.识别当前世界()
        return 识别结果.当前世界 == self.状态文本

    def 查找世界入口(self, 屏幕图像):
        """只在左下安全区域查找世界切换船并返回逻辑画布坐标。

        船素材是早期采集的极小局部图，当前测试服缩放后分数会随镜头
        变化。这里使用多模板最佳分数而不是首个模板布尔命中，再叠加
        固定安全区域、可选地图备用区域和 0.78 下限。模板命中的是船帆
        局部；主世界进入夜世界的多尺度路径和夜世界回主世界的顶部
        飞艇分别使用各自的实机点击换算，点击后仍会重新识别世界，
        不会把普通地图纹理当成成功转场。
        """
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2:
            return False, (0, 0), 0.0

        # 世界入口坐标和模板区域统一按 800×600 逻辑画布计算。正常
        # 路径会由 ADB屏幕先完成缩放，但部分旧适配器/启动过渡帧可能
        # 直接传入 MuMu 的 1280×720 原图；若把原图按逻辑坐标裁剪，
        # 右上飞艇会被裁到搜索区之外，表现为“入口明明在画面上却找不到”。
        # 这里再做一次轻量归一化，保证入口识别不会依赖调用方的截图层。
        if 屏幕图像.shape[1] != 800 or 屏幕图像.shape[0] != 600:
            try:
                import cv2
                屏幕图像 = cv2.resize(
                    屏幕图像, (800, 600), interpolation=cv2.INTER_AREA
                )
            except Exception:
                记录当前异常()
                return False, (0, 0), 0.0
        左, 上, 右, 下 = self.世界入口搜索区域
        高, 宽 = 屏幕图像.shape[:2]
        左 = max(0, min(宽, int(左)))
        右 = max(左, min(宽, int(右)))
        上 = max(0, min(高, int(上)))
        下 = max(上, min(高, int(下)))
        区域 = 屏幕图像[上:下, 左:右]
        if 区域.size == 0:
            return False, (0, 0), 0.0

        # 当前国际服实机的船体会随拉远视距缩放，旧采集模板有时只会
        # 命中船帆旁边的地图纹理。颜色/几何条件只用于诊断和搜索线索，
        # 不直接生成点击；最终必须由安全区域内的高置信船模板授权。
        try:
            import cv2

            hsv = cv2.cvtColor(区域, cv2.COLOR_BGR2HSV)
            橙红 = cv2.inRange(
                hsv,
                np.array((0, 70, 60), dtype=np.uint8),
                np.array((28, 255, 255), dtype=np.uint8),
            )
            橙红 |= cv2.inRange(
                hsv,
                np.array((168, 70, 60), dtype=np.uint8),
                np.array((180, 255, 255), dtype=np.uint8),
            )
            橙红 = cv2.morphologyEx(
                橙红,
                cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)),
            )
            数量, _, 统计, 重心 = cv2.connectedComponentsWithStats(橙红, 8)
            颜色候选 = []
            for 索引 in range(1, 数量):
                局部x, 局部y, 方宽, 方高, 面积 = [int(v) for v in 统计[索引]]
                if (
                    面积 < 300
                    or 方宽 < 25
                    or 方高 < 25
                    or 方宽 > 90
                    or 方高 > 90
                    or not 0.35 <= 方宽 / max(1, 方高) <= 2.5
                ):
                    continue
                中心x, 中心y = 重心[索引]
                全局中心x = float(中心x) + 左
                全局中心y = float(中心y) + 上
                # 真实飞艇位于左下海岸带；普通地图建筑也会产生橙色
                # 连通块，实机曾将 x≈166,y≈384 的建筑误判成飞艇。
                # 收窄到真实海岸船体的 x/y 带，模板低分时也不能靠
                # 任意橙色块直接点击。
                if not (200 <= 全局中心x <= 320 and 390 <= 全局中心y <= 500):
                    continue
                颜色候选.append((面积, 局部x, 局部y, 方宽, 方高, 重心[索引]))
            if 颜色候选:
                # 颜色候选只作为调试/搜索线索，禁止单独产生点击。
                # 实机已复现普通建筑也能满足橙色几何条件；只有后面的
                # 高置信船模板才能授权输入，未命中时让上层拖动地图后
                # 重新搜索。
                pass
        except (AttributeError, TypeError, ValueError, cv2.error):
            pass

        最佳匹配 = getattr(self.模板识别, "执行最佳匹配", None)
        if callable(最佳匹配):
            # 先扫原有窄区域，保留历史坐标与误点护栏；低分时再扫
            # 子类声明的地图备用区，解决镜头移动后飞艇离开左下带的问题。
            区域列表 = [(区域, 左, 上)]
            备用区域 = getattr(self, "世界入口备用搜索区域", None)
            if 备用区域:
                try:
                    备用左, 备用上, 备用右, 备用下 = [int(v) for v in 备用区域]
                    if (备用左, 备用上, 备用右, 备用下) != (左, 上, 右, 下):
                        备用左 = max(0, min(宽, 备用左))
                        备用右 = max(备用左, min(宽, 备用右))
                        备用上 = max(0, min(高, 备用上))
                        备用下 = max(备用上, min(高, 备用下))
                        备用图像 = 屏幕图像[备用上:备用下, 备用左:备用右]
                        if 备用图像.size:
                            区域列表.append((备用图像, 备用左, 备用上))
                except (TypeError, ValueError):
                    pass

            最高分数 = 0.0
            for 候选区域, 候选左, 候选上 in 区域列表:
                try:
                    分数, 中心, 命中路径 = 最佳匹配(候选区域, self.船模板路径)
                    分数 = float(分数)
                    最高分数 = max(最高分数, 分数)
                    if 分数 >= self.世界入口最低分数:
                        中心x = int(中心[0]) + 候选左
                        中心y = int(中心[1]) + 候选上
                        专用偏移 = self._整船模板点击偏移(命中路径)
                        if 专用偏移 is not None:
                            # rc182 #1：16:9 新版整船模板命中的是船体本身，
                            # 直接点船体中心附近，不套用旧船帆模板的 (-25,+26)。
                            点击x = max(0, min(799, 中心x + 专用偏移[0]))
                            点击y = max(0, min(599, 中心y + 专用偏移[1]))
                        else:
                            点击x, 点击y = self._固定模板点击坐标(中心x, 中心y)
                        命中框 = self._船模板命中框(中心x, 中心y, 命中路径)
                        if not self._入口候选安全(
                            屏幕图像, 中心x, 中心y, 点击x, 点击y, 命中框
                        ):
                            continue
                        return True, (点击x, 点击y), 分数
                except Exception:
                    记录当前异常()
                    continue
            多尺度命中, 多尺度坐标, 多尺度分数 = self._多尺度入口匹配(屏幕图像)
            if 多尺度命中:
                return 多尺度命中, 多尺度坐标, 多尺度分数
            反推命中, 反推坐标, 反推分数 = self._圣水车反推入口(屏幕图像)
            if 反推命中:
                return 反推命中, 反推坐标, 反推分数
            return False, (0, 0), max(最高分数, 多尺度分数)

        # 兼容旧测试替身/旧识图引擎，没有最佳分数接口时仍使用安全区域。
        try:
            命中, 中心, _ = self.模板识别.执行匹配(
                区域, self.船模板路径, 相似度阈值=self.世界入口最低分数
            )
            if 命中:
                中心x = int(中心[0]) + 左
                中心y = int(中心[1]) + 上
                点击x, 点击y = self._固定模板点击坐标(中心x, 中心y)
                # 旧接口不返回命中模板，按模板集中最大的尺寸保守估计命中框。
                命中框 = self._船模板命中框(中心x, 中心y, None)
                if self._入口候选安全(屏幕图像, 中心x, 中心y, 点击x, 点击y, 命中框):
                    return True, (点击x, 点击y), 1.0
        except Exception:
            记录当前异常()
        多尺度命中, 多尺度坐标, 多尺度分数 = self._多尺度入口匹配(屏幕图像)
        if 多尺度命中:
            return 多尺度命中, 多尺度坐标, 多尺度分数
        return False, (0, 0), 多尺度分数

    # ------------------------------------------------------------------
    # 入口候选安全复核：飞艇误中 HUD 会把输入送到 HUD 按钮，属于安全问题；
    # 宁可不点，交给地图拖动搜索。
    # ------------------------------------------------------------------
    def _入口点击点不在HUD(self, x, y, 中心=None) -> bool:
        from 模块.画面几何 import 点在主页HUD内

        if 点在主页HUD内(int(x), int(y)):
            return False
        if 中心 is not None and 点在主页HUD内(int(中心[0]), int(中心[1]), 边距=0):
            return False
        return True

    # 无法加载命中模板时使用的保守命中框尺寸（现有船模板最大 24×22）。
    船模板默认命中框尺寸 = (24, 24)

    def _船模板命中框(self, 中心x: int, 中心y: int, 模板路径=None):
        """返回模板命中框 (左, 上, 右, 下)。

        已知命中模板时用其实际尺寸；未知时取船模板集中最大尺寸，且不小于
        默认尺寸，宁可多拒绝也不漏判与 HUD 的重叠。
        """
        加载 = getattr(getattr(self, "模板识别", None), "_安全加载模板", None)
        if 模板路径:
            路径列表 = [模板路径]
        else:
            原路径 = getattr(self, "船模板路径", "") or ""
            路径列表 = 原路径.split("|") if isinstance(原路径, str) else list(原路径)
        宽, 高 = 0, 0
        for 路径 in 路径列表:
            try:
                模板 = 加载(str(路径).strip()) if callable(加载) else None
                模板高, 模板宽 = (int(v) for v in 模板.shape[:2])
            except Exception:
                记录当前异常()
                continue
            宽, 高 = max(宽, 模板宽), max(高, 模板高)
        if not 模板路径 or 宽 <= 0 or 高 <= 0:
            宽 = max(宽, self.船模板默认命中框尺寸[0])
            高 = max(高, self.船模板默认命中框尺寸[1])
        左 = int(中心x) - 宽 // 2
        上 = int(中心y) - 高 // 2
        return 左, 上, 左 + 宽, 上 + 高

    @staticmethod
    def _命中框压HUD(命中框) -> bool:
        """所有飞艇命中路径共用：命中框与任一主页 HUD 排除区重叠即为 True。"""
        from 模块.画面几何 import 区域与主页HUD重叠

        if 命中框 is None:
            return True
        return 区域与主页HUD重叠(命中框)

    def _入口候选安全(self, 屏幕图像, 中心x, 中心y, 点击x, 点击y, 命中框=None) -> bool:
        """固定模板命中必须避开 HUD；回主世界飞艇还需红白船体颜色证据。"""
        if 命中框 is None:
            命中框 = self._船模板命中框(中心x, 中心y, None)
        if self._命中框压HUD(命中框):
            self._HUD内入口候选 = (int(点击x), int(点击y))
            self._记录入口拒绝(
                f"入口候选命中框{tuple(int(v) for v in 命中框)}与固定 HUD 区域重叠，拒绝点击"
            )
            return False
        if not self._入口点击点不在HUD(点击x, 点击y, (中心x, 中心y)):
            self._HUD内入口候选 = (int(点击x), int(点击y))      # 不能点，但清障探测要避开它
            self._记录入口拒绝(f"入口候选{点击x},{点击y}落在固定 HUD 区域，拒绝点击")
            return False
        if getattr(self, "状态文本", "") != "主世界":
            return True
        try:
            import cv2

            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
        except Exception:
            记录当前异常()
            return False
        if self._主世界飞艇候选颜色可信(hsv, 中心x, 中心y) or self._红白帆颜色可信(
            hsv, 中心x, 中心y
        ):
            return True
        self._记录入口拒绝(f"入口候选{点击x},{点击y}缺少红白船体颜色证据，拒绝点击")
        return False

    def _记录入口拒绝(self, 文本: str) -> None:
        上下文 = getattr(self, "上下文", None)
        置状态 = getattr(上下文, "置脚本状态", None)
        if not callable(置状态):
            return
        上次 = getattr(self, "_上次入口拒绝日志", None)
        if 上次 == 文本:
            return
        self._上次入口拒绝日志 = 文本
        try:
            置状态(文本)
        except Exception:
            记录当前异常()

    @staticmethod
    def _红白帆颜色可信(hsv, 中心x: int, 中心y: int) -> bool:
        """新版回主世界飞艇：红白竖条纹帆 + 周围深色水面。"""
        try:
            高, 宽 = hsv.shape[:2]
            局部 = hsv[max(0, 中心y - 30):min(高, 中心y + 30),
                      max(0, 中心x - 26):min(宽, 中心x + 26)]
            if 局部.size == 0:
                return False
            红色 = (
                ((局部[:, :, 0] <= 12) | (局部[:, :, 0] >= 168))
                & (局部[:, :, 1] >= 90)
                & (局部[:, :, 2] >= 80)
            )
            白色 = (局部[:, :, 1] <= 70) & (局部[:, :, 2] >= 170)
            红覆盖率 = float(红色.mean())
            白覆盖率 = float(白色.mean())
            if not (0.05 <= 红覆盖率 <= 0.55 and 白覆盖率 >= 0.04):
                return False
            # 红白条纹：同一行内红/白交替，排除纯红按钮或白色文字。
            交替行 = 0
            for 行 in range(0, 局部.shape[0], 3):
                标记 = np.where(红色[行], 1, np.where(白色[行], 2, 0))
                标记 = 标记[标记 > 0]
                if 标记.size >= 4 and int(np.count_nonzero(np.diff(标记))) >= 2:
                    交替行 += 1
            if 交替行 < 3:
                return False
            周边 = hsv[max(0, 中心y - 60):min(高, 中心y + 60),
                      max(0, 中心x - 60):min(宽, 中心x + 60)]
            水面 = (
                (周边[:, :, 0] >= 90) & (周边[:, :, 0] <= 130)
                & (周边[:, :, 1] >= 40) & (周边[:, :, 2] >= 25) & (周边[:, :, 2] <= 160)
            )
            return float(水面.mean()) >= 0.12
        except (AttributeError, TypeError, ValueError, IndexError):
            return False

    # 新版夜世界：回主世界飞艇停在码头旁，圣水车在码头陆地一侧。
    # 1280×720 实拍（tests/回放样本/16比9/night_home_boat_cart_*）中
    # 圣水车模板中心约 (551,117)，飞艇船体约 (688,63)（逻辑画布）。
    圣水车到飞艇偏移 = (137, -54)

    def _圣水车反推入口(self, 屏幕图像):
        """回主世界：由圣水车模板反推飞艇；必须避开 HUD 且通过红白帆颜色复核。"""
        if getattr(self, "状态文本", "") != "主世界":
            return False, (0, 0), 0.0
        匹配 = getattr(self.模板识别, "执行原尺度优先匹配", None)
        if not callable(匹配):
            return False, (0, 0), 0.0
        try:
            import cv2

            # 原尺度优先，未达阈值才按几何尺度回退；阈值不降。
            命中, 分数, 中心, _, (sx, sy), 命中框 = 匹配(
                屏幕图像, "夜世界圣水车_16比9.bmp", 0.78
            )
            分数 = float(分数)
            if not 命中 or self._命中框压HUD(命中框):
                return False, (0, 0), 0.0
            # 偏移随 UI/地图缩放与模板尺度同比例变化。
            飞艇x = int(round(int(中心[0]) + self.圣水车到飞艇偏移[0] * float(sx)))
            飞艇y = int(round(int(中心[1]) + self.圣水车到飞艇偏移[1] * float(sy)))
            if not (0 <= 飞艇x < 800 and 0 <= 飞艇y < 600):
                return False, (0, 0), 0.0
            # 反推得到的飞艇没有自己的模板命中，按船模板集最大尺寸（≥24×24）
            # 生成命中框，与其它飞艇路径共用同一重叠检查，任何重叠即拒绝。
            飞艇命中框 = self._船模板命中框(飞艇x, 飞艇y, None)
            if self._命中框压HUD(飞艇命中框) or not self._入口点击点不在HUD(飞艇x, 飞艇y):
                self._记录入口拒绝(
                    f"由圣水车推得的飞艇{飞艇x},{飞艇y}（命中框{飞艇命中框}）被 HUD 遮挡，"
                    "拒绝点击，改为拖动地图"
                )
                return False, (0, 0), 0.0
            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
            if not self._红白帆颜色可信(hsv, 飞艇x, 飞艇y):
                self._记录入口拒绝(
                    f"由圣水车推得的飞艇{飞艇x},{飞艇y}缺少红白帆证据，拒绝点击"
                )
                return False, (0, 0), 0.0
            return True, (飞艇x, 飞艇y), 分数
        except Exception:
            记录当前异常()
            return False, (0, 0), 0.0

    # rc182 #1：16:9 新版整船模板（文件名前缀）→ 相对模板中心的点击偏移。
    # _1 为整船（帆+船身，中心在帆中下部），_2 为仅帆（船身被底栏遮住一半时）。
    整船模板点击偏移 = {"夜世界的船16比9_1": (0, 6), "夜世界的船16比9_2": (5, 12)}

    def _整船模板点击偏移(self, 命中路径) -> tuple[int, int] | None:
        名称 = str(命中路径 or "").replace("\\", "/").rsplit("/", 1)[-1]
        for 前缀, 偏移 in (getattr(self, "整船模板点击偏移", None) or {}).items():
            if 名称.startswith(前缀):
                return int(偏移[0]), int(偏移[1])
        return None

    def _固定模板点击坐标(self, 中心x: int, 中心y: int) -> tuple[int, int]:
        """把固定船帆模板中心换算为当前版本的可点击船体坐标。"""
        # 回主世界的飞艇在夜世界当前镜头中贴着画布上边缘，模板只
        # 命中 y≈6..20 的帆；旧版 (-25,+26) 会把点击送进资源 HUD，
        # 因而看起来像“找到入口但不转场”。该场景实机确认 y=2 的
        # 帆边缘可以触发转场。其它固定模板继续保留历史换算。
        if getattr(self, "状态文本", "") == "主世界" and 中心y < 80:
            return int(中心x), max(0, min(20, int(中心y) - 11))
        # 当前 MuMu/测试服在镜头改变后会把回主世界飞艇放到右侧中部。
        # 这时模板中心落在帆上，旧的 (-25,+26) 会把点击送到飞艇左侧
        # 的水面；点击帆下方的船体是当前画布的稳定热区。点击后仍必须
        # 通过目标世界多帧确认，不能把低分候选变成盲点。
        if getattr(self, "状态文本", "") == "主世界":
            return (
                max(0, min(799, int(中心x) + 8)),
                max(0, min(599, int(中心y) + 20)),
            )
        return int(中心x) - 25, int(中心y) + 26

    铸币坊排除模板 = "铸币坊_入口排除.bmp"
    铸币坊排除最低分数 = 0.80
    铸币坊排除比例 = (0.70, 0.80, 0.90, 1.00, 1.15, 1.30)
    铸币坊排除外扩 = 22

    def _铸币坊排除框(self, 屏幕图像) -> list:
        """返回画面中铸币坊（橙色屋顶+锤子）的外扩框；只读，用于排除误判入口。"""
        try:
            import cv2

            加载模板 = getattr(self.模板识别, "_安全加载模板", None)
            模板 = 加载模板(self.铸币坊排除模板) if callable(加载模板) else None
            if 模板 is None or 模板.size == 0:
                return []
            框列表 = []
            外扩 = int(self.铸币坊排除外扩)
            for 比例 in self.铸币坊排除比例:
                缩放 = cv2.resize(
                    模板, None, fx=比例, fy=比例,
                    interpolation=cv2.INTER_AREA if 比例 < 1 else cv2.INTER_CUBIC,
                )
                高, 宽 = 缩放.shape[:2]
                if 宽 >= 屏幕图像.shape[1] or 高 >= 屏幕图像.shape[0]:
                    continue
                匹配图 = cv2.matchTemplate(屏幕图像, 缩放, cv2.TM_CCOEFF_NORMED)
                _, 分数, _, 位置 = cv2.minMaxLoc(匹配图)
                if float(分数) >= self.铸币坊排除最低分数:
                    x, y = int(位置[0]), int(位置[1])
                    框列表.append((x - 外扩, y - 外扩, x + 宽 + 外扩, y + 高 + 外扩))
            return 框列表
        except Exception:
            记录当前异常()
            return []

    def _多尺度入口匹配(self, 屏幕图像):
        """在受限海岸带寻找缩放后的夜世界飞艇。

        旧模板是从不同客户端尺寸截取的小块船帆。当前国际服在自动
        拉远后，船帆通常只有旧素材的约 0.6 倍；固定尺寸匹配会稳定地
        得到 0.55~0.65 的地图纹理分数。这里对少量固定比例做只读匹配，
        并要求同时满足船体颜色、海岸位置和左侧水域条件。
        """
        目标夜世界 = getattr(self, "状态文本", "") == "夜世界"
        目标主世界 = getattr(self, "状态文本", "") == "主世界"
        if not (目标夜世界 or 目标主世界):
            return False, (0, 0), 0.0
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2:
            return False, (0, 0), 0.0
        try:
            import cv2

            if 屏幕图像.shape[1] != 800 or 屏幕图像.shape[0] != 600:
                屏幕图像 = cv2.resize(
                    屏幕图像, (800, 600), interpolation=cv2.INTER_AREA
                )
            左, 上, 右, 下 = [int(v) for v in self.世界入口多尺度安全区域]
            区域 = 屏幕图像[上:下, 左:右]
            if 区域.size == 0:
                return False, (0, 0), 0.0
            加载模板 = getattr(self.模板识别, "_安全加载模板", None)
            if not callable(加载模板):
                return False, (0, 0), 0.0
            路径列表 = (
                self.船模板路径.split("|")
                if isinstance(self.船模板路径, str)
                else list(self.船模板路径)
            )
            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
            铸币坊框 = self._铸币坊排除框(屏幕图像) if 目标夜世界 else []
            最佳候选 = None
            最高分数 = 0.0
            for 路径 in 路径列表:
                模板 = 加载模板(路径.strip())
                if 模板 is None or 模板.size == 0:
                    continue
                模板高, 模板宽 = 模板.shape[:2]
                for 比例 in self.世界入口多尺度比例:
                    模板宽度 = max(5, int(round(模板宽 * 比例)))
                    模板高度 = max(5, int(round(模板高 * 比例)))
                    if 模板宽度 >= 区域.shape[1] or 模板高度 >= 区域.shape[0]:
                        continue
                    插值 = cv2.INTER_AREA if 比例 < 1.0 else cv2.INTER_CUBIC
                    缩放模板 = cv2.resize(
                        模板, (模板宽度, 模板高度), interpolation=插值
                    )
                    匹配图 = cv2.matchTemplate(
                        区域, 缩放模板, cv2.TM_CCOEFF_NORMED
                    )
                    _, 分数, _, 位置 = cv2.minMaxLoc(匹配图)
                    分数 = float(分数)
                    if 分数 < self.世界入口多尺度最低分数:
                        continue
                    中心x = 左 + int(位置[0]) + 模板宽度 // 2
                    中心y = 上 + int(位置[1]) + 模板高度 // 2
                    命中框 = (
                        左 + int(位置[0]), 上 + int(位置[1]),
                        左 + int(位置[0]) + 模板宽度, 上 + int(位置[1]) + 模板高度,
                    )
                    # 命中框与任一 HUD 排除区重叠即拒绝，不只看点击点。
                    if self._命中框压HUD(命中框):
                        continue
                    if 目标夜世界:
                        # 左下任务/活动按钮在同一海岸带会产生相近的红色
                        # 模板分数，但它的匹配中心更靠下；实机复现为
                        # (210,506) 被误换算成点击 (185,532)。真实小飞艇
                        # 的模板中心通常位于海岸上缘，限制到 420..500，
                        # 再交给颜色和水面证据复核，禁止点击底部功能按钮。
                        if not 420 <= 中心y <= 500:
                            continue
                        if not self._飞艇候选颜色可信(hsv, 中心x, 中心y):
                            continue
                        if any(
                            框左 <= 中心x <= 框右 and 框上 <= 中心y <= 框下
                            for 框左, 框上, 框右, 框下 in 铸币坊框
                        ):
                            # rc170 实机：铸币坊橙色屋顶 + 左侧水面通过了船体颜色
                            # 复核，点击打开了铸币坊面板（含宝石相关按钮）。
                            self._记录入口拒绝(
                                f"多尺度入口候选{中心x},{中心y}位于铸币坊上，拒绝点击"
                            )
                            continue
                    else:
                        # 回主世界飞艇会随夜世界镜头出现在右侧中部、顶部
                        # 或横向岸边。只使用地图区、多尺度模板和红白船体
                        # 证据；右上资源栏不在安全区域内，输入仍由页面级
                        # 目标世界确认护栏兜底。
                        if not 55 <= 中心y <= 560:
                            continue
                        if not self._主世界飞艇候选颜色可信(hsv, 中心x, 中心y):
                            continue
                    候选 = (分数, 中心x, 中心y)
                    if 最佳候选 is None or 候选[0] > 最佳候选[0]:
                        最佳候选 = 候选
                        最高分数 = 分数

            if 最佳候选 is None:
                return False, (0, 0), 最高分数
            分数, 中心x, 中心y = 最佳候选
            # 多尺度模板命中的是当前国际服缩小后的完整飞艇。旧版固定
            # 夜世界入口继续使用其船体右下热区；回主世界入口按目标
            # 专用坐标转换，不再套用会落到水面的旧负偏移。
            if 目标主世界:
                if 中心y < 80:
                    点击坐标 = (int(中心x), max(0, int(中心y) - 11))
                else:
                    点击坐标 = (
                        max(0, min(799, int(中心x) + 8)),
                        max(0, min(599, int(中心y) + 20)),
                    )
            else:
                点击坐标 = (int(中心x) - 8, int(中心y) + 16)
            if not self._入口点击点不在HUD(*点击坐标):
                self._记录入口拒绝(
                    f"多尺度入口点击点{点击坐标[0]},{点击坐标[1]}落在固定 HUD 区域，拒绝点击"
                )
                return False, (0, 0), float(分数)
            return True, 点击坐标, float(分数)
        except (AttributeError, TypeError, ValueError, cv2.error):
            return False, (0, 0), 0.0

    @staticmethod
    def _主世界飞艇候选颜色可信(hsv, 中心x: int, 中心y: int) -> bool:
        """验证回主世界的完整红白飞艇，区别于夜世界小帆船。"""
        try:
            高, 宽 = hsv.shape[:2]
            x1, x2 = max(0, 中心x - 34), min(宽, 中心x + 34)
            y1, y2 = max(0, 中心y - 34), min(高, 中心y + 34)
            局部 = hsv[y1:y2, x1:x2]
            if 局部.size == 0:
                return False
            红色 = (
                ((局部[:, :, 0] <= 15) | (局部[:, :, 0] >= 165))
                & (局部[:, :, 1] >= 70)
                & (局部[:, :, 2] >= 60)
            )
            白色 = (局部[:, :, 1] < 125) & (局部[:, :, 2] > 140)
            红覆盖率 = float(红色.mean())
            白覆盖率 = float(白色.mean())
            if not (0.08 <= 红覆盖率 <= 0.70 and 白覆盖率 >= 0.035):
                return False
            # 船体周围应有水面；排除左侧/顶部按钮等红白 UI。
            左侧 = hsv[
                max(0, 中心y - 28):min(高, 中心y + 28),
                max(0, 中心x - 54):max(0, 中心x - 12),
            ]
            if 左侧.size == 0:
                return False
            蓝色 = (
                (左侧[:, :, 0] >= 85)
                & (左侧[:, :, 0] <= 135)
                & (左侧[:, :, 1] >= 45)
                & (左侧[:, :, 2] >= 35)
            )
            return float(蓝色.mean()) >= 0.20
        except (AttributeError, TypeError, ValueError):
            return False

    @staticmethod
    def _飞艇候选颜色可信(hsv, 中心x: int, 中心y: int) -> bool:
        """验证候选附近的红白船体和左侧水域，拒绝 UI 红点。"""
        try:
            高, 宽 = hsv.shape[:2]
            x1, x2 = max(0, 中心x - 30), min(宽, 中心x + 30)
            y1, y2 = max(0, 中心y - 30), min(高, 中心y + 30)
            局部 = hsv[y1:y2, x1:x2]
            if 局部.size == 0:
                return False
            红色 = (
                ((局部[:, :, 0] <= 15) | (局部[:, :, 0] >= 165))
                & (局部[:, :, 1] >= 90)
                & (局部[:, :, 2] >= 70)
            )
            白色 = (局部[:, :, 1] < 100) & (局部[:, :, 2] > 145)
            红覆盖率 = float(红色.mean())
            白覆盖率 = float(白色.mean())
            # 拉远后的实机飞艇帆很小，红色像素可能只有约 4%；旧的
            # 5% 下限会漏掉真实入口，而底部活动按钮已由中心 y 安全带
            # 拦截，不能再用过高红色占比替代位置判断。
            if not (0.03 <= 红覆盖率 <= 0.22 and 白覆盖率 >= 0.015):
                return False
            左侧 = hsv[max(0, 中心y - 25):min(高, 中心y + 25),
                      max(0, 中心x - 50):max(0, 中心x - 10)]
            if 左侧.size == 0:
                return False
            蓝色 = (
                (左侧[:, :, 0] >= 85)
                & (左侧[:, :, 0] <= 125)
                & (左侧[:, :, 1] >= 60)
                & (左侧[:, :, 2] >= 50)
            )
            return float(蓝色.mean()) >= 0.30
        except (AttributeError, TypeError, ValueError):
            return False

    def 识别当前世界(self):
        """返回当前截图的完整世界识别结果，供任务和日志复用。"""
        屏幕图像 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        识别结果 = self.世界识别.识别(屏幕图像)
        self._最近世界识别结果 = 识别结果
        self._记录世界识别结果(识别结果)
        return 识别结果

    def _记录世界识别结果(self, 识别结果):
        """节流记录识别依据，便于从运行日志定位误判。"""
        摘要 = 识别结果.摘要()
        现在 = time.monotonic()
        日志键 = (识别结果.当前世界, 摘要)
        if (
            日志键 != self._上次世界识别日志
            or 现在 - self._上次世界识别日志时间 >= 3.0
        ):
            self.上下文.置脚本状态(f"世界识别：{摘要}")
            self._上次世界识别日志 = 日志键
            self._上次世界识别日志时间 = 现在

    def 滑动屏幕(self, 上下文, 起点坐标, 终点坐标):
        """使用贝塞尔曲线模拟人类滑动操作"""
        起点x, 起点y = 起点坐标
        终点x, 终点y = 终点坐标

        # 随机偏移增强人类行为模拟
        起点x += random.randint(-5, 5)
        起点y += random.randint(-5, 5)
        终点x += random.randint(-5, 5)
        终点y += random.randint(-5, 5)

        # 控制点随机生成在起点和终点附近
        控制点1 = (
            起点x + (终点x - 起点x) * 0.3 + random.randint(-30, 30),
            起点y + (终点y - 起点y) * 0.3 + random.randint(-30, 30),
        )
        控制点2 = (
            起点x + (终点x - 起点x) * 0.6 + random.randint(-30, 30),
            起点y + (终点y - 起点y) * 0.6 + random.randint(-30, 30),
        )

        路径点 = 生成贝塞尔轨迹((起点x, 起点y), 控制点1, 控制点2, (终点x, 终点y), 步数=random.randint(25, 40))

        上下文.鼠标.移动到(路径点[0][0], 路径点[0][1])
        上下文.鼠标.左键按下()

        for 当前点 in 路径点[1:]:
            上下文.鼠标.移动到(当前点[0], 当前点[1])
            # MuMu 的 display 输入层对过短的连续 move 事件偶尔只收到
            # 按下/抬起，地图实际上没有移动；实机复现为飞艇仍在屏幕
            # 外、任务误以为“入口暂时漏检”。提高单点间隔后，ADB 层
            # 会生成约 0.5~0.9 秒的完整滑动，保持原轨迹和安全区域。
            上下文.脚本延时(random.randint(12, 24))

        上下文.鼠标.左键抬起()
        上下文.脚本延时(random.randint(500, 1000))


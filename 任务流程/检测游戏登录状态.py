from 工具包.异常记录 import 记录当前异常
import re
import time

import cv2
import numpy as np

from 任务流程.基础任务框架 import 基础任务, 任务上下文
from 任务流程.日常 import 面板工具
from 核心.异常 import ADB异常
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

class 检测游戏登录状态任务(基础任务):

    # 脚本延时的单位是毫秒；顶号弹窗需要给另一端留出明确的 200 秒
    # 释放连接时间，不能把 200*60 误写成只有 12 秒。
    顶号等待毫秒 = 200 * 1000
    战后轻量复核最低可信度 = 0.70
    夜世界回营最多等秒 = 5.0
    活动弹窗未复现观察上限 = 5

    def __init__(self, 上下文: '任务上下文'):
        super().__init__(上下文)
        self.第一次检测游戏登录=True
        self._断线弹窗恢复次数 = 0
        self._前台状态已记录 = False
        self._活动弹窗未复现次数 = 0

    def _识别启动时战斗阶段(self, 屏幕图像: np.ndarray) -> bool | None:
        """识别启动时战斗顶部是“开始”倒计时还是“结束”倒计时。

        CoC 在战斗预备阶段和已开始战斗阶段都会同时显示红色放弃按钮、
        兵栏和顶部倒计时。页面识别器只能安全地判定“这是战斗页”，无法
        仅靠几何特征区分两个阶段。这里只在启动接管这一帧使用顶部小区域
        OCR：明确读到“开始/開始”返回 False，明确读到“结束/結束”返回
        True；OCR 失败返回 None，由调用方保守地只等待回营。
        """
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.size == 0:
            return None
        try:
            高度, 宽度 = 屏幕图像.shape[:2]
            顶部 = 屏幕图像[:max(100, int(高度 * 0.30)), :]
            if 宽度 != 800 or 高度 != 600:
                顶部 = cv2.resize(顶部, (800, 180), interpolation=cv2.INTER_AREA)
            结果, _ = self.ocr引擎(顶部, use_cls=False)
            文本 = "".join(
                str(项[1]) for 项 in (结果 or [])
                if isinstance(项, (list, tuple)) and len(项) > 1
            )
            if "開始" in 文本 or "开始" in 文本:
                return False
            if "結束" in 文本 or "结束" in 文本:
                return True
        except Exception:
            记录当前异常()
            return None
        return None

    def _执行断线恢复点击(
        self,
        x: int,
        y: int,
        *,
        来源: str = "断线弹窗",
        等待毫秒: int = 5000,
    ) -> bool:
        """统一限制所有“重新载入游戏”入口，避免备用模板无限点击。"""
        上下文 = self.上下文
        self._断线弹窗恢复次数 += 1
        from 模块 import 多账号隔离

        多账号隔离.记断线()          # 连着断两次，多半是这个号正在别的设备上玩
        if self._断线弹窗恢复次数 > 3:
            上下文.置脚本状态(
                "断线弹窗连续恢复3次仍未消失，停止继续点击；保留CoC前台，"
                "请确认测试服/网络后手动继续",
                30,
            )
            上下文.页面恢复失败 = True
            停止事件 = getattr(上下文, "停止事件", None)
            if 停止事件 is not None:
                停止事件.set()
            return False

        上下文.置脚本状态(
            "已确认 CoC 仍在前台，但当前账号连接中断；"
            "只尝试游戏内重新登入，不重启或关闭游戏",
            30,
        )
        上下文.置脚本状态(
            f"检测到游戏断线弹窗（{来源}），第{self._断线弹窗恢复次数}次尝试重新载入游戏"
        )
        if not 上下文.点击已确认安全按钮(x, y, 延时=180):
            上下文.置脚本状态(
                "断线弹窗恢复按钮未能安全点击，停止任务并保留CoC前台",
                30,
            )
            上下文.页面恢复失败 = True
            停止事件 = getattr(上下文, "停止事件", None)
            if 停止事件 is not None:
                停止事件.set()
            return False
        上下文._重连复核截止 = time.monotonic() + 210
        上下文.脚本延时(等待毫秒)
        return True

    结算页回营无效重置阈值 = 3

    def _定位防守结算回营(self, 图像):
        """换号或重连进去时，这个号正好在挨打：打完会停在「防守」结算页，回营是左下角的米色卡片，
        平时认绿色按钮的办法认不到（2026-12-22 换回副号时停了两分多钟）。上面要同时写着防守和进攻。"""
        获取OCR = getattr(self.上下文, "获取OCR引擎", None)
        if not callable(获取OCR) or not isinstance(图像, np.ndarray) or 图像.shape[:2] != (600, 800):
            return None

        def 读(x1, y1, x2, y2):
            回 = 获取OCR()(cv2.resize(图像[y1:y2, x1:x2], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
            return [(str(项[1]), x1 + float(np.mean([点[0] for 点 in 项[0]])) / 2, y1 + float(np.mean([点[1] for 点 in 项[0]])) / 2)
                    for 项 in ((回[0] if isinstance(回, tuple) else 回) or [])]

        try:
            钮 = next(((x, y) for 文, x, y in 读(0, 470, 120, 600) if "回营" in 文 or "回營" in 文), None)
            if 钮 is None:
                return None
            标题 = "".join(文 for 文, _, _ in 读(220, 40, 620, 100))
        except Exception:
            记录当前异常()
            return None
        if "防守" not in 标题 or not re.search("进攻|進攻", 标题):
            return None
        return int(钮[0]), int(钮[1]) - 22      # 字在卡片下半截，往上一点点到卡片中间

    def _结算页回营点击无效时重置触控(self) -> bool:
        """rc183 实机 N183D：夜世界结算页回营按钮双帧定位正确，但连续 16 分钟点击无效
        （游戏内部残留未抬起触点，点击被吞）。同一次登录检测里已点击回营达阈值次数
        仍停在结算页时，走上下文统一受控入口切后台再拉回（不结束进程，有会话上限与
        冷却）。返回 True 表示已执行重置，本轮不再点击。"""
        次数 = int(getattr(self, "_结算页回营点击次数", 0) or 0)
        if 次数 < self.结算页回营无效重置阈值:
            return False
        上下文 = self.上下文
        受控重置 = getattr(上下文, "受控重置游戏触控状态", None)
        if not callable(受控重置):
            return False
        self._结算页回营点击次数 = 0
        try:
            成功, 原因 = 受控重置("结算页回营点击无效")
        except Exception as 异常:
            记录当前异常()
            成功, 原因 = False, f"异常：{异常}"
        上下文.置脚本状态(
            f"结算页回营按钮已点击{次数}次仍停留在结算页，疑似游戏触控卡住："
            f"切后台再拉回前台（不结束进程）：{原因}"
        )
        if 成功:
            上下文.脚本延时(3000)
        return bool(成功)

    def _启动阶段处理结算页(
        self,
        屏幕图像: np.ndarray,
        识图引擎: 模板匹配引擎,
        页面识别: 页面识别器,
    ) -> bool:
        """启动/重连时先处理已知结算页，避免误判成主页。"""
        上下文 = self.上下文
        当前页面 = 页面识别.识别(屏幕图像, 战斗中=False)
        if 当前页面.页面 == "战斗结算":
            是否匹配, (x, y), _ = 识图引擎.执行匹配(
                屏幕图像,
                "回营.bmp|回营1.bmp|回营2.bmp|回营3.bmp|领取奖励.bmp|回营_领取奖励.bmp",
                相似度阈值=0.80,
            )
            if 是否匹配:
                if self._结算页回营点击无效时重置触控():
                    return True
                上下文.置脚本状态(
                    "启动时检测到战斗结算页，先点击回营再继续检测主页"
                )
                self._结算页回营点击次数 = int(getattr(self, "_结算页回营点击次数", 0) or 0) + 1
                if not 上下文.点击已确认安全按钮(x, y, 延时=180):
                    上下文.置脚本状态(
                        "启动时回营按钮未能安全点击，保留结算页并停止任务",
                        30,
                    )
                    上下文.页面恢复失败 = True
                    上下文.停止事件.set()
                    return True
                上下文.脚本延时(1200)
                return True

            # 夜世界/测试服可能更换回营按钮文字或按钮皮肤，旧模板会
            # 失配，但页面识别器已经确认是结算页。只接受同一识别器
            # 通过“中央结果结构 + 底部绿色大按钮”定位出的坐标。
            定位回营按钮 = getattr(页面识别, "定位结算回营按钮", None)
            视觉坐标 = 定位回营按钮(屏幕图像) if callable(定位回营按钮) else None
            稳定按钮点 = None
            前一按钮点 = 视觉坐标
            前一图像 = 屏幕图像
            # 新版国际服的左下竖向回营卡片会随结算动画短暂改变亮度，
            # 单帧连通区域可能漏检。立即取最多三张强制新帧；每张必须仍
            # 独立识别为结算页，且回营坐标连续两帧稳定，才允许安全点击。
            for _ in range(3):
                if 前一按钮点 is not None:
                    上下文.脚本延时(220)
                try:
                    try:
                        新帧 = 上下文.op.获取屏幕图像cv(
                            0, 0, 800, 600, 强制刷新=True
                        )
                    except TypeError:
                        新帧 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                except Exception as 异常:
                    上下文.置脚本状态(
                        f"启动时结算页新帧获取失败，保留当前画面：{异常}"
                    )
                    break

                try:
                    新页 = 页面识别.识别(新帧, 战斗中=False)
                except Exception as 异常:
                    上下文.置脚本状态(
                        f"启动时结算页新帧页面复核失败，保留当前画面：{异常}"
                    )
                    break
                if getattr(新页, "页面", "") != "战斗结算":
                    上下文.置脚本状态(
                        "启动时结算页复核遇到转场/其他页面，取消回营输入并继续观察"
                    )
                    前一按钮点 = None
                    break

                新按钮点 = (
                    定位回营按钮(新帧)
                    if callable(定位回营按钮)
                    else None
                )
                if 新按钮点 is None:
                    前一按钮点 = None
                    前一图像 = 新帧
                    continue
                if 前一按钮点 is not None:
                    try:
                        前高, 前宽 = 前一图像.shape[:2]
                        新高, 新宽 = 新帧.shape[:2]
                    except (AttributeError, TypeError, ValueError):
                        前一按钮点 = None
                        前一图像 = 新帧
                        continue
                    最大偏差 = max(18, round(max(新宽, 新高) * 0.025))
                    if (
                        (前宽, 前高) == (新宽, 新高)
                        and abs(int(新按钮点[0]) - int(前一按钮点[0])) <= 最大偏差
                        and abs(int(新按钮点[1]) - int(前一按钮点[1])) <= 最大偏差
                    ):
                        稳定按钮点 = (int(新按钮点[0]), int(新按钮点[1]))
                        break
                前一按钮点 = 新按钮点
                前一图像 = 新帧

            if 稳定按钮点 is not None:
                if self._结算页回营点击无效时重置触控():
                    return True
                x, y = 稳定按钮点
                上下文.置脚本状态(
                    f"启动时双帧确认结算页回营按钮位置稳定：{x},{y}；安全回营"
                )
                self._结算页回营点击次数 = int(getattr(self, "_结算页回营点击次数", 0) or 0) + 1
                if not 上下文.点击已确认安全按钮(
                    x, y, 延时=180
                ):
                    上下文.置脚本状态(
                        "启动时视觉回营按钮点击失败，保留结算页并停止任务",
                        30,
                    )
                    上下文.页面恢复失败 = True
                    上下文.停止事件.set()
                    return True
                上下文.脚本延时(1200)
                return True
            防守点 = self._定位防守结算回营(前一图像)
            if 防守点 is not None:
                上下文.置脚本状态("刚进来就碰上别人打完这个号，关掉这张防守结算，回主页")
                上下文.点击已确认安全按钮(*防守点, 延时=300)
                上下文.脚本延时(1500)
                return True
            if not getattr(上下文, "页面恢复失败", False):
                上下文.置脚本状态(
                    "已识别战斗结算页；新帧未连续确认稳定回营按钮，不发送输入并立即复查",
                    15,
                )
            return True
        if 当前页面.页面 == "战斗星级奖励":
            # 回营后星级奖励弹窗会保留底层主页资源栏，不能让下面的
            # “家乡进攻图标/宝石图标”把遮罩误判成已登录主页。只点击
            # 页面识别器确认的中央确定按钮，不发送ESC、不打开商店。
            视觉坐标 = 页面识别.定位战斗星级奖励确定按钮(屏幕图像)
            if 视觉坐标 is not None:
                上下文.置脚本状态(
                    "启动时视觉确认夜世界星级奖励弹窗，安全点击确定"
                )
                if 上下文.点击已确认安全按钮(*视觉坐标, 延时=300):
                    上下文.置脚本状态(
                        f"已确认夜世界星级奖励弹窗：{视觉坐标[0]},{视觉坐标[1]}"
                    )
                    上下文.脚本延时(500)
                    return True
            上下文.置脚本状态(
                "已识别夜世界星级奖励弹窗但未能安全确认，保留当前画面并停止任务",
                30,
            )
            上下文.页面恢复失败 = True
            上下文.停止事件.set()
            return True
        if 当前页面.页面 == "战斗奖励选择":
            选择 = getattr(上下文, "尝试选择战斗奖励", None)
            if callable(选择) and 选择():
                上下文.置脚本状态("启动时在战斗奖励页，已自动选择奖励，等待战斗继续")
                return True
            # 尝试选择战斗奖励内部 OCR 耗时期间，奖励页可能已消失或原本只是
            # 战斗中的短暂误报；强制取新帧复核，已非奖励页则解除锁定继续等待。
            复核新帧 = None
            try:
                取图 = getattr(getattr(上下文, "op", None), "获取屏幕图像cv", None)
                if callable(取图):
                    try:
                        复核新帧 = 取图(0, 0, 800, 600, 强制刷新=True)
                    except TypeError:
                        复核新帧 = 取图(0, 0, 800, 600)
            except Exception:
                记录当前异常()
                复核新帧 = None
            if 复核新帧 is not None:
                try:
                    复核页面结果 = 页面识别.识别(复核新帧, 战斗中=False)
                except Exception:
                    记录当前异常()
                    复核页面结果 = None
                复核页面 = str(getattr(复核页面结果, "页面", "") or "")
                if 复核页面 and 复核页面 not in {"战斗奖励选择", "战斗奖励候选"}:
                    上下文._最近点击页面结果 = 复核页面结果
                    上下文._结算输入已锁定日志 = False
                    上下文.置脚本状态(
                        f"启动时复核新帧已非战斗奖励选择页（当前={复核页面}），"
                        "解除结算锁定并继续等待画面恢复"
                    )
                    return True
            上下文.置脚本状态(
                "启动时检测到战斗奖励选择页，禁止误点奖励；保留当前画面并停止任务",
                30,
            )
            上下文.页面恢复失败 = True
            上下文.停止事件.set()
            return True
        return False

    @staticmethod
    def _检测启动时军队配置页(屏幕图像) -> bool:
        """确认启动时是否已经停在军队配置页。

        用户可能在机器人启动前手动打开了军队配置页。该页面没有主页
        的“家乡进攻”图标，旧逻辑会把它当成未登录并等待 200 秒。这里
        复用进攻入口使用的绿色攻击按钮 + 中央配置面板联合检测；只返回
        识别结果，不发送输入。
        """
        try:
            from 模块.检测.页面识别器 import 页面识别器 as 原页面识别器

            return 原页面识别器.定位军队配置页攻击按钮(屏幕图像) is not None
        except (AttributeError, TypeError, ValueError, ImportError, cv2.error):
            return False

    def _启动阶段处理军队配置页(self, 屏幕图像) -> bool:
        """启动时安全接管已打开的军队配置页。

        军队页右上角关闭按钮由上下文现有的红色 X 检测器确认后点击，
        不发送 ESC/BACK，也不点击底部攻击按钮、宝石或商店。关闭后回到
        登录循环，让主页图标再次确认 CoC 已加载。
        """
        上下文 = self.上下文
        if 面板工具.关掉选援军面板(上下文, 屏幕图像):
            return True                       # 回到军队页，下一帧照平常关掉
        if not self._检测启动时军队配置页(屏幕图像):
            return False
        # 实体平板重新载入后的过渡帧曾单帧命中配置页，随后点到主页右上
        # 资源栏并安全停机。必须用一张强制新帧再次确认才点击关闭。
        try:
            上下文.脚本延时(600)
            try:
                复核画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                复核画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            复核画面 = None
        if 复核画面 is None or not self._检测启动时军队配置页(复核画面):
            上下文.置脚本状态("启动时军队配置页单帧命中，新帧复核未通过；不点击，继续确认主页")
            return False
        屏幕图像 = 复核画面

        上下文._启动时已有游戏页面 = True
        上下文._启动时游戏页面 = "军队配置"
        上下文.置脚本状态(
            "启动时检测到军队配置页，确认 CoC 已加载；安全关闭配置页后重新确认主页"
        )
        清理面板 = getattr(上下文, "关闭军队配置页", None)
        if not callable(清理面板):
            # 保留旧上下文/测试替身兼容；正式任务上下文使用上面的专用
            # 军队页关闭器，避免主世界页级门槛把已确认配置页拒绝掉。
            清理面板 = getattr(上下文, "清理主世界活动弹窗", None)
        if not callable(清理面板):
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                "军队配置页缺少安全关闭器，禁止发送ESC/返回键并停止任务"
            )
            停止事件 = getattr(上下文, "停止事件", None)
            if 停止事件 is not None:
                停止事件.set()
            return True
        try:
            已关闭 = bool(清理面板(屏幕图像))
        except Exception as 异常:
            已关闭 = False
            上下文.置脚本状态(f"军队配置页安全关闭失败：{异常}")
        if not 已关闭:
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                "军队配置页未能确认关闭，禁止继续任务和任何其它点击"
            )
            停止事件 = getattr(上下文, "停止事件", None)
            if 停止事件 is not None:
                停止事件.set()
            return True
        上下文.置脚本状态(
            "已安全关闭启动时军队配置页，不使用ESC/返回键；继续确认CoC主页"
        )
        上下文.脚本延时(500)
        return True

    def _登录主页已确认(self, 屏幕图像, 页面识别: 页面识别器) -> bool:
        """主页图标命中后再用页级识别确认真正的游戏主页。

        断线恢复点击回营后，结算页/过渡帧可能暂时露出底层的“家乡
        进攻”或宝石图标。仅凭单个 HUD 模板会提前结束登录循环，随后
        拉远、世界切换或建筑任务就会把输入发到结算页。这里把主页
        图标只当作候选，必须同时确认主世界或夜世界主页；未知、结算、
        断线和过渡页一律继续等待，不发送额外输入。
        """
        try:
            结果 = 页面识别.识别(屏幕图像, 战斗中=False)
        except Exception as 异常:
            self.上下文.置脚本状态(
                f"登录主页图标命中后页级复核失败：{异常}；继续等待，不发送输入",
                30,
            )
            return False
        页面 = str(getattr(结果, "页面", "") or "")
        世界 = str(getattr(结果, "世界", "") or "")
        try:
            可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            可信度 = 0.0
        if (
            页面 in {"主世界主页", "夜世界主页"}
            and 世界 in {"主世界", "夜世界"}
            and 可信度 >= 0.50
        ) or (
            页面 == "主世界战斗模式选择"
            and 世界 == "主世界"
            and 可信度 >= 0.90
        ):
            return True
        self.上下文.置脚本状态(
            f"登录图标已命中但未确认游戏主页（页面={页面 or '未知'}，"
            f"世界={世界 or '未知'}，置信度={可信度:.2f}）；继续等待，不发送输入",
            30,
        )
        return False

    @staticmethod
    def _可信主世界页(页面结果) -> bool:
        """登录等待结束时只接受有足够证据的主世界可续跑页面。"""
        页面 = str(getattr(页面结果, "页面", "") or "")
        世界 = str(getattr(页面结果, "世界", "") or "")
        try:
            可信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            return False
        if 页面 == "主世界主页":
            return 世界 == "主世界" and 可信度 >= 0.70
        if 页面 == "主世界战斗模式选择":
            return 世界 == "主世界" and 可信度 >= 0.90
        return False

    def _超时前双帧复核主世界(self, 屏幕图像, 页面识别: 页面识别器) -> bool:
        """登录图标等待超时后，仅在连续新帧确认主页时解除安全停止。

        登录页模板/OCR可能漏掉已经加载完成的新版主世界。复用当前帧并
        强制取得一张新帧，要求两帧都高置信度识别为同一主世界页面；未知
        页面、战斗页、结算页、断线页或取帧失败仍走原安全停止分支。
        """
        try:
            第一帧页面 = 页面识别.识别(屏幕图像, 战斗中=False)
            if not self._可信主世界页(第一帧页面):
                return False

            self.上下文.脚本延时(350)
            try:
                新屏幕图像 = self.上下文.op.获取屏幕图像cv(
                    0, 0, 800, 600, 强制刷新=True
                )
            except TypeError:
                新屏幕图像 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            第二帧页面 = 页面识别.识别(新屏幕图像, 战斗中=False)
            return (
                self._可信主世界页(第二帧页面)
                and getattr(第一帧页面, "页面", "")
                == getattr(第二帧页面, "页面", "")
                and getattr(第一帧页面, "世界", "")
                == getattr(第二帧页面, "世界", "")
            )
        except Exception as 异常:
            self.上下文.置脚本状态(
                f"登录超时后的主世界双帧复核失败：{异常}；保持安全停止"
            )
            return False

    def _启动阶段处理主世界活动弹窗(self, 屏幕图像) -> bool:
        """登录确认主页前先处理覆盖在主世界上的活动/奖励面板。

        这类面板会保留底层资源栏和“家乡进攻”图标，不能等到主页匹配
        成功后才处理，否则首次稳定检查和拉远视距会在遮罩上执行。这里只
        用右上角红色 X + 中央面板几何证据触发已有安全关闭器；没有候选时
        不做 OCR、不发送输入。
        """
        try:
            from 任务流程.基础任务框架 import 任务上下文
            关闭点 = 任务上下文._检测主世界活动弹窗关闭点(屏幕图像)
        except Exception:
            记录当前异常()
            关闭点 = None
        if 关闭点 is None:
            self._活动弹窗未复现次数 = 0
            return False

        上下文 = self.上下文
        # 7 天「每日奖励」面板领完后会被当成活动面板，活动面板的关闭器认不准它的红叉，
        # 200 秒后登录超时停机（2026-12-17 17:29 实机）。先交给每日奖励专用处理。
        if self._处理每日登录奖励弹窗(上下文, 屏幕图像) == "已处理":
            self._活动弹窗未复现次数 = 0
            上下文.脚本延时(500)
            return True
        清理面板 = getattr(上下文, "清理主世界活动弹窗", None)
        if not callable(清理面板):
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                "启动时识别到主世界活动/奖励面板，但缺少安全关闭器；禁止继续输入"
            )
            停止事件 = getattr(上下文, "停止事件", None)
            if 停止事件 is not None:
                停止事件.set()
            return True
        try:
            已关闭 = bool(清理面板(屏幕图像))
        except Exception as 异常:
            已关闭 = False
            上下文.置脚本状态(f"启动时活动/奖励面板安全关闭失败：{异常}")
        if not 已关闭 and getattr(上下文, "_活动关闭点未复现", False) is True:
            # rc183：X 只在旧帧/过渡帧出现，新帧未复现 → 未发送输入，有限次继续观察；
            # 超过上限后不再返回 True 重置登录计时，回落原有超时/安全停机路径。
            未复现次数 = int(getattr(self, "_活动弹窗未复现次数", 0) or 0) + 1
            self._活动弹窗未复现次数 = 未复现次数
            观察上限 = max(1, int(getattr(self, "活动弹窗未复现观察上限", 5) or 5))
            if 未复现次数 >= 2 and self._启动阶段关红叉窗():
                self._活动弹窗未复现次数 = 0
                return True
            if 未复现次数 <= 观察上限:
                上下文.置脚本状态(
                    f"启动时活动面板X未在新帧复现（第{未复现次数}/{观察上限}次），未发送输入；稍后重新识别"
                )
                上下文.脚本延时(800)
                return True
            上下文.置脚本状态(
                f"启动时活动面板X连续{未复现次数}次未在新帧复现（已达上限{观察上限}次），"
                "不再重置登录计时；按原登录检测与超时路径处理"
            )
            return False
        if not 已关闭:
            self._活动弹窗未复现次数 = 0
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                "启动时活动/奖励面板未能确认关闭；禁止主页稳定检查和后续点击"
            )
            停止事件 = getattr(上下文, "停止事件", None)
            if 停止事件 is not None:
                停止事件.set()
            return True
        self._活动弹窗未复现次数 = 0
        上下文.置脚本状态(
            f"启动时识别到主世界活动/奖励面板，已安全关闭右上角X{关闭点[0]},{关闭点[1]}；重新确认主页"
        )
        上下文.脚本延时(500)
        return True

    def _启动阶段关红叉窗(self, 屏幕图像=None) -> bool:
        """别的处理都不认得、右上角却一直有红叉的窗口，点红叉关掉；一次登录最多关 3 个。

        12/22 18:48 停在「我的军队」页开始：活动关闭器说「不是主世界主页」一直不点，等到登录超时停机。
        """
        from 模块 import 找关窗钮

        上下文, 次数 = self.上下文, int(getattr(self, "_启动关窗次数", 0) or 0)
        if 次数 >= 3 or getattr(上下文, "_战斗中", False) or getattr(上下文, "op", None) is None:
            return False
        try:
            if 屏幕图像 is not None and 找关窗钮.找红叉(屏幕图像) is None:
                return False
            点 = 找关窗钮.两帧都有红叉(上下文)
        except Exception:
            记录当前异常()
            return False
        if 点 is None:
            return False
        self._启动关窗次数 = 次数 + 1
        上下文.置脚本状态(f"启动时挡着一个窗口，点红叉({点[0]},{点[1]})关掉")
        return bool(上下文.点击已确认安全按钮(*点, 延时=900))

    def _没有响应的窗(self, 图像) -> tuple[int, int] | None:
        """安卓弹的「部落冲突没有响应：关闭应用｜等待」，返回「等待」在哪。"""
        from 模块 import 找关窗钮

        返回 = self.上下文.获取OCR引擎()(图像)
        return 找关窗钮.找等待([
            (str(项[1] or ""), (sum(float(点[0]) for 点 in 项[0]) / len(项[0]), sum(float(点[1]) for 点 in 项[0]) / len(项[0])))
            for 项 in (返回[0] if isinstance(返回, tuple) else 返回) or []
        ])

    def _游戏没有响应(self, 屏幕图像) -> str:
        """返回「不是」「等着」「重开了」「救不回来」。

        rc401：12/26 17:47 换号时整个模拟器停了二十几秒，安卓弹了这个窗。登录流程不认得就停机，
        自动重开后又停在同一个窗，空转了 77 分钟。实机点「等待」几秒后又弹，关掉游戏再开也是全黑，
        坏的是模拟器，所以第二次弹就把模拟器关掉重开；不能重开的（Windows、手机、刚重开过）再多点几次「等待」。
        """
        上下文 = self.上下文
        try:
            if self._没有响应的窗(屏幕图像) is None:
                return "不是"
            上下文.脚本延时(400)
            点 = self._没有响应的窗(上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True))
        except Exception:
            记录当前异常()
            return "不是"
        if 点 is None:
            return "等着"      # 自己走掉了，下一轮重新看
        次 = self._没有响应次数 = int(getattr(self, "_没有响应次数", 0) or 0) + 1
        if 次 > 1 and self._卡死重开("点了「等待」还是没有响应"):
            return "重开了"
        if 次 >= 5:
            return "救不回来"
        上下文.置脚本状态(f"安卓说「部落冲突没有响应」，第 {次} 次点「等待」({点[0]},{点[1]})", 60)
        try:
            上下文.点击已确认安全按钮(*点, 延时=5000)
        except ADB异常:
            记录当前异常()
            return "救不回来"      # 前台不是游戏（像谷歌付款页没有响应）：不点，停下来等
        return "等着"

    def _卡死重开(self, 怎么了: str, 图像=None) -> bool:
        重开 = getattr(self.上下文, "卡死重开", None)
        try:
            好 = callable(重开) and bool(重开(怎么了, 图像))
        except Exception:
            记录当前异常()
            return False
        if 好:
            self._没有响应次数 = 0
        return 好

    def _画面停了多久(self, 图像, 页面: str, 现在: float) -> float:
        """登录时画面一点没变过几秒。断线、维护、登录页本来就不动，不算；隔一分钟没看（暂停过）也重新数。"""
        不算 = not isinstance(图像, np.ndarray) or 页面 in ("断线弹窗", "系统维护", "登录页", "游戏不在前台")
        指纹 = None if 不算 else hash(图像.tobytes())
        上次 = getattr(self, "_登录画面", None)
        if 指纹 is None or 上次 is None or 上次[0] != 指纹 or 现在 - 上次[2] > 60.0:
            self._登录画面 = (指纹, 现在, 现在)
            return 0.0
        self._登录画面 = (指纹, 上次[1], 现在)
        return 现在 - 上次[1]

    def _关升本面板(self, 屏幕图像) -> bool:
        """「大本营已升级！」面板：交给剧情引导那边两帧确认后点右上角红叉。

        rc401：12/26 15:35 换到刚升好 4 本的号，登录流程不认得这个面板，等了 13 分钟直到断线重连才走掉。
        """
        from 任务流程.剧情引导识别 import 识别大本营升级完成面板

        推进 = getattr(self.上下文, "推进剧情引导", None)
        return callable(推进) and 识别大本营升级完成面板(屏幕图像) is not None and bool(推进(屏幕图像))

    def _启动阶段处理部落竞赛面板(self, 屏幕图像, 当前页面=None) -> bool:
        """启动时游戏停在部落竞赛面板/任务详情：安全关闭后再确认主页。

        返回 True 表示本轮已处理（调用方据 ``停止事件``/``页面恢复失败``
        决定继续还是退出）；返回 False 表示不是竞赛面板，调用方照常往下走。
        关闭本身交给 ``任务上下文.清理部落竞赛面板``：两帧复核、宝石/购买/
        跳过/重置/加速护栏、停止事件置位时不点。关闭失败才安全停止。
        """
        页面名 = str(getattr(当前页面, "页面", "") or "")
        if 页面名 not in {"部落竞赛面板", "部落竞赛任务详情"}:
            return False
        上下文 = self.上下文
        if getattr(上下文, "_部落竞赛面板已确认", False):
            return False
        停止事件 = getattr(上下文, "停止事件", None)
        if 停止事件 is not None and 停止事件.is_set():
            return True

        清理面板 = getattr(上下文, "清理部落竞赛面板", None)
        已关闭 = False
        if callable(清理面板):
            try:
                已关闭 = bool(清理面板(屏幕图像))
            except Exception as 异常:
                上下文.置脚本状态(f"启动时{页面名}安全关闭失败：{异常}")
        if 停止事件 is not None and 停止事件.is_set():
            return True
        if not 已关闭:
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                f"启动时识别到{页面名}但未能确认安全关闭；禁止主页稳定检查和后续点击"
            )
            if 停止事件 is not None:
                停止事件.set()
            return True
        上下文.置脚本状态(
            f"启动时识别到{页面名}，已安全关闭右上角X；重新确认主页"
        )
        上下文.脚本延时(500)
        return True

    def _启动阶段处理英雄升级详情(self, 屏幕图像) -> bool:
        """安全关闭启动时残留的英雄详情，不依赖是否启用英雄任务。"""
        识别英雄详情 = getattr(self.上下文, "_当前画面是英雄升级详情", None)
        if not callable(识别英雄详情):
            return False
        try:
            if not 识别英雄详情(屏幕图像):
                return False
        except Exception as 异常:
            self.上下文.置脚本状态(
                f"启动时英雄详情预检失败，继续等待但不发送输入：{异常}",
                30,
            )
            return False
        上下文 = self.上下文
        上下文.置脚本状态(
            "启动时识别到残留英雄升级详情；只关闭已确认的右上角X，"
            "不执行未选中的英雄升级任务"
        )
        安全关闭 = getattr(上下文, "关闭意外英雄升级详情弹窗", None)
        try:
            已回主页 = callable(安全关闭) and bool(安全关闭(屏幕图像))
        except Exception as 异常:
            已回主页 = False
            上下文.置脚本状态(f"启动时英雄详情安全关闭失败：{异常}")
        if not 已回主页:
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                "启动时英雄详情未确认关闭并返回主页；停止后续输入，保留当前画面"
            )
            停止事件 = getattr(上下文, "停止事件", None)
            if 停止事件 is not None:
                停止事件.set()
        return True

    @staticmethod
    def _定位战后奖励确认按钮(上下文, 页面识别, 屏幕图像) -> tuple[str, tuple[int, int]] | None:
        """只认胜利之星奖励的“领取”和“仍要跳过”确认（文字 + 按钮位置都要对上）。

        识别器在 ``奖励动画处理中=False`` 时只返回这两种由文字确认的操作，
        不会把普通多按钮弹窗或宝石购买框当成奖励页。
        """
        获取OCR = getattr(上下文, "获取OCR引擎", None)
        识别奖励 = getattr(页面识别, "识别战后奖励按钮", None)
        if not callable(获取OCR) or not callable(识别奖励) or not isinstance(屏幕图像, np.ndarray):
            return None
        try:
            OCR返回 = 获取OCR()(屏幕图像, use_cls=False)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            全部文字 = "".join(str(项[1]) for 项 in (OCR结果 or []) if isinstance(项, (list, tuple)) and len(项) >= 2)
            if any(字 in 全部文字 for 字 in ("寶石", "宝石", "購買", "购买")):
                return None
            候选 = 识别奖励(屏幕图像, OCR结果, 奖励动画处理中=False)
        except Exception:
            记录当前异常()
            return None
        if not 候选 or 候选[0] not in {"确认跳过", "领取"}:
            return None
        return 候选

    def _处理登录胜利之星奖励(self, 上下文, 页面识别, 屏幕图像) -> str | None:
        """断线重登后补弹的胜利之星奖励。返回 已处理/等待/失败/None(不是这个弹窗)。

        有两种：「跳过宝箱动画，仍要跳过？」的确认框（实机 11-23 20:18），和直接弹出的
        「已收到胜利之星奖励！」（实机 12-13 09:26，页面识别是“未知，主页被遮罩压暗”）。
        文字和按钮位置两帧都对上才点这一个按钮。
        """
        奖励操作 = self._定位战后奖励确认按钮(上下文, 页面识别, 屏幕图像)
        if 奖励操作 is None:
            return None
        上下文.脚本延时(400)
        try:
            新画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            新画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        新操作 = self._定位战后奖励确认按钮(上下文, 页面识别, 新画面)
        if (
            新操作 is None
            or 新操作[0] != 奖励操作[0]
            or max(abs(新操作[1][0] - 奖励操作[1][0]), abs(新操作[1][1] - 奖励操作[1][1])) > 20
        ):
            上下文.置脚本状态("战后奖励确认框仅单帧确认，等待新页面；不点击旧坐标")
            return "等待"
        上下文.置脚本状态(
            f"登录时两帧确认胜利之星奖励弹窗（{新操作[0]}），安全点击后继续登录"
        )
        if not 上下文.点击已确认安全按钮(*新操作[1], 延时=300):
            上下文.页面恢复失败 = True
            上下文.置脚本状态("战后奖励确认按钮输入失败，保留页面")
            return "失败"
        if 新操作[0] == "领取":
            # 领取后敲开宝箱；失败时下一轮会看到“跳过动画/仍要跳过”并照旧处理。
            from 任务流程.主世界打鱼.奖励宝箱 import 开启奖励宝箱
            上下文.脚本延时(1500)
            try:
                开启奖励宝箱(上下文)
            except Exception as 异常:
                上下文.置脚本状态(f"奖励宝箱处理异常，改走跳过动画：{异常}")
        return "已处理"

    def _处理欢迎回来战报(self, 上下文, 屏幕图像) -> str | None:
        """两帧确认欢迎回来战报后点确定。返回 已关闭/等待/失败/None(不是战报)。"""
        欢迎确定点 = self._定位欢迎回来确定按钮(屏幕图像)
        if 欢迎确定点 is None:
            return None
        上下文.脚本延时(400)
        try:
            新画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            新画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        新确定点 = self._定位欢迎回来确定按钮(新画面)
        if 新确定点 is None or max(
            abs(新确定点[0] - 欢迎确定点[0]),
            abs(新确定点[1] - 欢迎确定点[1]),
        ) > 20:
            上下文.置脚本状态("欢迎回来战报仅单帧确认，等待新页面；不点击旧坐标")
            return "等待"
        上下文.置脚本状态("两帧确认欢迎回来战报及绿色确定按钮，安全关闭后继续登录")
        if not 上下文.点击已确认安全按钮(*新确定点, 延时=180):
            上下文.页面恢复失败 = True
            上下文.置脚本状态("欢迎回来战报确定按钮输入失败，保留页面")
            return "失败"
        return "已关闭"

    def _定位欢迎回来确定按钮(self, 屏幕图像) -> tuple[int, int] | None:
        """只识别重连后的战报欢迎页，不处理其它多按钮弹窗。"""
        获取OCR = getattr(self.上下文, "获取OCR引擎", None)
        if not callable(获取OCR) or not isinstance(屏幕图像, np.ndarray):
            return None
        try:
            OCR返回 = 获取OCR()(屏幕图像)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            标题已确认 = False
            确定点 = None
            for 项 in OCR结果 or []:
                if not isinstance(项, (tuple, list)) or len(项) < 2:
                    continue
                文字 = str(项[1]).replace("歡", "欢").replace("來", "来")
                文字 = "".join(文字.split()).strip("，,！!。.")
                坐标 = np.asarray(项[0], dtype=float).reshape(-1, 2)
                if 坐标.size < 4:
                    continue
                x, y = np.mean(坐标, axis=0)
                if "欢迎回来" in 文字 and 260 <= x <= 540 and 45 <= y <= 150:
                    标题已确认 = True
                if 文字 in {"确定", "確定"} and 350 <= x <= 460 and 465 <= y <= 540:
                    确定点 = (int(x), int(y))
            if not 标题已确认 or 确定点 is None:
                return None
            x, y = 确定点
            绿色区域 = 屏幕图像[y-20:y+20, x-35:x+35]
            hsv = cv2.cvtColor(绿色区域, cv2.COLOR_BGR2HSV)
            绿色比例 = np.mean(
                (hsv[:, :, 0] >= 25) & (hsv[:, :, 0] <= 95)
                & (hsv[:, :, 1] >= 80) & (hsv[:, :, 2] >= 90)
            )
            return 确定点 if 绿色比例 >= 0.50 else None
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None

    def _启动阶段处理建造菜单(self, 屏幕图像, 当前页面=None) -> bool:
        """rc183 实机：上次刷墙中止后建造菜单抽屉（含选中墙）残留在屏幕上。

        旧流程不认识“建造菜单展开”，等满 200 秒后登录超时停机。这里只在页面
        识别器已两帧确认“建造菜单展开”、且新帧仍能定位右上角红色关闭 X 时，
        点击这一个 X（走带护栏的普通点击），每次登录检测最多 2 次；之后照常
        重新确认主页。不发送 ESC/返回键，不点抽屉里的任何条目。
        """
        if str(getattr(当前页面, "页面", "") or "") != "建造菜单展开":
            return False
        上下文 = self.上下文
        已关闭次数 = int(getattr(self, "_启动建造菜单关闭次数", 0) or 0)
        if 已关闭次数 >= 2:
            return False
        停止事件 = getattr(上下文, "停止事件", None)
        if 停止事件 is not None and 停止事件.is_set():
            return True
        关闭框 = 页面识别器.定位建造菜单关闭按钮(屏幕图像)
        if 关闭框 is None:
            return False
        x = (int(关闭框[0]) + int(关闭框[2])) // 2
        y = (int(关闭框[1]) + int(关闭框[3])) // 2
        self._启动建造菜单关闭次数 = 已关闭次数 + 1
        上下文.置脚本状态(
            f"启动时识别到残留的建造菜单（两帧确认），只点击右上角关闭X({x},{y})后重新确认主页"
        )
        上下文.点击(x, y, 延时=800, 是否精确点击=True)
        return True

    def _启动阶段处理研究目标页(self, 屏幕图像) -> bool:
        """启动时安全清理中断遗留的研究目标页。

        研究目标页保留主世界资源栏，但页面识别器会把中央左右卡片
        归类为“多按钮弹窗”。若登录流程先处理通用弹窗，就会在这里
        安全停住，研究任务永远没有机会清理自己的页面。这里复用研究
        任务已经验证过的 OCR 标题、红色 X 和地图空白点收尾器；只在
        明确读到研究目标页时输入，绝不发送 ESC/BACK 或点击商店/宝石。
        """
        try:
            from 任务流程.兵种或法术升级.打开研究面板 import 打开研究面板任务

            清理任务 = 打开研究面板任务.__new__(打开研究面板任务)
            清理任务.上下文 = self.上下文
            获取OCR = getattr(self.上下文, "获取OCR引擎", None)
            if not callable(获取OCR):
                return False
            清理任务.ocr引擎 = 获取OCR()
            if not 清理任务._研究面板已确认():
                return False
            self.上下文.置脚本状态(
                "启动时检测到残留研究目标页；安全关闭研究X并取消实验室选中，禁止商店/宝石输入"
            )
            if not 清理任务._清理残留研究面板():
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(
                    "启动时残留研究目标页未能确认回到主世界，禁止继续输入"
                )
                停止事件 = getattr(self.上下文, "停止事件", None)
                if 停止事件 is not None:
                    停止事件.set()
                return True
            return True
        except Exception as 异常:
            self.上下文.置脚本状态(
                f"启动时研究目标页预检失败，继续等待但不发送输入：{异常}",
                30,
            )
            return False

    """等待游戏进入时返回"""
    def 执行(self, 首次登录:bool=True, *, 仅恢复连接: bool = False) -> bool:
        """等待游戏进入时返回；登录/重连成功后清除“城墙选中未取消”标记。"""
        if getattr(self.上下文, "_单独识别", False):
            for _ in range(2):
                页 = self.上下文.识别点击画面(强制=True)
                if getattr(页, "页面", "") != "主世界主页" or not self._可信主世界页(页):
                    self.上下文.置脚本状态("仅识别玩家数据，请先回到主世界主页")
                    return False
            return True
        self._稳定检查重来次数 = 0
        结果 = self._执行登录检测(首次登录, 仅恢复连接=仅恢复连接)
        if 结果 is True:
            from 任务流程.建造菜单公共 import 清除城墙选中标记

            清除城墙选中标记(self.上下文, "登录/重连检测成功")
        return 结果

    @staticmethod
    def 识别每日登录奖励弹窗(OCR项们) -> tuple[bool, tuple[int, int] | None]:
        """识别新手/回归号 7 天「每日奖励！/ 每天登录收集奖励！」弹窗与安全「领取」按钮。"""
        from 工具包.商店安全词 import 匹配真钱价格

        if not OCR项们:
            return False, None
        安全项: list[tuple[str, tuple[int, int]]] = []
        for 项 in OCR项们:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            框, 文 = 项[0], str(项[1] or "").strip()
            if not 文:
                continue
            if isinstance(框, (list, tuple)) and len(框) >= 4 and isinstance(框[0], (list, tuple)):
                cx = int(sum(float(p[0]) for p in 框) / len(框))
                cy = int(sum(float(p[1]) for p in 框) / len(框))
            elif isinstance(框, (list, tuple)) and len(框) == 2:
                cx, cy = int(框[0]), int(框[1])
            else:
                continue
            # 排除背景右侧常驻“商店”按钮文字，只检查中央弹窗区
            # （底部「每天登录收集奖励！」实测在 y≈541，所以下边界放到 560）
            if 100 <= cx <= 700 and 50 <= cy <= 560:
                安全项.append((文, (cx, cy)))

        全文本 = " ".join(文 for 文, _ in 安全项)
        低文本 = 全文本.lower()
        if any(危 in 低文本 for 危 in ("购买", "購買", "充值", "特惠", "礼包", "黃金令牌", "黄金令牌", "宝石", "寶石", "buy", "gem")):
            return False, None
        if 匹配真钱价格(全文本):
            return False, None

        有标题 = any(词 in 低文本 for 词 in ("每日奖励", "每日獎勵", "daily reward"))
        有日历特征 = any(
            词 in 低文本 for 词 in ("每天登录收集奖励", "每天登入", "第2天", "第3天", "第4天", "第5天", "第6天", "第7天")
        ) or sum(文 in {"已领取", "已領取"} for 文, _ in 安全项) >= 3
        if not (有标题 and 有日历特征):
            return False, None

        领取点 = next(
            (
                点 for 文, 点 in 安全项
                if 文.strip().lower() in {"领取", "領取", "claim"}
                and 150 <= 点[0] <= 660 and 140 <= 点[1] <= 490
            ),
            None,
        )
        return True, 领取点

    def _处理每日登录奖励弹窗(self, 上下文, 屏幕图像) -> str:
        """安全领取或关闭 7 天每日登录奖励弹窗，防止回归/新手号在回营后被卡入待命。"""
        try:
            获取OCR = getattr(上下文, "获取OCR引擎", None)
            if not callable(获取OCR):
                return "未命中"
            返回 = 获取OCR()(屏幕图像)
            结果 = 返回[0] if isinstance(返回, tuple) else 返回
            命中, 领取点 = self.识别每日登录奖励弹窗(结果)
            if not 命中:
                return "未命中"
            if 领取点 is not None:
                上下文.置脚本状态(f"检测到 7 天每日登录奖励弹窗，安全点击领取：{领取点[0]},{领取点[1]}")
                上下文.点击已确认安全按钮(领取点[0], 领取点[1], 延时=900)
                return "已处理"
            from 任务流程.日常.面板工具 import 找红叉

            红叉 = 找红叉(屏幕图像)
            if 红叉 is not None:
                上下文.置脚本状态(f"检测到每日登录奖励弹窗（无待领项），安全关闭：{红叉[0]},{红叉[1]}")
                上下文.点击已确认安全按钮(红叉[0], 红叉[1], 延时=900)
                return "已处理"
            return "未命中"
        except Exception:
            记录当前异常()
            return "未命中"

    def _执行登录检测(self, 首次登录:bool=True, *, 仅恢复连接: bool = False) -> bool:
        """等待游戏进入时返回"""
        上下文 = self.上下文
        识图引擎 = 模板匹配引擎()
        页面识别 = 页面识别器(识图引擎)

        if 首次登录 == True:
            上下文.置脚本状态("检测登录情况，最长等待约200秒", 200)
        else:
            上下文.置脚本状态("检测登录情况")

        # 每次进入登录/重连流程都重新计算次数；如果本次成功回到主页，
        # 下一次运行不应继承上一次的断线记录。
        self._断线弹窗恢复次数 = 0
        self._启动建造菜单关闭次数 = 0
        self._结算页回营点击次数 = 0
        self._活动弹窗未复现次数 = 0
        # 前台状态同样只对当前一次执行有效。登录任务可能被资源任务、
        # 战后回营或断线恢复重复调用；如果沿用上一次的 True，CoC 在这
        # 期间被切到 MuMu 启动器/其它 display 后，流程会跳过前台确认，
        # 继续对旧截图或错误显示层做识别和输入。
        self._前台状态已记录 = False
        开始检测时间 = time.monotonic()
        检测轮次 = 0
        本次特殊页面 = ""
        主世界连续确认 = 0
        主世界战斗模式连续确认 = 断线没找到按钮 = 0
        启动战斗中连续确认 = 0
        敲宝箱尝试次数 = 0
        敲宝箱最多尝试次数 = 3
        敲宝箱已失败 = False
        上轮页面 = ""
        self._没有响应次数, self._登录画面 = 0, None
        while True:
            检测轮次 += 1
            保活 = getattr(上下文, "保活心跳", None)
            if callable(保活):
                try:
                    保活("等待游戏登录与主页识别", 超时秒=60.0)
                except TypeError:
                    保活("等待游戏登录与主页识别")
            上下文.脚本延时(500)
            屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)  # 每一个循环获取一次屏幕图像

            # 先确认“应用是否存在”，再判断“账号是否已登录”。两者不是
            # 同一个状态：测试服常会在 CoC 已经打开时显示连接中断弹窗。
            # 只记录一次，避免每轮额外调用 dumpsys 拖慢截图和 OCR。
            if not getattr(self, "_前台状态已记录", False):
                self._前台状态已记录 = True
                try:
                    设备 = getattr(getattr(上下文, "op", None), "设备", None)
                    获取前台包名 = getattr(设备, "获取当前前台包名", None)
                    目标包名 = str(getattr(getattr(上下文, "设置", None), "部落冲突包名", "") or "")
                    当前包名 = 获取前台包名() if callable(获取前台包名) else ""
                    if 目标包名 and 当前包名 == 目标包名:
                        上下文.置脚本状态(
                            "已确认 CoC 游戏已开启并在前台；现在检测登录/连接状态"
                        )
                    else:
                        上下文.置脚本状态(
                            f"未确认 CoC 前台（当前={当前包名 or '未知'}）；"
                            "保留现有页面，不发送返回键"
                        , 60)
                except Exception as 异常:
                    # 前台查询失败不能把已成功取得的游戏截图判定为“游戏未开”。
                    上下文.置脚本状态(
                        f"CoC 前台状态查询暂时失败：{异常}；继续使用截图识别"
                    , 60)

            # 登录页/加载页可能持续几十秒；周期性刷新日志超时，避免
            # 监控线程把正常等待误判成无心跳并重启机器人。
            if 检测轮次 % 20 == 0:
                已等待秒数 = int(time.monotonic() - 开始检测时间)
                上下文.置脚本状态(
                    f"仍在等待游戏主页识别，已等待约{已等待秒数}秒；不重启游戏"
                , 60)
            现在 = time.monotonic()
            画面停了 = self._画面停了多久(屏幕图像, 上轮页面, 现在)
            if 现在 - 开始检测时间 >= 200:
                # 等了这么久、画面又一直没变过：不是在载入，是卡死了（12/26 模拟器坏了以后，游戏打开就是全黑）
                if 画面停了 >= 120.0 and self._卡死重开(f"登录画面 {画面停了:.0f} 秒一动不动", 屏幕图像):
                    开始检测时间 = time.monotonic()
                    检测轮次 = 0
                    continue
                停止事件 = getattr(上下文, "停止事件", None)
                if not (
                    停止事件 is not None
                    and callable(getattr(停止事件, "is_set", None))
                    and 停止事件.is_set()
                ) and self._超时前双帧复核主世界(屏幕图像, 页面识别):
                    self.第一次检测游戏登录 = False
                    上下文.置脚本状态(
                        "登录识别等待超时，但连续两帧确认主世界主页；继续任务，不发送游戏输入"
                    )
                    return True
                # 超时画面可能已经退到 Android 启动器或其他应用。此时
                # 发送 Android BACK/ESC 会把游戏进一步退出前台，正是
                # “运行一半游戏自己关了”的根因；超时只能安全停机，
                # 交给用户确认页面后从界面手动继续。
                上下文.置脚本状态(
                    "登录识别超过200秒，禁止发送ESC/返回键，保留当前前台页面并安全停止"
                , 30)
                try:
                    设备 = getattr(getattr(上下文, "op", None), "设备", None)
                    获取前台包名 = getattr(设备, "获取当前前台包名", None)
                    当前包名 = 获取前台包名() if callable(获取前台包名) else "未知"
                except Exception as 异常:
                    记录当前异常()
                    当前包名 = f"读取失败：{异常}"
                上下文.置脚本状态(
                    f"登录超时现场前台包名：{当前包名}；不打开其他应用、不重试返回键"
                , 30)
                上下文.页面恢复失败 = True
                上下文.停止事件.set()
                return False

            # 服务器维护页顶部有稳定的黄黑警示带，但中间深色面板会被
            # 旧断线兜底误识别为“再试一次”。维护期间不应点击重试、返回
            # 或切换应用，直接安全停止并留下明确原因。
            当前页面 = 页面识别.识别(屏幕图像, 战斗中=False)
            上轮页面 = str(当前页面.页面 or "")
            if 上轮页面 == "多按钮弹窗":
                没响应 = self._游戏没有响应(屏幕图像)
                if 没响应 == "救不回来":
                    上下文.置脚本状态("游戏没有响应，模拟器也没能重开，先停下，过一会儿再试", 30)
                    上下文.页面恢复失败 = True
                    return False
                if 没响应 != "不是":
                    开始检测时间 = time.monotonic()
                    检测轮次 = 0
                    continue
            if 上轮页面 in ("多按钮弹窗", "未知") and self._关升本面板(屏幕图像):
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                continue
            if 当前页面.页面 == "系统维护":
                if getattr(上下文, "_维护重试一次", False) is True:
                    上下文._维护重试一次 = False
                    有按钮, 按钮 = self._检测断线弹窗(屏幕图像)
                    if 有按钮:
                        上下文.置脚本状态("停服维护已经等了一阵，点一次「再试一次」，看好了没有", 60)
                        上下文.点击已确认安全按钮(*按钮, 延时=180)
                        上下文.脚本延时(8000)
                        开始检测时间 = time.monotonic()
                        continue
                上下文.置脚本状态(
                    "检测到游戏官方系统维护页面，先停下不点；维护完会自己接着挂（每 2 分钟看一次，10 分钟试一次）",
                    30,
                )
                上下文.页面恢复失败 = True
                上下文.停止事件.set()
                return False

            if 当前页面.页面 not in ("主世界主页", "夜世界主页", "断线弹窗") and self._村庄正被进攻(屏幕图像):
                if self._等对方打完():
                    开始检测时间 = time.monotonic()
                    检测轮次 = 0
                    主世界连续确认 = 0
                    启动战斗中连续确认 = 0
                    continue

            # 断线层可能盖在英雄详情/结算页之上，底层标题与红 X 仍可见。
            # 先处理最上层阻断弹窗，避免把被遮挡的英雄页当成可操作页面。
            断线按钮, 断线坐标 = self._检测断线弹窗(屏幕图像)
            像断线 = 当前页面.页面 == "断线弹窗" and float(getattr(当前页面, "可信度", 0.0) or 0.0) >= 0.95
            断线没找到按钮 = 断线没找到按钮 + 1 if 像断线 and not 断线按钮 else 0
            if 断线没找到按钮 >= 3:
                # 页面一眼看出是断线窗、形状却对不上：照着字找按钮，别干等 200 秒
                断线按钮, 断线坐标 = self._照字找重新载入(屏幕图像)
                断线没找到按钮 = 0
            if 断线按钮:
                if not self._执行断线恢复点击(*断线坐标):
                    return False
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                continue

            # 英雄详情会保留主世界 HUD，必须在活动弹窗清理之前登记。
            if self._启动阶段处理英雄升级详情(屏幕图像):
                if getattr(上下文, "页面恢复失败", False) or 上下文.停止事件.is_set():
                    return False
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                continue
            # 研究目标页同样保留主世界 HUD，但中央目标卡会被页面识别器
            # 归类为多按钮弹窗；必须先让研究页自己的安全收尾器接管。
            # 研究目标页只在主世界出现；已确认夜世界时跳过这次约 1 秒的放大 OCR
            # （2026-12-11 实测夜世界每场回营后都白跑一次）。
            if str(getattr(当前页面, "世界", "") or "") != "夜世界" and self._启动阶段处理研究目标页(屏幕图像):
                if getattr(上下文, "停止事件", None) is not None and 上下文.停止事件.is_set():
                    return False
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                continue
            if self._启动阶段处理建造菜单(屏幕图像, 当前页面):
                if 上下文.停止事件.is_set():
                    return False
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                主世界连续确认 = 0
                continue
            # rc154：启动时游戏停在部落竞赛面板。活动弹窗关闭器只认“活动”
            # 文案会直接安全停止；面板已由页面识别器确认时交给竞赛专用
            # 关闭器（两帧复核 + 危险字样护栏），关闭后重新走主页稳定检查。
            if self._启动阶段处理部落竞赛面板(屏幕图像, 当前页面):
                if getattr(上下文, "页面恢复失败", False) or 上下文.停止事件.is_set():
                    return False
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                主世界连续确认 = 0
                continue
            if 当前页面.页面 == "选择卡片弹窗":
                清理卡片 = getattr(上下文, "清理选择卡片弹窗", None)
                if callable(清理卡片) and 清理卡片(屏幕图像):
                    开始检测时间 = time.monotonic()
                    检测轮次 = 0
                    continue
                上下文.置脚本状态(
                    "登录时选择卡片弹窗关闭失败，停止输入并保留画面"
                )
                上下文.页面恢复失败 = True
                return False
            # rc170：主页按钮被遮罩压暗时页面识别返回“未知”（弹窗覆盖），
            # 欢迎回来战报正是这种遮罩；同样允许两帧确认后点它的确定。
            遮罩覆盖主页 = 当前页面.页面 == "未知" and any(
                "被遮罩压暗" in str(项) for 项 in (getattr(当前页面, "依据", ()) or ())
            )
            if 当前页面.页面 == "多按钮弹窗" or 遮罩覆盖主页:
                欢迎结果 = self._处理欢迎回来战报(上下文, 屏幕图像)
                if 欢迎结果 == "失败":
                    return False
                if 欢迎结果 in {"已关闭", "等待"}:
                    if 欢迎结果 == "已关闭":
                        开始检测时间 = time.monotonic()
                        检测轮次 = 0
                    continue
            if 当前页面.页面 == "多按钮弹窗" or 遮罩覆盖主页:
                奖励结果 = self._处理登录胜利之星奖励(上下文, 页面识别, 屏幕图像)
                if 奖励结果 == "失败":
                    return False
                if 奖励结果 in {"已处理", "等待"}:
                    if 奖励结果 == "已处理":
                        开始检测时间 = time.monotonic()
                        检测轮次 = 0
                    continue
                日奖结果 = self._处理每日登录奖励弹窗(上下文, 屏幕图像)
                if 日奖结果 == "已处理":
                    开始检测时间 = time.monotonic()
                    检测轮次 = 0
                    continue
            if 当前页面.页面 == "多按钮弹窗":
                清理评分 = getattr(上下文, "清理官方评分弹窗", None)
                if callable(清理评分) and 清理评分(屏幕图像):
                    continue
                上下文.置脚本状态("登录时出现多按钮弹窗，文字未确认或关闭失败，停止输入并保留画面")
                上下文.页面恢复失败 = True
                return False
            if 当前页面.页面 == "宝箱领奖页":
                清理领奖 = getattr(上下文, "清理宝箱领奖页", None)
                if callable(清理领奖) and 清理领奖(屏幕图像):
                    上下文.置脚本状态("登录阶段已安全收起宝箱领奖页，继续确认主页")
                    开始检测时间 = time.monotonic()
                    检测轮次 = 0
                    主世界连续确认 = 0
                    continue
                上下文.置脚本状态("登录时出现宝箱领奖页但未能安全收起，停止输入并保留画面")
                上下文.页面恢复失败 = True
                return False
            if (
                not 敲宝箱已失败
                and 敲宝箱尝试次数 < 敲宝箱最多尝试次数
                and not getattr(上下文, "页面恢复失败", False)
                and not getattr(上下文, "_宝石保护已触发", False)
                and not getattr(上下文, "_正在开启奖励宝箱", False)
            ):
                停止事件 = getattr(上下文, "停止事件", None)
                if (
                    停止事件 is not None
                    and callable(getattr(停止事件, "is_set", None))
                    and 停止事件.is_set()
                ):
                    return False
                from 任务流程.主世界打鱼 import 奖励宝箱
                if 奖励宝箱.识别宝箱页(屏幕图像) is not None:
                    敲宝箱尝试次数 += 1
                    try:
                        已开箱 = bool(奖励宝箱.开启奖励宝箱(上下文))
                    except Exception as 异常:
                        已开箱 = False
                        上下文.置脚本状态(
                            f"登录阶段敲宝箱处理异常，继续安全等待并保留画面：{异常}"
                        )
                    if (
                        停止事件 is not None
                        and callable(getattr(停止事件, "is_set", None))
                        and 停止事件.is_set()
                    ):
                        return False
                    if 已开箱:
                        上下文.置脚本状态("登录阶段已安全开启奖励宝箱，继续确认主页")
                        开始检测时间 = time.monotonic()
                        检测轮次 = 0
                        主世界连续确认 = 0
                        continue
                    敲宝箱已失败 = True
                    主世界连续确认 = 0
                    上下文.置脚本状态(
                        "登录阶段遇到敲宝箱页但未能完成开箱，继续安全等待并保留画面"
                    )
                    continue
            if 当前页面.页面 == "未知":
                from 任务流程.夜世界.进攻面板恢复 import 关闭残留进攻面板

                if 关闭残留进攻面板(上下文, 屏幕图像):
                    主世界连续确认 = 0
                    continue
            # 活动面板会保留主世界 HUD，且标题栏/红色 X 可能先被轻量
            # 页面识别归为升级详情。必须在中央教程 OCR 之前交给活动
            # 专用关闭器，否则“首领，是时候参加部落竞赛”会被误当成
            # 教程继续按钮，重复点击无效位置并卡住登录阶段。
            清理活动弹窗 = getattr(上下文, "清理主世界活动弹窗", None)
            if callable(清理活动弹窗):
                try:
                    if 清理活动弹窗(屏幕图像):
                        self._活动弹窗未复现次数 = 0
                        上下文.置脚本状态(
                            "登录阶段已安全关闭主世界活动面板，继续确认主页"
                        )
                        开始检测时间 = time.monotonic()
                        检测轮次 = 0
                        continue
                except Exception as 异常:
                    上下文.置脚本状态(
                        f"登录阶段活动面板处理失败，保留当前画面：{异常}",
                        30,
                    )

            清理零食弹窗 = getattr(上下文, "清理零食提示弹窗", None)
            if callable(清理零食弹窗) and getattr(当前页面, "页面", "") != "战斗星级奖励":
                try:
                    if 清理零食弹窗(屏幕图像):
                        上下文.置脚本状态(
                            "登录阶段已安全关闭零食生效/提示弹窗，继续确认主页"
                        )
                        开始检测时间 = time.monotonic()
                        检测轮次 = 0
                        continue
                except Exception as 异常:
                    上下文.置脚本状态(
                        f"登录阶段零食提示弹窗处理失败，保留当前画面：{异常}",
                        30,
                    )

            # 能力/教程提示会保留主世界资源栏，页面识别器容易把底层
            # 主页当成已登录；但它可能被断线、维护或评分弹窗遮住。
            # 上面的阻断层必须先处理并确认不存在，才能点击 OCR 找到的
            # 中央“继续/确认”按钮，否则会把被遮挡的底层按钮当成可点击目标。
            # 战斗结算页含「奖励：」+绿色回营按钮，绝不能交给中央教程提示点击。
            清理中央提示 = getattr(上下文, "清理中央游戏提示", None)
            if callable(清理中央提示) and getattr(当前页面, "页面", "") != "战斗结算":
                try:
                    if 清理中央提示(屏幕图像):
                        上下文.置脚本状态("登录阶段已处理中央能力/教程提示，继续确认主页")
                        continue
                except Exception as 异常:
                    上下文.置脚本状态(
                        f"登录阶段中央能力提示处理失败，保留当前画面：{异常}",
                        30,
                    )

            # 机器人可能是在战斗进行中被关闭后重新启动。战斗页左下的
            # “放弃”按钮和顶部倒计时是独立强证据，不能继续拿“家乡
            # 进攻图标”相似命中把战斗当成主页，也不能在战斗上执行
            # 首次拉远视距或世界入口点击。交给任务计划里的主世界战斗
            # 流程接管，先完成本场回营再继续其它任务。
            if (
                getattr(当前页面, "页面", "") == "主世界战斗模式选择"
                and getattr(当前页面, "世界", "") == "主世界"
                and float(getattr(当前页面, "可信度", 0.0) or 0.0) >= 0.90
            ):
                主世界战斗模式连续确认 += 1
                if 主世界战斗模式连续确认 >= 2:
                    本次特殊页面 = "主世界战斗模式选择"
                    上下文._主世界战斗模式选择页 = True
                    上下文.置脚本状态(
                        "两帧确认已登录主世界战斗模式选择页；跳过主页缩放，交给资源任务安全继续"
                    )
                    break
                上下文.置脚本状态(
                    "主世界战斗模式选择页单帧命中，等待第二帧复核；不发送输入"
                )
                上下文.脚本延时(250)
                continue
            主世界战斗模式连续确认 = 0
            if 当前页面.页面 != "战斗中":
                启动战斗中连续确认 = 0

            if 当前页面.页面 == "战斗中":
                # rc188 实机：离线被攻击后的“首领，欢迎回来”弹窗滑入时，
                # 单帧被识别成战斗中，随后在弹窗上空等结算 6 分钟以上。
                # 与战斗模式选择页一样，必须两张新帧连续确认才接管战斗。
                启动战斗中连续确认 += 1
                if 启动战斗中连续确认 < 2:
                    上下文.置脚本状态("启动时战斗页单帧命中，等待第二帧复核；不发送输入")
                    上下文.脚本延时(600)
                    continue
                战斗已开始 = self._识别启动时战斗阶段(屏幕图像)
                if 战斗已开始 is None and self._是载入画面(屏幕图像):
                    # rc281：12/18 15:07 断线重连后的载入画面（红色盾牌、火光）被认成战斗中，
                    # 随后认不出世界进了待命。看到「正在载入」就继续等。
                    启动战斗中连续确认 = 0
                    上下文.置脚本状态("游戏正在载入，等载入完再识别页面")
                    上下文.脚本延时(1500)
                    continue
                本次特殊页面 = "战斗中"
                上下文._启动时已有战斗 = True
                上下文._启动时战斗页面 = "战斗中"
                上下文._启动时战斗需要部署 = 战斗已开始 is False
                if 战斗已开始 is False:
                    上下文.置脚本状态(
                        "启动时识别到战斗开始倒计时；跳过首次拉远视距，接管本场下兵流程"
                    )
                elif 战斗已开始 is True:
                    上下文.置脚本状态(
                        "启动时识别到战斗已开始；跳过首次拉远视距，交给战斗回营流程"
                    )
                else:
                    上下文.置脚本状态(
                        "启动时战斗阶段文字未确认；跳过首次拉远视距，保守等待战斗回营"
                    )
                break

            # 检查是否需重新载入
            是否匹配, (x, y), _ = 识图引擎.执行匹配(屏幕图像[219:377, 196:607], "重新载入游戏.bmp|连接中断.bmp", 相似度阈值=0.9)
            if 是否匹配:
                if not self._执行断线恢复点击(
                    x + 196,
                    y + 219,
                    来源="旧版断线模板",
                    等待毫秒=6000,
                ):
                    return False
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                continue

            # 检查登录弹窗确定按钮
            是否匹配, (x, y), _ = 识图引擎.执行匹配(屏幕图像, "顶号_重新载入.bmp", 相似度阈值=0.9)
            if 是否匹配:
                上下文.置脚本状态("另一个设备在连接此村庄，等待操作账号,200秒后重连,继续检测登录情况")
                上下文.脚本延时(self.顶号等待毫秒)
                if not 上下文.点击已确认安全按钮(x, y):
                    上下文.置脚本状态(
                        "顶号弹窗恢复按钮未能安全点击，停止登录恢复并保留当前页面",
                        30,
                    )
                    上下文.页面恢复失败 = True
                    上下文.停止事件.set()
                    return False
                上下文.脚本延时(100)
                continue

            # 检查登录弹窗确定按钮
            是否匹配, (x, y), _ = 识图引擎.执行匹配(屏幕图像, "登录弹窗的确定.bmp|登录的确定按钮1.bmp|收集胜利之星的确定.bmp|收集胜利之星的确定[1].bmp|收集胜利之星的确定[2].bmp|收集胜利之星的确定[3].bmp", 相似度阈值=0.9)
            if 是否匹配:
                上下文.置脚本状态("点击确定，继续检测登录情况")
                if not 上下文.点击已确认安全按钮(x, y):
                    上下文.置脚本状态("登录确定按钮输入被拒绝，停止登录恢复并保留当前页面")
                    上下文.页面恢复失败 = True
                    return False
                上下文.脚本延时(100)
                continue

            # 检查登录弹窗确定按钮
            是否匹配, (x, y), _ = 识图引擎.执行匹配(屏幕图像, "开宝箱界面.bmp", 相似度阈值=0.9)
            if 是否匹配:
                上下文.置脚本状态("开宝箱咯")
                for _ in range(5):
                    if not 上下文.点击已确认安全按钮(x, y):
                        上下文.置脚本状态("开宝箱按钮输入被拒绝，停止登录恢复")
                        上下文.页面恢复失败 = True
                        return False
                    上下文.脚本延时(100)
                上下文.脚本延时(2000)
                continue

            # 开宝箱后的继续界面
            是否匹配, (x, y), _ = 识图引擎.执行匹配(屏幕图像, "开宝箱界面_继续.bmp|开宝箱界面_继续[1].bmp",相似度阈值=0.8)
            上下文.脚本延时(50)
            if 是否匹配:
                上下文.置脚本状态("出现开宝箱后的继续界面，点击,继续检测登录状态")
                if not 上下文.点击已确认安全按钮(x, y):
                    上下文.置脚本状态("开宝箱继续按钮输入被拒绝，停止登录恢复")
                    上下文.页面恢复失败 = True
                    return False
                上下文.脚本延时(100)
                continue

            # 检查登录弹窗确定按钮
            是否匹配, (x, y), _ = 识图引擎.执行匹配(屏幕图像, "卡包[1].bmp", 相似度阈值=0.9)
            if 是否匹配:
                上下文.置脚本状态("点击卡包咯")
                for _ in range(5):
                    if not 上下文.点击已确认安全按钮(x, y):
                        上下文.置脚本状态("卡包按钮输入被拒绝，停止登录恢复")
                        上下文.页面恢复失败 = True
                        return False
                    上下文.脚本延时(100)
                上下文.脚本延时(500)
                continue

            # 机器人可能在上一场战斗结算页时被关闭/重启。结算页中也
            # 可能残留“家乡进攻图标”的相似图案，必须先用页面识别器确认
            # 结算，再安全点击“回营”；否则会把结算页误判成主页，随后
            # 拉远视距和到主世界流程会在错误页面上超时。
            if self._启动阶段处理结算页(屏幕图像, 识图引擎, 页面识别):
                if getattr(上下文, "停止事件", None) is not None and 上下文.停止事件.is_set():
                    return False
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                continue

            # 机器人启动前若用户已经打开军队配置页，页面没有主页锚点。
            # 必须先安全关闭该已识别面板，再回到主页识别；不能把它当成
            # 未登录等待 200 秒，也不能用 ESC 误退到模拟器桌面。
            if self._启动阶段处理军队配置页(屏幕图像):
                if getattr(上下文, "停止事件", None) is not None and 上下文.停止事件.is_set():
                    return False
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                continue

            # 活动/奖励面板可能保留主页资源栏和家乡进攻图标，必须在
            # 主页图标匹配之前关闭；否则会在遮罩上执行首次稳定检查、
            # 拉远视距或任务入口点击。
            if self._启动阶段处理主世界活动弹窗(屏幕图像):
                if getattr(上下文, "停止事件", None) is not None and 上下文.停止事件.is_set():
                    return False
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                continue

            if (
                getattr(当前页面, "页面", "") == "未知"
                and time.monotonic() - 开始检测时间 > 12
                and self._启动阶段关红叉窗(屏幕图像)
            ):
                开始检测时间 = time.monotonic()
                检测轮次 = 0
                continue

            # 新版主页将左下旧剑盾小图标换成“战斗”入口卡片，旧模板
            # 不再能作为登录完成条件。页级识别器已用限定位置的新版入口
            # 与资源栏/等级徽章交叉验证；要求两帧连续主页后才结束登录，
            # 避免在遮挡/动画中过早启动后续任务。
            if (
                getattr(当前页面, "页面", "") == "主世界主页"
                and getattr(当前页面, "世界", "") == "主世界"
                and float(getattr(当前页面, "可信度", 0.0) or 0.0) >= 0.50
            ):
                主世界连续确认 += 1
                if 主世界连续确认 >= 2 and self._登录主页已确认(
                    屏幕图像, 页面识别
                ):
                    上下文.置脚本状态(
                        "新版主世界主页连续复核通过（战斗入口/主页特征），登录完成"
                    )
                    break
            else:
                主世界连续确认 = 0

            # 检查家乡进攻图标（旧版客户端兼容路径）
            # 模拟器窗口缩放、渲染锐化和不同版本 UI 会让主页按钮
            # 相似度稳定落在 0.75~0.89；0.90 会把已加载主页当成未登录。
            是否匹配, (x, y), _ = 识图引擎.执行匹配(屏幕图像, "家乡进攻图标.bmp|家乡进攻图标1.bmp|家乡进攻图标2.bmp|家乡进攻图标3.bmp", 相似度阈值=0.75)
            上下文.脚本延时(50)
            if 是否匹配:
                if not self._登录主页已确认(屏幕图像, 页面识别):
                    continue
                上下文.置脚本状态("出现家乡进攻图标，已经成功登录")
                break

            # 检查宝石图标
            是否匹配, (x, y), _ = 识图引擎.执行匹配(屏幕图像[4:227, 740:792], "宝石.bmp|宝石1.bmp|宝石2.bmp|宝石3.bmp", 相似度阈值=0.8)
            上下文.脚本延时(50)
            if 是否匹配:
                if not self._登录主页已确认(屏幕图像, 页面识别):
                    continue
                上下文.置脚本状态("出现宝石图标，已经成功登录")
                上下文.脚本延时(1000)
                break

        if getattr(上下文, "页面恢复失败", False) or 上下文.停止事件.is_set():
            return False

        # 战斗中途的断线恢复只负责重新载入并确认游戏页面。此时可能仍在
        # 战斗或结算，绝不能执行首次启动的拉远视距手势。
        if 仅恢复连接:
            上下文.置脚本状态("游戏连接已恢复，交回原战斗/回营流程复核页面")
            return True

        # 特殊页面本次已确认，但不是主页。无论检测器是首次调用还是
        # 战后再次调用，都不得对其执行缩放或主页手势。
        if 本次特殊页面:
            self.第一次检测游戏登录 = False
            上下文.置脚本状态(
                f"已确认{本次特殊页面}，跳过主页拉远视距并交给专用任务收尾"
            )
            return True

        if self.第一次检测游戏登录==True:
            self._稳定检查重来 = False
            if not self._确认首次启动稳定(页面识别):
                if self._稳定检查重来:
                    return self._执行登录检测(首次登录, 仅恢复连接=仅恢复连接)
                return False

            # 稳定检查结束后重新取一帧，避免拿加载阶段的旧截图判断视距。
            try:
                屏幕图像 = self._获取启动稳定截图()
            except Exception as 异常:
                记录当前异常()
                return self._启动稳定性失败(
                    f"稳定检查结束后无法刷新游戏画面：{异常}"
                )
            主页已确认, 页面详情 = self._启动稳定主页复核(屏幕图像, 页面识别)
            if not 主页已确认:
                if self._稳定检查要重来(页面详情):
                    return self._执行登录检测(首次登录, 仅恢复连接=仅恢复连接)
                return self._启动稳定性失败(
                    f"稳定检查结束后主页再次复核失败（{页面详情}）"
                )
            self.第一次检测游戏登录 = False
            上下文.置脚本状态(
                "首次启动稳定性检查通过；准备执行已确认的游戏内拉远视距"
            )
            self._刚进村 = True

        try:
            return self._执行主页视距步骤(屏幕图像, 识图引擎)
        finally:
            self._刚进村 = False

    等对方打完上限秒 = 300.0

    def _村庄正被进攻(self, 屏幕图像) -> bool:
        """离线时村庄被打，重连后进的是实时观战：右侧「正在进攻您的村庄！」。"""
        try:
            返回 = self.上下文.获取OCR引擎()(np.ascontiguousarray(屏幕图像[195:240, 660:800]))
            结果 = 返回[0] if isinstance(返回, tuple) else 返回
            文本 = "".join(str(项[1]) for 项 in (结果 or []))
        except Exception:
            记录当前异常()
            return False
        return "正在进攻" in 文本 or "正在進攻" in 文本 or "您的村庄" in 文本

    def _等对方打完(self) -> bool:
        """rc285：12/18 16:40 重连时正被进攻，观战、对方选奖励、结算画面都被当成自己的战斗，最后安全停止。

        只等、不点；画面里那行字消失后由原来的结算回营流程点「回营」。超过上限就不再等，走原流程。
        """
        现在 = time.monotonic()
        开始 = getattr(self, "_村庄被攻开始", None)
        if 开始 is None or 现在 - 开始 > self.等对方打完上限秒 + 120:
            开始 = self._村庄被攻开始 = 现在
            self.上下文.置脚本状态("村庄正在被别人进攻（实时观战），等对方打完再继续，不点任何按钮", 60)
        if 现在 - 开始 > self.等对方打完上限秒:
            return False
        保活 = getattr(self.上下文, "保活心跳", None)
        if callable(保活):
            保活("村庄正被进攻，等对方打完")
        self.上下文.脚本延时(3000)
        return True

    def _是载入画面(self, 屏幕图像) -> bool:
        """底部中央有「正在载入」字样。"""
        try:
            返回 = self.上下文.获取OCR引擎()(np.ascontiguousarray(屏幕图像[480:580, 220:580]))
            结果 = 返回[0] if isinstance(返回, tuple) else 返回
            文本 = "".join(str(项[1]) for 项 in (结果 or [])).lower()
        except Exception:
            记录当前异常()
            return False
        # 「载入」常被读成「载人」，认前半截就够
        return any(词 in 文本 for 词 in ("正在载", "正在載", "loading"))

    def _视距前画面断线(self, 屏幕图像=None) -> bool:
        """拉远前后看一眼：画面是断线弹窗就不该当成「捏合没生效」。只读，不点。"""
        图 = 屏幕图像
        if 图 is None:
            取图 = getattr(getattr(self.上下文, "op", None), "获取屏幕图像cv", None)
            if not callable(取图):
                return False
            try:
                try:
                    图 = 取图(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    图 = 取图(0, 0, 800, 600)
            except Exception:
                记录当前异常()
                return False
        if not isinstance(图, np.ndarray):
            return False
        try:
            return bool(self._检测断线弹窗(图)[0])
        except Exception:
            记录当前异常()
            return False

    def _视距遇断线重新登录(self) -> bool:
        """回到登录检测处理断线（重连后会再走一次视距步骤）；最多重来 2 次，防止反复断线死循环。"""
        次数 = int(getattr(self, "_视距断线重来次数", 0) or 0)
        if 次数 >= 2:
            self.上下文.置脚本状态("拉远视距前连续遇到断线弹窗，停止重试，交给后续页面恢复", 30)
            return False
        self._视距断线重来次数 = 次数 + 1
        self.上下文.置脚本状态("拉远视距时画面是断线弹窗：先重新连接，再拉远")
        try:
            return bool(self.执行(首次登录=False))
        finally:
            self._视距断线重来次数 = 次数

    def _执行主页视距步骤(self, 屏幕图像, 识图引擎) -> bool:
        """登录确认主页后的视距步骤：旧模板命中或两帧外围地形确认最远即跳过捏合。"""
        上下文 = self.上下文
        # 检查视距调整
        是否匹配, (x, y), _ = 识图引擎.执行匹配(屏幕图像, "不用拉远视距[7].bmp|不用拉远视距[6].bmp|不用拉远视距[5].bmp|不用拉远视距[4].bmp|不用拉远视距[3].bmp|不用拉远视距[2].bmp|不用拉远视距[1].bmp|夜世界_不用拉远视距[1].bmp", 相似度阈值=0.7)
        已在最远, 最远详情 = self._两帧确认已在最远视距()
        if 是否匹配 and not 已在最远 and 最远详情.startswith("外围地形占比"):
            # 2026-12-12 实机：用户放大村庄后，旧模板[6]在英雄殿堂旁误命中，程序
            # 一直停在近视距。地形判据在主世界给出明确否定时，以地形为准。
            上下文.置脚本状态(f"旧模板认为不用拉远，但画面没有外围地形，照常拉远（{最远详情}）")
            是否匹配 = False
        if (是否匹配 or 已在最远) and getattr(self, "_刚进村", False):
            # rc366：游戏每次载入（启动、换号）都停在离最远还差一成的地方，外围地形已经露出来，看着像最远。
            # 12/21～12/23 有 18 次说「无需拉远」，十几秒后又要拉。刚进村一律先拉一次；没拉动就是真的到头了。
            上下文.置脚本状态("刚进村，先拉一次视距")
            try:
                上下文.游戏内拉远视距(次数=5)
            except Exception as 异常:
                记录当前异常()
                上下文.置脚本状态(f"刚进村拉视距出错，画面看着已经够远，照常继续：{异常}")
        elif 是否匹配:
            上下文.置脚本状态("无需拉远视距")
        elif 已在最远:
            上下文.置脚本状态(f"无需拉远视距（两帧外围地形确认已在最远视距：{最远详情}）")
        else:
            if self._视距前画面断线(屏幕图像):
                return self._视距遇断线重新登录()
            上下文.置脚本状态("正在拉远视距")
            try:
                已执行 = 上下文.游戏内拉远视距(次数=5)
            except Exception as 异常:
                上下文.置脚本状态(
                    f"游戏内拉远视距失败：{异常}；禁止继续进入战斗"
                , 30)
                return False
            if not 已执行 and self._视距前画面断线():
                # rc276：12/18 11:33 稳定检查刚过断线窗就弹出来，在断线窗上捏 3 次当然没反应，
                # 又去「重置触控」切后台、最后「拉远未生效」整个流程结束。断线就先重连。
                return self._视距遇断线重新登录()
            if not 已执行:
                # rc184：开局（含夜世界开局）双指拉远未生效时，走统一受控入口尝试
                # 重置一次游戏触控并复核主页再拉远（带会话上限/冷却/停止与宝石保护）。
                触控重试 = getattr(上下文, "尝试触控重置后复核主页拉远", None)
                if callable(触控重试):
                    try:
                        已执行 = bool(触控重试("登录拉远视距", 拉远次数=5))
                    except Exception as 异常:
                        上下文.置脚本状态(f"登录拉远视距触控重置异常：{异常}")
                        已执行 = False
            if not 已执行:
                上下文.置脚本状态(
                    "游戏内拉远视距未生效；禁止继续进入战斗"
                , 30)
                return False
            上下文.置脚本状态(
                "游戏内真实双指拉远视距已确认生效，未切换到模拟器桌面"
            )

        return True

    def 战后轻量复核(self, 世界: str = "主世界") -> bool:
        """rc183：战后已连续两帧确认主世界主页时的轻量登录复核。

        完整登录检测每轮要跑约 20 个弹窗模板（实测约 6–7 秒）。战后回营已由
        ``_战后连续确认主世界主页`` 双帧确认，这里再取一张新帧做页级识别：
        仍是高置信度主世界主页才只走视距步骤；任何不确定（断线弹窗、活动面板、
        低置信度、截帧失败、首次登录未完成）都回退到完整登录检测，绝不少做保护。
        """
        期望世界 = 世界 if 世界 in ("主世界", "夜世界") else "主世界"
        上下文 = self.上下文
        if self.第一次检测游戏登录:
            return self.执行(首次登录=False)
        识图引擎 = 模板匹配引擎()
        页面识别 = 页面识别器(识图引擎)
        # rc336：夜世界点完「回营」立刻就到这里，转场还要两三秒。只看一眼的话 10 场有 7 场
        # 没等到主页，白走一遍约 10 秒的完整检测。主世界进来前已经双帧确认过，不用等。
        截止 = time.monotonic() + (self.夜世界回营最多等秒 if 期望世界 == "夜世界" else 0.0)
        while True:
            try:
                try:
                    屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                结果 = 页面识别.识别(屏幕图像, 战斗中=False)
            except Exception as 异常:
                上下文.置脚本状态(f"战后轻量复核截帧/识别失败：{异常}；回退完整登录检测")
                return self.执行(首次登录=False)
            页面 = str(getattr(结果, "页面", "") or "")
            世界 = str(getattr(结果, "世界", "") or "")
            try:
                可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
            except (TypeError, ValueError):
                可信度 = 0.0
            是主页 = 页面 == f"{期望世界}主页" and 世界 == 期望世界 and 可信度 >= self.战后轻量复核最低可信度
            在转场 = 页面 in ("", "未知", "战斗结算") and "弹窗" not in str(getattr(结果, "依据", "") or "")
            if 是主页 or not 在转场 or time.monotonic() >= 截止:
                break
            上下文.脚本延时(400)
        if not 是主页:
            上下文.置脚本状态(
                f"战后轻量复核未确认主页（页面={页面 or '未知'}，置信度={可信度:.2f}）；回退完整登录检测"
            )
            return self.执行(首次登录=False)
        上下文.置脚本状态(f"战后轻量复核：新帧仍为{期望世界}主页（置信度={可信度:.2f}），跳过完整弹窗扫描")
        if 期望世界 == "夜世界":
            # rc252：夜世界连打时下一步只是点「进攻」（按钮在固定位置），不用每场
            # 重新捏合拉远（每场约 16 秒）。要用地图坐标的圣水车/收集前另外拉远。
            if getattr(getattr(上下文, "设置", None), "快速衔接", False) is True:
                上下文._夜世界战后跳过拉远 = True
                return True
            return self._执行主页视距步骤(屏幕图像, 识图引擎)
        # 普通进攻入口在每日领取之后会再检查当前视距，选墙未取消时仍需先复位。
        if (getattr(getattr(上下文, "设置", None), "快速衔接", False) is True
                and callable(getattr(上下文, "确保主页最远视距", None))
                and not getattr(上下文, "_城墙选中未取消", False)):
            return True
        结果 = self._执行主页视距步骤(屏幕图像, 识图引擎)
        if 结果 is True:
            from 任务流程.建造菜单公共 import 清除城墙选中标记

            清除城墙选中标记(上下文, "战后轻量复核成功")
        return 结果

    def _两帧确认已在最远视距(self) -> tuple[bool, str]:
        """rc183：BlueStacks 上旧“不用拉远视距”模板从不命中，每场都捏合约 16s。

        拉远前取两张新帧，均满足外围地形（左/左下 + 右）才认为已在最远视距并跳过
        捏合。只认严格的外围地形判据（不认“镜头在左上角外围”的宽松分支），任一帧
        失败、截帧异常或接口缺失都照旧执行拉远，绝不因此少做保护。
        """
        上下文 = self.上下文
        评估 = getattr(上下文, "评估最远视距外围地形", None)
        获取截图 = getattr(getattr(上下文, "op", None), "获取屏幕图像cv", None)
        确认主页 = getattr(上下文, "_视距自检确认主世界主页", None)
        if not callable(评估) or not callable(获取截图) or not callable(确认主页):
            return False, "缺少视距判定接口"
        # 外围地形阈值只在主世界标定过；夜世界/其它页面一律照旧捏合。
        try:
            if not 确认主页():
                return False, "未确认主世界主页"
        except Exception as 异常:
            记录当前异常()
            return False, f"主页确认异常：{异常}"
        详情 = ""
        for 序号 in range(2):
            if 序号:
                上下文.脚本延时(400)
            try:
                try:
                    图像 = 获取截图(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    图像 = 获取截图(0, 0, 800, 600)
                命中, 详情 = 评估(图像)
            except Exception as 异常:
                记录当前异常()
                return False, f"视距预检异常：{异常}"
            过多 = getattr(上下文, "外围地形过多", None)
            if not 命中 or (callable(过多) and 过多(详情) is True):
                return False, 详情
        return True, 详情

    def _获取启动稳定截图(self) -> np.ndarray:
        """取得用于启动稳定性复核的当前帧，不复用登录循环中的旧截图。"""
        获取截图 = getattr(getattr(self.上下文, "op", None), "获取屏幕图像cv", None)
        if not callable(获取截图):
            raise RuntimeError("缺少游戏截图接口")
        try:
            return 获取截图(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            # 兼容不支持强制刷新参数的旧适配器；调用结果仍需页级复核。
            return 获取截图(0, 0, 800, 600)

    def _启动稳定主页复核(
        self,
        屏幕图像: np.ndarray,
        页面识别: 页面识别器 | None,
    ) -> tuple[bool, str]:
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.size == 0:
            return False, "当前游戏截图无效"
        if 页面识别 is None or not callable(getattr(页面识别, "识别", None)):
            return False, "缺少页级识别接口"
        try:
            结果 = 页面识别.识别(屏幕图像, 战斗中=False)
        except Exception as 异常:
            记录当前异常()
            return False, f"页级识别异常：{异常}"

        页面 = str(getattr(结果, "页面", "") or "")
        世界 = str(getattr(结果, "世界", "") or "")
        try:
            可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            可信度 = 0.0
        if (
            页面 == "主世界主页" and 世界 == "主世界" and 可信度 >= 0.50
        ) or (
            页面 == "夜世界主页" and 世界 == "夜世界" and 可信度 >= 0.50
        ):
            return True, 页面
        if any("被遮罩压暗" in str(项) for 项 in (getattr(结果, "依据", ()) or ())):
            return False, self.被弹窗遮住
        if 页面 == "断线弹窗" and 可信度 >= 0.80:
            # rc278：12/18 11:56 发布后游戏闲了几分钟，稳定复核第 3 秒弹出断线窗，直接判
            # 「启动失败」停机，靠自动重启才重连上（多花约 1 分钟）。回登录检测去重连。
            return False, self.被弹窗遮住
        return False, (
            f"页面={页面 or '未知'}，世界={世界 or '未知'}，置信度={可信度:.2f}"
        )

    被弹窗遮住 = "主页被弹窗遮住"
    稳定检查最多重来次数 = 3

    def _稳定检查要重来(self, 页面详情: str) -> bool:
        """主页还在、只是上面盖了窗口：回到登录检测按弹窗处理，不算启动失败。

        2026-12-13 09:26 重新登入 10 秒后才弹出「已收到胜利之星奖励」，原来直接停机，
        又空等 20 分钟。登录检测自己有 200 秒上限，处理不了仍会安全停下。
        """
        次数 = getattr(self, "_稳定检查重来次数", 0)
        if 页面详情 != self.被弹窗遮住 or 次数 >= self.稳定检查最多重来次数:
            return False
        self._稳定检查重来次数 = 次数 + 1
        self._稳定检查重来 = True
        self.上下文.置脚本状态("稳定检查时弹出窗口盖住主页，先回到登录检测处理窗口")
        return True

    def _启动稳定性失败(self, 原因: str) -> bool:
        上下文 = self.上下文
        上下文.置脚本状态(
            f"CoC启动稳定性检查失败：{原因}；安全停止后续游戏输入",
            30,
        )
        上下文.页面恢复失败 = True
        停止事件 = getattr(上下文, "停止事件", None)
        if callable(getattr(停止事件, "set", None)):
            停止事件.set()
        return False

    def _确认首次启动稳定(self, 页面识别: 页面识别器 | None = None) -> bool:
        """12秒内每秒复核前台和真实主页；任何不确定页面均停止输入。"""
        上下文 = self.上下文
        设备 = getattr(getattr(上下文, "op", None), "设备", None)
        获取前台包名 = getattr(设备, "获取当前前台包名", None)
        目标包名 = str(getattr(getattr(上下文, "设置", None), "部落冲突包名", "") or "")
        if not callable(获取前台包名) or not 目标包名:
            return self._启动稳定性失败(
                "缺少CoC前台查询接口或目标包名，无法证明输入目标安全"
            )

        if 页面识别 is None or not callable(getattr(页面识别, "识别", None)):
            return self._启动稳定性失败("缺少页级识别接口，无法确认稳定观察中的游戏页面")

        上下文.置脚本状态("主页已识别，开始12秒前台和主页稳定性复核")
        截止时间 = time.monotonic() + 12.0
        while True:
            停止事件 = getattr(上下文, "停止事件", None)
            if (
                停止事件 is not None
                and callable(getattr(停止事件, "is_set", None))
                and 停止事件.is_set()
            ):
                return False
            try:
                当前包名 = 获取前台包名()
            except Exception as 异常:
                记录当前异常()
                return self._启动稳定性失败(f"无法读取CoC前台：{异常}")
            if 当前包名 != 目标包名:
                return self._启动稳定性失败(
                    "CoC在稳定观察期间离开前台"
                    f"（当前={当前包名 or '未知'}）"
                )
            try:
                屏幕图像 = self._获取启动稳定截图()
            except Exception as 异常:
                记录当前异常()
                return self._启动稳定性失败(f"无法刷新游戏画面：{异常}")
            主页已确认, 页面详情 = self._启动稳定主页复核(屏幕图像, 页面识别)
            if not 主页已确认:
                if self._稳定检查要重来(页面详情):
                    return False
                return self._启动稳定性失败(
                    f"稳定观察期间主页复核失败（{页面详情}）"
                )
            if time.monotonic() >= 截止时间:
                break
            上下文.脚本延时(1000)

        上下文.置脚本状态(
            "CoC启动稳定性检查通过：12秒内前台与主/夜世界主页持续复核通过"
        )
        return True

    def _照字找重新载入(self, 屏幕图像) -> tuple[bool, tuple[int, int]]:
        """只在画面中间那块深色窗里找「重新载入游戏」「重试」，整行字对得上才算。"""
        左, 上, 右, 下 = 140, 150, 660, 470
        try:
            引擎 = self.上下文.获取OCR引擎()
            返回 = 引擎(屏幕图像[上:下, 左:右])
            for 项 in (返回[0] if isinstance(返回, tuple) else 返回) or []:
                文 = "".join(str(项[1]).split()).replace("載", "载").replace("戲", "戏").replace("遊", "游").replace("試", "试").replace("啟", "启")
                if re.fullmatch(r"重新(载入|登入|登录|加载|启动)(游戏)?|重试|再试一次", 文):
                    xs, ys = [float(点[0]) for 点 in 项[0]], [float(点[1]) for 点 in 项[0]]
                    return True, (左 + round((min(xs) + max(xs)) / 2), 上 + round((min(ys) + max(ys)) / 2))
        except Exception:
            记录当前异常()
        return False, (0, 0)

    @staticmethod
    def _检测断线弹窗(屏幕图像: np.ndarray) -> tuple[bool, tuple[int, int]]:
        from 模块.检测.公共图像判断 import 检测断线弹窗
        return 检测断线弹窗(屏幕图像, 登录=True)






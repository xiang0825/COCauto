"""进攻任务：战斗结束/仍在进行的判定。

第 15 项从 进攻.py 原样拆出，由 ``进攻任务`` 继承；调用方式不变。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
from 任务流程.基础任务框架 import 任务上下文
import time


class 战斗结束Mixin:
    def _结束画面有结果标记(self, 屏幕图像) -> bool:
        """确认回营模板确实位于结果页，过滤战场上的绿色误匹配。"""
        try:
            # 页面识别器已经把“回营模板”和结果页区域组合成一个轻量
            # 判断。实机按钮分数约 0.85，不能再用 0.90 的旧阈值拦截。
            上下文 = getattr(self, "上下文", None)
            获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
            if callable(获取识别器):
                识别器 = 获取识别器()
                if self._画面有强战斗证据(识别器, 屏幕图像):
                    return False
                页面结果 = 识别器.识别(屏幕图像, 战斗中=False)
                if (
                    getattr(页面结果, "页面", "") == "战斗结算"
                    and float(getattr(页面结果, "可信度", 0.0)) >= 0.80
                ):
                    return True
            强结束, _, _ = self.模板识别.执行匹配(
                屏幕图像,
                "领取奖励.bmp|回营_领取奖励.bmp",
                相似度阈值=0.90,
            )
            if 强结束:
                return True
            OCR结果, _ = self.ocr引擎(屏幕图像, use_cls=False)
            文本 = "".join(str(项[1]) for 项 in (OCR结果 or []) if len(项) > 1)
            # 战斗中实时进度也可能出现“摧毁率”，不能单独作为结束信号；
            # 必须看到结果页的胜负词。
            return any(
                关键词 in 文本
                for 关键词 in (
                    "胜利", "勝利", "获胜", "獲勝", "失败", "失敗",
                    "战败", "戰敗", "你得", "你获得", "你獲得", "回营", "回營",
                    "回誉", "接力赛", "接力賽",
                )
            )
        except Exception:
            记录当前异常()
            return False

    @staticmethod
    def _画面有强战斗证据(识别器, 屏幕图像) -> bool:
        """倒计时和红色结束按钮同时存在时，结算视觉误报不得抢占战斗。"""
        try:
            奖励分数 = getattr(识别器, "_奖励选择横幅分数", None)
            if callable(奖励分数) and 奖励分数(屏幕图像) >= 0.90:
                return False
            return (
                识别器._战斗倒计时分数(屏幕图像) >= 0.90
                and 识别器._红色放弃按钮分数(屏幕图像) >= 0.90
            )
        except (AttributeError, TypeError, ValueError):
            return False

    @staticmethod
    def _记录已确认战斗结束(上下文: 任务上下文, 文本: str) -> None:
        """未知页或奖励过渡不是已确认的战斗结束，不写误导日志。"""
        if getattr(上下文, "页面恢复失败", False) or getattr(
            上下文, "_战斗奖励弹窗已确认", False
        ):
            return
        停止事件 = getattr(上下文, "停止事件", None)
        if 停止事件 is not None and 停止事件.is_set():
            return
        上下文.置脚本状态(文本)

    @staticmethod
    def _尝试选择战斗奖励(上下文: 任务上下文) -> bool:
        选择 = getattr(上下文, "尝试选择战斗奖励", None)
        if not callable(选择):
            return False
        try:
            return bool(选择())
        except Exception as 异常:
            上下文.置脚本状态(f"战斗奖励自动选择异常，保持阻断：{异常}")
            return False

    @staticmethod
    def _清除奖励页误报标记(上下文: 任务上下文) -> None:
        """奖励页视觉误报后重新确认战斗时，允许继续部署剩余兵种。"""
        if getattr(上下文, "_战斗奖励弹窗已确认", False):
            上下文._战斗奖励弹窗已确认 = False
            上下文.置脚本状态("奖励页特征已复核为真实战斗，清除过渡标记并继续下兵")

    @staticmethod
    def _游戏不在前台(上下文) -> bool:
        """设备明确说前台是别的应用才算；查不出来照旧核对画面。"""
        设备 = getattr(getattr(上下文, "op", None), "设备", None)
        取前台 = getattr(设备, "获取当前前台包名", None)
        目标 = getattr(设备, "_目标包名", "")
        if not callable(取前台) or not isinstance(目标, str) or not 目标:
            return False
        try:
            前台 = 取前台(强制刷新=True)
        except Exception:
            记录当前异常()
            return False
        return isinstance(前台, str) and bool(前台.strip()) and 前台.strip() != 目标

    def 战斗是否仍在进行(self, 上下文: 任务上下文) -> bool:
        """战斗结束后禁止继续点击兵栏/法术栏。

        只把回营/领取奖励或已经确认回到主城作为结束信号。结束战斗
        按钮在下兵动画期间可能短暂变化，不能用它的消失来判定战斗结束。
        """
        if 上下文.停止事件.is_set():
            return False
        # ADB 截图本身有成本，不要每个兵都重新截两次全屏；缓存很短的
        # 时间窗口即可在战斗结束后快速停下，同时不拖慢连续下兵。
        当前时间 = time.monotonic()
        缓存时间 = float(getattr(上下文, "_战斗状态缓存时间", 0.0))
        if (
            当前时间 - 缓存时间 < 0.45
            and getattr(上下文, "_战斗状态缓存结果", None) is not None
            and not getattr(上下文, "_战斗奖励弹窗已确认", False)
        ):
            return bool(上下文._战斗状态缓存结果)
        结果 = True
        try:
            屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            # 真实战斗中绿色兵栏和建筑会拼出伪结算页。必须以倒计时+红色
            # 结束按钮优先，并用新的截图连续复核，不能凭一帧停下下兵。
            获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
            if callable(获取识别器):
                识别器 = 获取识别器()
                if self._画面有强战斗证据(识别器, 屏幕图像):
                    self._清除奖励页误报标记(上下文)
                    上下文._战斗状态缓存时间 = 当前时间
                    上下文._战斗状态缓存结果 = True
                    return True
                页面结果 = 识别器.识别(屏幕图像, 战斗中=True)
                if getattr(页面结果, "页面", "") == "战斗中":
                    self._清除奖励页误报标记(上下文)
                    上下文._战斗状态缓存时间 = 当前时间
                    上下文._战斗状态缓存结果 = True
                    return True
                if getattr(页面结果, "页面", "") in {
                    "战斗过渡",
                    "战斗结算",
                    "战斗奖励选择",
                    "断线弹窗",
                    # rc169：战斗模式下页面识别器在无 HUD 时可能返回主页；
                    # 主世界沿用原“战斗过渡”的多帧复核，行为不变。
                    "主世界主页",
                    "夜世界主页",
                }:
                    初始页面 = getattr(页面结果, "页面", "未知")
                    页面记录 = [初始页面]
                    连续结算帧 = int(初始页面 == "战斗结算")
                    最后结算截图 = 屏幕图像 if 连续结算帧 else None
                    复核开始时间 = time.monotonic()
                    # 战斗动画和兵栏特效可能持续数秒；四帧就停止会在真实
                    # 战斗中反复误停。等待期间一律不点击，仍须有明确的
                    # 战斗/连续结算证据才能继续下兵或进入回营。
                    for _ in range(36):
                        if self._已停止(上下文):
                            return False
                        if time.monotonic() - 复核开始时间 >= 20.0:
                            break
                        self._保活心跳(上下文, "主世界战斗状态复核")
                        延时 = getattr(上下文, "脚本延时", None)
                        停止事件 = getattr(上下文, "停止事件", None)
                        if callable(延时):
                            延时(350)
                        elif 停止事件 is not None and callable(getattr(停止事件, "wait", None)):
                            停止事件.wait(0.35)
                        else:
                            time.sleep(0.35)
                        if self._已停止(上下文):
                            return False
                        # rc376：游戏闪退回桌面时，桌面也会被当成「战斗过渡」，以前要看满 18 秒（12/23 05:20）。
                        if len(页面记录) % 6 == 0 and self._游戏不在前台(上下文):
                            上下文.页面恢复失败 = True
                            上下文.置脚本状态("打到一半游戏不在前台了（闪退或退回桌面），不再核对战斗画面，交给待命重新打开")
                            上下文.停止事件.set()
                            return False
                        新截图 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                        if self._画面有强战斗证据(识别器, 新截图):
                            self._清除奖励页误报标记(上下文)
                            上下文._战斗状态缓存时间 = time.monotonic()
                            上下文._战斗状态缓存结果 = True
                            return True
                        新页面 = getattr(识别器.识别(新截图, 战斗中=True), "页面", "未知")
                        页面记录.append(新页面)
                        if 新页面 == "战斗中":
                            self._清除奖励页误报标记(上下文)
                            上下文._战斗状态缓存时间 = time.monotonic()
                            上下文._战斗状态缓存结果 = True
                            return True
                        if 新页面 == "战斗结算":
                            连续结算帧 += 1
                            最后结算截图 = 新截图
                            if 连续结算帧 >= 2:
                                上下文._战斗结束已确认 = True
                                上下文._战斗结束截图 = 最后结算截图.copy()
                                上下文._战斗状态缓存时间 = time.monotonic()
                                上下文._战斗状态缓存结果 = False
                                return False
                        else:
                            连续结算帧 = 0
                    最近页面 = "、".join(页面记录[-8:])
                    if 页面记录[-1] == "战斗奖励选择" and sum(
                        页面 == "战斗奖励选择" for 页面 in 页面记录[-4:]
                    ) >= 3:
                        # 交给已有的奖励/结算过渡等待流程；不能在这里把
                        # 奖励页当作战斗结束，也不能点击任何卡片。
                        上下文._战斗奖励弹窗已确认 = True
                        上下文.置脚本状态(
                            f"战斗奖励页持续出现，停止下兵并等待结算；"
                            f"复核{len(页面记录)}帧，最近页面={最近页面}"
                        )
                        return False
                    上下文.页面恢复失败 = True
                    上下文.置脚本状态(
                        f"战斗页面复核{len(页面记录)}帧仍不明确；"
                        f"初始={初始页面}，最近={最近页面}；"
                        "为避免误下兵或误点回营，已安全停止"
                    )
                    上下文.停止事件.set()
                    return False
            回营模板命中, _, _ = self.模板识别.执行匹配(
                屏幕图像,
                "回营.bmp|回营1.bmp|回营2.bmp|回营3.bmp|领取奖励.bmp|回营_领取奖励.bmp",
                相似度阈值=0.80,
            )
            if 回营模板命中:
                标记缓存时间 = float(getattr(上下文, "_结束标记缓存时间", 0.0))
                if 当前时间 - 标记缓存时间 < 1.2:
                    有结果标记 = bool(getattr(上下文, "_结束标记缓存结果", False))
                else:
                    有结果标记 = self._结束画面有结果标记(屏幕图像)
                    上下文._结束标记缓存时间 = 当前时间
                    上下文._结束标记缓存结果 = 有结果标记
            else:
                上下文._结束标记缓存时间 = 0.0
                上下文._结束标记缓存结果 = False
                有结果标记 = False
            已结束 = bool(回营模板命中 and 有结果标记)
            if 已结束:
                # 需要连续两次命中，防止兵种图标、动画或绿色建筑
                # 与回营模板产生一次性误匹配。
                连续命中 = int(getattr(上下文, "_回营模板连续命中", 0)) + 1
                上下文._回营模板连续命中 = 连续命中
                if 连续命中 >= 2:
                    # 结果页/回营按钮可能只存在很短时间；保存命中时的
                    # 画面，回营任务稍后若已经回到主城仍可用这张图复核。
                    上下文._战斗结束截图 = 屏幕图像.copy()
                    上下文._战斗结束已确认 = True
                    结果 = False
            else:
                上下文._回营模板连续命中 = 0
                # 如果已经识别到战斗入口消失、主城入口出现，说明游戏
                # 可能快速完成了回营流程，也要停止原战场点击。
                已回主城, _, _ = self.模板识别.执行匹配(
                    屏幕图像,
                    "家乡进攻图标.bmp|家乡进攻图标1.bmp|家乡进攻图标2.bmp|家乡进攻图标3.bmp",
                    相似度阈值=0.85,
                )
                if 已回主城 and getattr(上下文, "_已确认进入战斗", False):
                    上下文._战斗结束截图 = 屏幕图像.copy()
                    结果 = False
        except Exception:
            # 首次检测模板暂时未匹配时保守放行；下一次检测仍会重新确认。
            记录当前异常()
            结果 = True
        上下文._战斗状态缓存时间 = 当前时间
        上下文._战斗状态缓存结果 = 结果
        return 结果

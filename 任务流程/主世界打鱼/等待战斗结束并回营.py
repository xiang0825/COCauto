from 工具包.异常记录 import 记录当前异常
import time
import random
import re

import cv2
import numpy as np

from 工具包.工具函数 import OCR区域近似不变
from 任务流程.主世界打鱼 import 奖励宝箱
from 任务流程.倍速按钮 import 倍速按钮Mixin
from 任务流程.基础任务框架 import 基础任务
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 任务流程.主世界打鱼.战斗学习规则 import (
    战斗记录可用于策略学习,
    统计连续低表现次数,
)
from 模块.学习 import 战斗时间线


# 夜世界学习：兵卡用完率低于该值视为“兵卡未放完”（rc169 F4）。
# 模块级常量：不进入 资源/识别/*.json 的可调参数。
_夜世界兵卡用完率门槛 = 80.0


from 模块.检测.模板匹配器 import 模板匹配引擎 as 模板匹配引擎  # noqa: F401  # 兼容旧模块导入路径
class 等待战斗结束并回营任务(倍速按钮Mixin, 基础任务):

    # 实机 1280x720 画面归一化到 800x600 后，“回营”按钮模板的稳定
    # 分数约为 0.85。0.90 会把真实结算页误判成未结束，随后外层资源
    # 循环会在结算页再次打开进攻流程。页面识别器仍会要求结算区域和
    # 结果页特征同时成立，降低这里的模板阈值不会放宽到任意绿色按钮。
    回营按钮相似度阈值 = 0.80
    # 以下模板/阈值可在 资源/识别/结算.json 覆盖（数值与原内联常量一致）。
    回营模板 = "回营1.bmp|回营.bmp|回营2.bmp|回营3.bmp|领取奖励.bmp|回营_领取奖励.bmp|回营_战争地图.bmp"
    回营复核模板 = "回营1.bmp|回营.bmp|回营2.bmp|回营3.bmp|回营_战争地图.bmp"
    领取奖励强按钮模板 = "领取奖励.bmp|回营_领取奖励.bmp"
    领取奖励强按钮阈值 = 0.90
    放弃战斗模板 = "放弃战斗1.bmp|放弃战斗2.bmp|放弃战斗3.bmp|放弃战斗4.bmp|结束战斗1.bmp"
    放弃战斗阈值 = 0.9
    点击确定模板 = "点击确定1.bmp|点击确定2.bmp|点击确定3.bmp"
    点击确定阈值 = 0.9
    主城图标模板 = "家乡进攻图标.bmp|家乡进攻图标1.bmp|家乡进攻图标2.bmp|家乡进攻图标3.bmp"
    主城图标复核阈值 = 0.85
    回营后主城确认阈值 = 0.8

    观察几秒就转待命 = 20 * 60.0      # rc402：以前没有上限，停在不认得的画面会一直等到早上

    @staticmethod
    def _可接续主世界页面可信(页面结果) -> bool:
        """确认主页，或确认新版主世界战斗模式页，才能接续任务。"""
        页面 = getattr(页面结果, "页面", "")
        try:
            可信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            return False
        if 页面 == "主世界战斗模式选择":
            return (
                getattr(页面结果, "世界", "") == "主世界"
                and 可信度 >= 0.90
            )
        if 页面 != "主世界主页" or 可信度 < 0.50:
            return False
        依据 = tuple(getattr(页面结果, "依据", ()) or ())
        return any("主世界资源栏" in 项 for 项 in 依据) and any(
            "主世界入口" in 项 or "新版战斗入口" in 项 for 项 in 依据
        )

    def _复核主世界候选(self, 上下文, 按钮区域) -> tuple[bool, object, str]:
        """主页单帧候选必须由强制新帧再次确认，过滤战斗中的偶发误识别。"""
        上下文.脚本延时(350)
        try:
            try:
                复核画面 = 上下文.op.获取屏幕图像cv(
                    *按钮区域, 强制刷新=True
                )
            except TypeError:
                复核画面 = 上下文.op.获取屏幕图像cv(*按钮区域)
        except Exception:
            记录当前异常()
            return False, None, "新帧获取失败"

        if 检测游戏登录状态任务._检测断线弹窗(复核画面)[0]:
            return False, 复核画面, "断线弹窗"

        获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
        if callable(获取识别器):
            try:
                页面结果 = 获取识别器().识别(复核画面, 战斗中=False)
            except Exception:
                记录当前异常()
                return False, 复核画面, "页面复核异常"
            当前页面 = getattr(页面结果, "页面", "未知")
            return (
                self._可接续主世界页面可信(页面结果),
                复核画面,
                当前页面,
            )

        try:
            命中, _, _ = self.模板识别.执行匹配(
                复核画面,
                self.主城图标模板,
                相似度阈值=self.主城图标复核阈值,
            )
        except Exception:
            记录当前异常()
            return False, 复核画面, "主页模板复核异常"
        return bool(命中), 复核画面, "主世界主页" if 命中 else "未知"

    @staticmethod
    def _战斗HUD分数(上下文, 屏幕图像) -> tuple[float, float]:
        try:
            获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
            if not callable(获取识别器):
                return 0.0, 0.0
            识别器 = 获取识别器()
            return (
                float(识别器._红色放弃按钮分数(屏幕图像)),
                float(识别器._战斗倒计时分数(屏幕图像)),
            )
        except (AttributeError, TypeError, ValueError):
            return 0.0, 0.0

    @staticmethod
    def _画面仍在战斗(上下文, 屏幕图像) -> bool:
        """放弃按钮或倒计时仍在时，普通结算候选不得直接触发输入。"""
        放弃按钮分数, 倒计时分数 = 等待战斗结束并回营任务._战斗HUD分数(
            上下文, 屏幕图像
        )
        return 放弃按钮分数 >= 0.90 or (
            倒计时分数 >= 0.90 and getattr(上下文, "_倒计时不可信", False) is not True)

    像结算几秒就算打完 = 8.0

    def _像结算却说在打(self, 上下文, 屏幕图像) -> bool:
        """左下没有红色「放弃」、下面有回营按钮，只剩「倒计时」说还在打。"""
        try:
            识别器 = 上下文._获取点击页面识别器()
            return (float(识别器._红色放弃按钮分数(屏幕图像)) < 0.50
                    and 识别器.定位结算回营按钮(屏幕图像, 允许单帧战斗信号=True) is not None)
        except (AttributeError, TypeError, ValueError):
            return False

    def _复核最终帧结算按钮(self, 上下文, 屏幕图像, 原候选点) -> bool:
        """复核最终帧的结算结构和按钮位置，过滤单帧战斗信号残留。

        调用点此前已经通过两帧结算页/按钮复核。最终帧只有一个战斗
        HUD 信号时，再要求强结算结构和同位置的绿色回营按钮；双重战斗
        信号、按钮消失或坐标跳变一律继续等待。
        """
        获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
        if not callable(获取识别器):
            return False
        try:
            识别器 = 获取识别器()
            放弃按钮分数, 倒计时分数 = self._战斗HUD分数(上下文, 屏幕图像)
            if 放弃按钮分数 >= 0.90 and 倒计时分数 >= 0.90:
                return False
            定位回营 = getattr(识别器, "定位结算回营按钮", None)
            if not callable(定位回营):
                return False
            复核点 = 定位回营(
                屏幕图像,
                允许单帧战斗信号=True,
            )
            if 复核点 is None:
                return False
            if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2:
                return False
            高, 宽 = 屏幕图像.shape[:2]
            最大偏差 = max(18, round(max(宽, 高) * 0.025))
            return (
                abs(int(复核点[0]) - int(原候选点[0])) <= 最大偏差
                and abs(int(复核点[1]) - int(原候选点[1])) <= 最大偏差
            )
        except (AttributeError, TypeError, ValueError):
            return False

    结算动画补拍次数 = 3
    结算动画补拍间隔毫秒 = 1500
    _战斗等待轮询间隔毫秒 = 2000
    _同帧跳过轮询间隔毫秒 = 800
    _安全观察轮询间隔毫秒 = 2500

    @staticmethod
    def _解析有效帧标识(原始标识) -> tuple[int, float] | None:
        if (
            isinstance(原始标识, tuple)
            and len(原始标识) == 2
            and isinstance(原始标识[0], int)
            and not isinstance(原始标识[0], bool)
            and isinstance(原始标识[1], (int, float))
            and not isinstance(原始标识[1], bool)
        ):
            return (int(原始标识[0]), float(原始标识[1]))
        return None

    @classmethod
    def _获取缓存帧状态(cls, 上下文) -> tuple[tuple[int, float] | None, bool]:
        """返回 (帧标识, 缓存帧是否仍在有效期内)；无缓存能力时返回 (None, False)。"""
        op = getattr(上下文, "op", None)
        if op is None:
            return None, False
        取标识 = getattr(op, "获取帧标识", None)
        查有效 = getattr(op, "缓存帧仍有效", None)
        if callable(取标识) and callable(查有效):
            try:
                帧标识 = cls._解析有效帧标识(取标识())
                有效 = 查有效()
                if 帧标识 is not None and isinstance(有效, bool):
                    return 帧标识, 有效
            except Exception:
                记录当前异常()
                return None, False
        return None, False

    @classmethod
    def _获取帧标识(cls, 上下文) -> tuple[int, float] | None:
        op = getattr(上下文, "op", None)
        if op is None:
            return None
        取标识 = getattr(op, "获取帧标识", None)
        if callable(取标识):
            try:
                return cls._解析有效帧标识(取标识())
            except Exception:
                记录当前异常()
                return None
        return None

    def _结算动画后补记或安全回营(self, 上下文, 候选点, 按钮区域, 结算页已复核) -> bool:
        """结果页动画（摧毁率从 0% 递增、星星逐个点亮）期间读到的字段常常
        矛盾或缺失。先等动画结束补拍重记；仍不完整时，只要连续两张新帧都
        确认是结算页、没有战斗 HUD、同位置仍是回营按钮，就回营且本场不计入
        统计，不再因为统计缺字段停在结算页等 10~20 分钟。返回 True 表示可以回营。
        """
        for 补拍序号 in range(int(self.结算动画补拍次数)):
            if getattr(self, "_本场统计已写入", False):
                break  # 已写过一条不完整统计，不能重复计数
            保活 = getattr(上下文, "保活心跳", None)
            if callable(保活):
                保活(f"结算动画补拍复核({补拍序号 + 1}/{int(self.结算动画补拍次数)})")
            上下文.脚本延时(int(self.结算动画补拍间隔毫秒))
            try:
                try:
                    画面 = 上下文.op.获取屏幕图像cv(*按钮区域, 强制刷新=True)
                except TypeError:
                    画面 = 上下文.op.获取屏幕图像cv(*按钮区域)
            except Exception:
                记录当前异常()
                continue
            if self._画面仍在战斗(上下文, 画面):
                continue
            if self.记录战斗结果(上下文, 画面, 结算页已复核):
                上下文.置脚本状态("结算动画结束后补拍，结果字段已完整记录")
                return True
        if self._两帧确认结算页可回营(上下文, 候选点, 按钮区域):
            上下文.置脚本状态(
                "结果字段仍未完整确认，本场不计入胜率统计；"
                "两帧新画面确认结算页与同位置回营按钮，安全回营"
            )
            return True
        return False

    def _两帧确认结算页可回营(self, 上下文, 候选点, 按钮区域) -> bool:
        """连续两张新帧：页面识别为结算页、无战斗 HUD、回营模板在原位置。"""
        通过 = 0
        for 序号 in range(2):
            if 序号:
                上下文.脚本延时(700)
            try:
                try:
                    画面 = 上下文.op.获取屏幕图像cv(*按钮区域, 强制刷新=True)
                except TypeError:
                    画面 = 上下文.op.获取屏幕图像cv(*按钮区域)
            except Exception:
                记录当前异常()
                return False
            if not self._页面确认是结算页(上下文, 画面):
                return False
            try:
                命中, 点, _ = self.模板识别.执行匹配(
                    画面,
                    self.回营复核模板,
                    相似度阈值=self.回营按钮相似度阈值,
                )
            except Exception:
                记录当前异常()
                return False
            if not 命中:
                # 模板未命中时允许页级视觉定位的回营卡片（与主循环回退一致）
                try:
                    点 = 上下文._获取点击页面识别器().定位结算回营按钮(画面)
                except Exception:
                    记录当前异常()
                    点 = None
                命中 = 点 is not None
            if not 命中 or abs(int(点[0]) - int(候选点[0])) > 25 or abs(int(点[1]) - int(候选点[1])) > 25:
                return False
            通过 += 1
        return 通过 == 2

    def _复核最终结算页证据(self, 上下文, 屏幕图像, 原候选点) -> bool:
        """普通结算帧必须同时确认结算结构与同位置回营按钮。"""
        return bool(
            self._页面确认是结算页(上下文, 屏幕图像)
            and self._复核最终帧结算按钮(
                上下文, 屏幕图像, 原候选点
            )
        )

    def _页面确认是结算页(self, 上下文, 屏幕图像) -> bool:
        """复用点击护栏的页面识别，确认模板命中确实是结果页。"""
        if self._画面仍在战斗(上下文, 屏幕图像):
            return False
        try:
            获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
            if not callable(获取识别器):
                return False
            结果 = 获取识别器().识别(屏幕图像, 战斗中=False)
            return bool(
                getattr(结果, "页面", "") == "战斗结算"
                and float(getattr(结果, "可信度", 0.0)) >= self.回营按钮相似度阈值
            )
        except Exception:
            记录当前异常()
            return False

    def _结果页按钮可信(self, 上下文, 屏幕图像) -> bool:
        """回营模板命中后再确认结果页，避免误点战场中的绿色区域。"""
        if self._画面仍在战斗(上下文, 屏幕图像):
            return False
        if getattr(上下文, "_战斗结束已确认", False):
            return True
        if self._页面确认是结算页(上下文, 屏幕图像):
            return True
        try:
            强按钮, _, _ = self.模板识别.执行匹配(
                屏幕图像,
                self.领取奖励强按钮模板,
                相似度阈值=self.领取奖励强按钮阈值,
            )
            if 强按钮:
                return True
            OCR结果, _ = self.ocr引擎(屏幕图像, use_cls=False)
            文本 = "".join(str(项[1]) for 项 in (OCR结果 or []) if len(项) > 1)
            return any(
                关键词 in 文本
                for 关键词 in (
                    "胜利", "勝利", "获胜", "獲勝", "失败", "失敗",
                    "战败", "戰敗", "摧毁", "摧毀", "推毁", "推毀",
                    "你得", "你获得", "你獲得", "回营", "回營", "回誉",
                    "接力赛", "接力賽",
                )
            )
        except Exception:
            记录当前异常()
            return False

    def _确认无结算回城(self, 上下文, 来源: str, 结果已记录=False) -> bool:
        """只在连续确认主世界后接续任务；缺失的战果绝不补造。"""
        if not self.等待主界面就绪(上下文):
            上下文.置脚本状态(
                f"{来源}后主世界未通过连续复核，禁止进入下一场"
            )
            return False
        上下文._已确认进入战斗 = False
        上下文._战斗中 = False
        上下文._启动时已有战斗 = False
        上下文._回营模板连续命中 = 0
        清理 = getattr(上下文, "清除战斗结算保护状态", None)
        if callable(清理):
            清理(来源=f"{来源}后主世界")
        else:
            上下文._战斗结束已确认 = False
            上下文._战斗结束截图 = None
        if 结果已记录:
            上下文._战后星级奖励检查截止时间 = time.monotonic() + 180.0
            上下文._战后奖励动画处理中 = False
            上下文._战后奖励OCR检查时间 = 0.0
            上下文.置脚本状态(f"{来源}后连续确认主世界；战果已记录，继续已选任务")
        else:
            上下文.置脚本状态(
                f"{来源}后连续确认主世界；本场战斗结果丢失，"
                "不猜测胜负、星数或摧毁率，不计入学习胜率；继续已选任务"
            )
        return True

    # 主世界倍速按钮在右侧、摧毁率上方（剩约 1 分钟时出现）。
    倍速世界名 = "主世界"
    倍速按钮区域 = (740, 260, 795, 328)
    倍速按钮点击点 = (767, 294)

    def _点倍速按钮(self, x: int, y: int) -> bool:
        # 按钮已由绿色结构和 OCR“1x/2x”双重确认；此阶段普通点击会被战斗护栏拦下。
        return bool(self.上下文.点击已确认安全按钮(x, y))

    def _等待中更新实时摧毁率(self, 上下文, 屏幕图像) -> int | None:
        """从已抓取的战斗画面更新百分比，避免只保存投兵结束时的旧值。"""
        try:
            if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2:
                return None
            高, 宽 = 屏幕图像.shape[:2]
            # 800x600 参考画布上，新版战斗 HUD 的摧毁率位于右下角。
            # 整屏截图即使设备比例不同，也按相同比例取框，避免裁到兵栏。
            x1, x2 = round(宽 * 630 / 800), round(宽 * 800 / 800)
            y1, y2 = round(高 * 390 / 600), round(高 * 510 / 600)
            区域 = 屏幕图像[y1:y2, x1:x2]
            if 区域.size == 0:
                return None
            上次ROI = getattr(self, "_上次摧毁率ROI", None)
            上次引擎 = getattr(self, "_上次摧毁率OCR引擎", None)
            if (
                上次引擎 is self.ocr引擎
                and OCR区域近似不变(区域, 上次ROI)
            ):
                from 模块 import 性能计数器 as _性能

                _性能.记录命中("OCR")
                return getattr(self, "_上次摧毁率值", None)
            OCR结果, _ = self.ocr引擎(区域, use_cls=False)
            文本 = "".join(
                str(项[1]) for 项 in (OCR结果 or []) if len(项) > 1
            ).replace("％", "%")
            匹配 = re.search(r"(?<!\d)(100|[1-9]?\d)\s*%", 文本)
            if not 匹配:
                self._上次摧毁率ROI = 区域.copy()
                self._上次摧毁率OCR引擎 = self.ocr引擎
                self._上次摧毁率值 = None
                return None
            当前值 = max(0, min(100, int(匹配.group(1))))
            self._上次摧毁率ROI = 区域.copy()
            self._上次摧毁率OCR引擎 = self.ocr引擎
            self._上次摧毁率值 = 当前值
            旧值 = max(
                int(getattr(上下文, "本场实时摧毁率", 0) or 0),
                int(getattr(上下文, "本场最高实时摧毁率", 0) or 0),
            )
            最高值 = max(旧值, 当前值)
            上下文.本场实时摧毁率 = 最高值
            上下文.本场最高实时摧毁率 = 最高值
            if 最高值 > 旧值:
                上下文.置脚本状态(f"战斗等待期间摧毁率进度：{最高值}%")
                战斗时间线.记(上下文, "记进度", 最高值)
            return 最高值
        except Exception as 异常:
            上下文.置脚本状态(
                f"战斗等待期间摧毁率复核失败：{type(异常).__name__}"
            )
            return None

    def 执行(self) -> bool:
        上下文 = self.上下文
        当前奖励检查截止 = float(
            getattr(上下文, "_战后星级奖励检查截止时间", 0.0) or 0.0
        )
        上下文._战后星级奖励检查截止时间 = max(
            当前奖励检查截止, time.monotonic() + 180.0
        )

        # 判断是否为速刷模式（排位赛禁止速刷提前放弃，全力争星与摧毁率）
        是否排位赛 = any(getattr(上下文, 名, False) is True for 名 in ("_本场为排位赛", "_本场为部落战"))
        是否速刷模式 = (not 是否排位赛) and bool(
            上下文.数据库.获取设置().是否快速刷资源
        )

        if 是否速刷模式:
            # 速刷模式：等待4-7秒后主动放弃战斗，直接回营
            上下文.置脚本状态("速刷模式：等待4-7秒后放弃战斗", 3*60)
            上下文.脚本延时(random.randint(4*1000, 7*1000))
            # 速刷等待期间战斗可能已经自然结束。此时画面已经是结算
            # 页，不能再把“找不到放弃按钮”当作失败，也不能盲点结算
            # 页上的其它按钮；直接交给统一回营状态机确认结果和回营。
            if self._当前已确认结算页(上下文):
                上下文.置脚本状态("速刷等待期间战斗已结束，跳过放弃确认并直接回营")
            else:
                已点击放弃 = self.点击放弃战斗按钮(上下文)
                if not 已点击放弃:
                    # 速刷等待和寻找按钮之间可能正好完成自然结算；
                    # 不能把已到结算页误报成“放弃按钮丢失”。
                    if self._当前已确认结算页(上下文):
                        上下文.置脚本状态(
                            "寻找放弃按钮期间战斗已自然结束，跳过放弃确认并直接回营"
                        )
                    else:
                        上下文.置脚本状态("未找到放弃战斗按钮，回营失败")
                        return False
                elif self._当前已确认结算页(上下文):
                    # 点击放弃后游戏可能立即完成结算，确认框已被结果页
                    # 替换时禁止再点击一次“确定”，避免误触结果页控件。
                    上下文.置脚本状态(
                        "放弃操作后战斗已进入结算页，跳过投降确认并直接回营"
                    )
                elif not self.点击确定(上下文):
                    # 确认按钮等待期间同样可能自然结算，做一次最后复核。
                    if self._当前已确认结算页(上下文):
                        上下文.置脚本状态(
                            "等待投降确认期间战斗已自然结束，跳过确认并直接回营"
                        )
                    elif self.等待主界面就绪(上下文):
                        # 测试服/部分版本点击放弃后可能直接回到主世界，
                        # 不显示“确定投降”弹窗。此时页面已经安全恢复，
                        # 但没有结算页就无法可靠记录星数和摧毁率；不能
                        # 把它写成“回营失败”，也不能放行下一场战斗。
                        上下文.置脚本状态(
                            "放弃战斗后已直接回到主世界，但未出现投降确认或结算页；"
                            "本场结果未完整确认，禁止开始下一场"
                        )
                        return False
                    else:
                        上下文.置脚本状态(
                            "未找到放弃战斗确认按钮，也未确认回到主世界；保留当前画面"
                        )
                        return False
            if not self.等待回营地按钮出现(上下文):
                return False
        else:
            # 正常模式：等待战斗自然结束
            上下文.置脚本状态("开始执行回营操作", 6*60)
            # rc182 #5：外围打光提前撤退（默认关闭）。无论是否触发，都交回
            # 下面同一条结算确认/结果记录/主页复核链路，不跳过任何结算锁。
            上下文._本场提前撤退 = False
            if not 是否排位赛:
                try:
                    from 任务流程.主世界打鱼.提前撤退 import 监控并执行提前撤退

                    撤退结果 = 监控并执行提前撤退(self, 上下文)
                    if 撤退结果 == "已撤退":
                        上下文.置脚本状态("[提前撤退] 已完成两步撤退，转入结算确认与回营")
                except Exception as 异常:
                    上下文.置脚本状态(f"[提前撤退] 监控异常，交回自然等待：{异常}")
            if not self.等待回营地按钮出现(上下文):
                上下文._本场为排位赛 = False
                上下文._排位要求满兵 = False
                return False

        上下文._本场为排位赛 = False
        上下文._排位要求满兵 = False
        上下文.置脚本状态("回营完成")
        return True

    def _当前已确认结算页(self, 上下文) -> bool:
        """判断速刷等待结束时是否已经自然进入结算页。"""
        if bool(getattr(上下文, "_战斗结束已确认", False)):
            return True
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return False
        try:
            try:
                结果 = 识别(强制=True)
            except TypeError:
                结果 = 识别()
            return getattr(结果, "页面", "") in {"战斗结算", "结算"}
        except Exception:
            记录当前异常()
            return False

    def 点击放弃战斗按钮(self, 上下文) -> bool:
        """点击放弃战斗按钮"""
        def 安全点击已确认按钮(x, y) -> bool:
            # 该坐标已经同时经过战斗页与红色按钮几何/模板确认。
            # 普通点击在点击后的瞬间复核到“战斗过渡”时会把已经
            # 成功发出的放弃点击误报为失败；专用通道仍是精确点击，
            # 但允许页面从战斗切换到投降确认/结算层。
            专用点击 = getattr(上下文, "点击已确认安全按钮", None)
            if callable(专用点击):
                return bool(专用点击(x, y, 延时=100))
            return 上下文.点击(x, y) is not False

        按钮区域 = (0, 0, 800, 600)
        模板路径 = self.放弃战斗模板
        超时时间 = 30  # 等待30秒
        开始时间 = time.time()

        while time.time() - 开始时间 < 超时时间:
            # 获取按钮区域图像
            屏幕图像 = 上下文.op.获取屏幕图像cv(*按钮区域)
            # 执行模板匹配
            是否匹配, (x, y), _ = self.模板识别.执行匹配(屏幕图像, 模板路径, 相似度阈值=self.放弃战斗阈值)
            if 是否匹配:
                return 安全点击已确认按钮(x, y)

            # 国际服/测试服的按钮字体和缩放会变化，旧小模板在实机上
            # 只有约 0.71~0.78 分，不能继续把“等待按钮”拖满30秒。
            # 这里要求页面识别已经确认仍在战斗，再用左下角红色横向
            # 按钮的几何特征定位，避免把地图或兵栏上的红色物体当作
            # 输入目标。坐标仍是 800x600 逻辑画布，和上下文点击一致。
            红色按钮 = self._定位红色放弃按钮(上下文, 屏幕图像)
            if 红色按钮 is not None:
                上下文.置脚本状态(
                    f"模板未命中，已通过战斗页红色按钮几何定位放弃："
                    f"{红色按钮[0]},{红色按钮[1]}"
                )
                return 安全点击已确认按钮(*红色按钮)

            # 间隔检测
            上下文.脚本延时(1000)

        return False

    def 点击确定(self, 上下文) -> bool:
        """点击确定按钮"""
        按钮区域 = (0, 0, 800, 600)
        模板路径 = self.点击确定模板
        超时时间 = 5  # 等待30秒
        开始时间 = time.time()

        while time.time() - 开始时间 < 超时时间:
            # 获取按钮区域图像
            屏幕图像 = 上下文.op.获取屏幕图像cv(*按钮区域)
            # 执行模板匹配
            是否匹配, (x, y), _ = self.模板识别.执行匹配(屏幕图像, 模板路径, 相似度阈值=self.点击确定阈值)
            if 是否匹配:
                专用点击 = getattr(上下文, "点击已确认安全按钮", None)
                if callable(专用点击):
                    return bool(专用点击(x, y, 延时=100))
                return 上下文.点击(x, y) is not False
            # “要投降吗？”确认框的繁体按钮在测试服上与旧模板差异
            # 较大。这里同时要求中央下方存在绿色“确定”和左侧橙色
            # “取消”，只返回绿色按钮中心，不会把普通主世界绿色控件
            # 当成确认输入。
            确认按钮 = self._定位放弃确认按钮(屏幕图像)
            if 确认按钮 is not None:
                上下文.置脚本状态(
                    f"模板未命中，已通过投降确认框几何定位确定："
                    f"{确认按钮[0]},{确认按钮[1]}"
                )
                # 这里已经由同一帧同时确认了绿色“确定”和橙色“取消”。
                # 测试服的该确认框会被通用页面识别归类为“断线弹窗”，
                # 普通点击因此会被战斗/断线护栏拒绝，导致速刷卡在确认框。
                # 只对这个经过双按钮几何确认的非购买按钮使用专用通道，
                # 不放宽普通点击，也不允许它触碰商店或宝石入口。
                专用点击 = getattr(上下文, "点击已确认安全按钮", None)
                if callable(专用点击):
                    return bool(专用点击(*确认按钮, 延时=100))
                return 上下文.点击(*确认按钮) is not False

            # 间隔检测
            上下文.脚本延时(1000)

        return False

    def _定位放弃确认按钮(self, 屏幕图像) -> tuple[int, int] | None:
        """定位投降确认框的绿色确定按钮，要求同时存在橙色取消按钮。"""
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2:
            return None
        try:
            高, 宽 = 屏幕图像.shape[:2]
            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)

            def 最大按钮(下限, 上限, 左范围, 右范围):
                掩码 = cv2.inRange(
                    hsv,
                    np.array(下限, dtype=np.uint8),
                    np.array(上限, dtype=np.uint8),
                )
                掩码 = cv2.morphologyEx(
                    掩码,
                    cv2.MORPH_CLOSE,
                    cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)),
                )
                _, _, 统计, _ = cv2.connectedComponentsWithStats(掩码, 8)
                候选 = []
                for x, y, 方框宽, 方框高, 面积 in 统计[1:]:
                    if not (
                        面积 >= int(宽 * 高 * 0.012)
                        and 方框宽 >= int(宽 * 0.12)
                        and 方框高 >= int(高 * 0.07)
                        and 左范围 <= x <= 右范围
                        and int(高 * 0.48) <= y <= int(高 * 0.72)
                    ):
                        continue
                    候选.append((int(x), int(y), int(方框宽), int(方框高), int(面积)))
                return max(候选, key=lambda 项: 项[-1], default=None)

            绿色 = 最大按钮((25, 60, 80), (100, 255, 255), 宽 * 0.42, 宽 * 0.80)
            橙色 = 最大按钮((5, 80, 80), (28, 255, 255), 宽 * 0.18, 宽 * 0.42)
            if 绿色 is None or 橙色 is None:
                return None
            if abs(绿色[1] - 橙色[1]) > max(20, int(高 * 0.06)):
                return None
            scale_x = 800 / max(1, 宽)
            scale_y = 600 / max(1, 高)
            return (
                int((绿色[0] + 绿色[2] / 2) * scale_x),
                int((绿色[1] + 绿色[3] / 2) * scale_y),
            )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None
        return None

    @staticmethod
    def _检查并选择战斗奖励(上下文) -> bool:
        选择 = getattr(上下文, "尝试选择战斗奖励", None)
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(选择) or not callable(识别):
            return False
        try:
            结果 = 识别()
        except Exception:
            记录当前异常()
            return False
        if getattr(结果, "页面", "") != "战斗奖励选择":
            return False
        try:
            return bool(选择())
        except Exception as 异常:
            上下文.置脚本状态(f"等待回营期间选择战斗奖励异常：{异常}")
            return False

    @staticmethod
    def _英雄卡又亮就再放(上下文, 屏幕图像) -> None:
        """有的装备一场能放三次；等结算时盯着，卡亮了就再点。选奖励的弹窗会把画面压暗，那时不点。"""
        try:
            from 任务流程.主世界打鱼 import 再放技能
            from 任务流程.主世界打鱼.进攻_英雄技能 import 英雄技能Mixin

            if not isinstance(屏幕图像, np.ndarray) or 英雄技能Mixin._战斗画面被压暗(屏幕图像):
                return
            再放技能.再放(上下文, 屏幕图像, 英雄技能Mixin._英雄技能点击点列表, 没放过的也放=True)
        except Exception:
            记录当前异常()

    悄悄断线秒 = 270.0
    # rc367：点「回营」后还停在结算页。一天 109 场里最长 22 秒自己恢复，过了 24 秒才切出去再切回来。
    回营没反应秒 = 24.0

    游戏不见几秒就不等 = 8.0

    def _游戏不见了多久(self, 上下文, 屏幕图像) -> float | None:
        """画面连着不是游戏已经几秒；是游戏画面返回 None。"""
        获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
        判断 = getattr(获取识别器(), "不是游戏画面", None) if callable(获取识别器) else None
        if not callable(判断) or 判断(屏幕图像) is not True:
            self._游戏不见了从 = None
            return None
        if getattr(self, "_游戏不见了从", None) is None:
            self._游戏不见了从 = time.monotonic()
        return time.monotonic() - self._游戏不见了从

    def 等待回营地按钮出现(self, 上下文) -> bool:
        """使用模板匹配检测下一个按钮"""

        按钮区域 = (0, 0, 800, 600)
        模板路径 = self.回营模板
        # 六分钟作为自动等待的软上限。生产上下文带有停止事件：超过上限后
        # 不再跑高频战斗进度识别，只低频观察；用户手动回营并经主页复核后，
        # 让主任务链自然接续。这样不会因为等待超时把整条任务链永久结束。
        超时时间 = 6*60
        开始时间 = time.time()
        上次等待心跳 = time.monotonic()
        上次断线检查 = float("-inf")
        上次奖励检查 = float("-inf")
        断线恢复次数 = 0
        断线后结果可能丢失 = False
        已报告延长等待 = False
        安全观察模式 = False
        切过去又切回 = False
        开过几个宝箱 = 0
        停止事件 = getattr(上下文, "停止事件", None)
        支持安全停止 = callable(getattr(停止事件, "is_set", None))
        # 使用当前循环首次时间戳即可；避免额外读取单调时钟破坏等待状态机的可测性。
        上次实时摧毁率复核 = 0.0

        是否已点击回营 = False
        回营确认失败次数 = 0
        结果已记录 = False
        屏幕图像 = None
        上次处理帧标识 = None
        self._游戏不见了从 = 像结算从 = None
        上下文._倒计时不可信 = False
        节流设置 = getattr(上下文, "设置运行节流场景", None)
        原节流场景 = getattr(上下文, "_运行节流场景", "活跃")
        if callable(节流设置):
            节流设置("战斗等待")
        try:
          while True:
            if 停止事件 is not None and 停止事件.is_set():
                上下文.置脚本状态("回营等待收到停止请求，保留当前画面并停止输入")
                return False
            if time.time() - 开始时间 >= 超时时间 and not 安全观察模式:
                安全观察模式 = True
                if callable(节流设置):
                    节流设置("待命观察")
                上下文.置脚本状态(
                    "等待战斗结算超过6分钟；保留画面并切换为低频安全观察，"
                    "仅在确认断线恢复或连续确认主世界后继续，不对未知页面输入"
                )
                保存现场 = getattr(上下文, "保存待命现场截图", None)
                if callable(保存现场):
                    try:
                        保存现场(
                            "战斗结算等待超时并转入低频安全观察（未确认回营）",
                            屏幕图像=屏幕图像 if hasattr(屏幕图像, "shape") else None,
                        )
                    except Exception:
                        记录当前异常()
                if not 支持安全停止:
                    # 兼容缺少停止控制的测试/旧调用方，避免不可取消的无限阻塞。
                    break
            if not 已报告延长等待 and time.time() - 开始时间 >= 3*60:
                上下文.置脚本状态(
                    "战斗/结算已等待超过3分钟；继续安全复核，6分钟后转为低频观察"
                )
                已报告延长等待 = True
            elif (已报告延长等待 and not 切过去又切回
                    and time.time() - 开始时间 >= self.悄悄断线秒):
                # 一场最多打 3 分钟，到这时候还没结算，是连接悄悄断了；游戏自己要等约 11 分钟才弹窗（12/19～12/22 五次）。
                切过去又切回 = True
                切换 = getattr(上下文, "切出去再切回来", None)
                if callable(切换):
                    上下文.置脚本状态("4 分半还没结算，像是连接悄悄断了；退到桌面再切回来，让游戏重新连上")
                    if 切换():
                        断线后结果可能丢失 = True
                        上次处理帧标识 = None
                        上下文.脚本延时(3000)
                        continue
            # 上层监控按最后一条日志的过期时间判断“无心跳”。结算动画
            # 或 OCR 等待期间即使线程仍在正常轮询，也可能整分钟没有
            # 状态变化；定期续报，避免误停后把游戏闲置到断线。
            保活 = getattr(上下文, "保活心跳", None)
            if callable(保活):
                保活("等待主世界战斗结束与回营")
            当前单调时间 = time.monotonic()
            if 当前单调时间 - 上次等待心跳 >= 20:
                上下文.置脚本状态("仍在等待战斗结算及回营按钮", 75)
                上次等待心跳 = 当前单调时间
            当前帧标识, 缓存有效 = self._获取缓存帧状态(上下文)
            if (
                当前帧标识 is not None
                and 上次处理帧标识 is not None
                and 当前帧标识 == 上次处理帧标识
                and 缓存有效
            ):
                # 同一张缓存帧绝不重复做页面识别、模板匹配或 OCR。
                上下文.脚本延时(
                    self._安全观察轮询间隔毫秒 if 安全观察模式 else self._同帧跳过轮询间隔毫秒
                )
                continue
            # 获取按钮区域图像
            屏幕图像 = 上下文.op.获取屏幕图像cv(*按钮区域)
            新帧标识 = self._获取帧标识(上下文)
            if (
                新帧标识 is not None
                and 上次处理帧标识 is not None
                and 新帧标识 == 上次处理帧标识
            ):
                上下文.脚本延时(
                    self._安全观察轮询间隔毫秒 if 安全观察模式 else self._同帧跳过轮询间隔毫秒
                )
                continue
            上次处理帧标识 = 新帧标识
            不见几秒 = self._游戏不见了多久(上下文, 屏幕图像)
            if 不见几秒 is not None:
                if 不见几秒 >= self.游戏不见几秒就不等:
                    上下文.置脚本状态("等结算时游戏不见了（闪退、退到桌面，或被别的画面盖住），不再等；转入待命把游戏重新打开")
                    上下文.页面恢复失败 = True
                    return False
                上下文.脚本延时(1000)
                continue
            # 结果已经记下、或早就过了一场最长的时间，却停在宝箱页：敲开，别一直等结算。
            if (
                (结果已记录 or 已报告延长等待)
                and 开过几个宝箱 < 奖励宝箱.一场最多几个
                and self._停在宝箱页就敲开(上下文, 屏幕图像)
            ):
                开过几个宝箱 += 1
                开始时间, 已报告延长等待, 安全观察模式 = time.time(), False, False
                断线后结果可能丢失 = True      # 敲完直接回主页，下一轮要认得出来
                上次处理帧标识 = None
                if callable(节流设置):
                    节流设置("战斗等待")
                continue
            if 安全观察模式 and time.time() - 开始时间 >= self.观察几秒就转待命:
                上下文.置脚本状态("等结算等了二十分钟，一场最多打三分钟，不会再有结果；转入待命，照平常的办法恢复")
                上下文.页面恢复失败 = True
                return False
            # 战斗选项活动：摧毁率到里程碑时战场上弹出“选择一项奖励！”，
            # 不选的话剩余战斗时间全浪费、奖励也拿不到。低频复核页面，
            # 只在框架 OCR 确认标题后才点卡片。
            if (
                not 是否已点击回营
                and not 安全观察模式
                and 当前单调时间 - 上次奖励检查 >= 2.0
            ):
                上次奖励检查 = 当前单调时间
                if self._检查并选择战斗奖励(上下文):
                    上次处理帧标识 = None
                    continue
            # 断线遮罩会露出底层战斗倒计时和放弃按钮。先以独立的弹窗
            # 几何/文字证据复核，再判断底层战斗 HUD；正常战斗每2秒才
            # 检测一次，避免高频整屏分配增加内存与截图延迟。
            if 当前单调时间 - 上次断线检查 >= 2.0:
                上次断线检查 = 当前单调时间
                断线候选, _ = 检测游戏登录状态任务._检测断线弹窗(屏幕图像)
                if 断线候选:
                    上下文.脚本延时(500)
                    try:
                        复核画面 = 上下文.op.获取屏幕图像cv(
                            *按钮区域, 强制刷新=True
                        )
                    except TypeError:
                        复核画面 = 上下文.op.获取屏幕图像cv(*按钮区域)
                    断线确认, _ = 检测游戏登录状态任务._检测断线弹窗(复核画面)
                    if 断线确认:
                        if 断线恢复次数 >= 3:
                            上下文.置脚本状态(
                                "本场战斗连续重连3次后仍出现断线弹窗，停止重复恢复并保留现场"
                            )
                            上下文.页面恢复失败 = True
                            return False
                        断线恢复次数 += 1
                        上下文.置脚本状态(
                            f"战斗/回营等待时两帧确认断线弹窗，第{断线恢复次数}次交给游戏内重连流程；"
                            "不点击底层战斗或回营按钮"
                        )
                        登录任务 = 检测游戏登录状态任务(上下文)
                        if not 登录任务.执行(首次登录=False, 仅恢复连接=True):
                            上下文.页面恢复失败 = True
                            上下文.置脚本状态(
                                "战斗中断线恢复失败，保留当前页面并停止后续输入"
                            )
                            return False
                        上下文.页面恢复失败 = False
                        断线后结果可能丢失 = True
                        # 重连可能回到尚未结束的战斗，也可能直接回城；
                        # 给前者完整结算时间，后者下轮只在双帧主页确认后放行。
                        开始时间 = time.time()
                        上次断线检查 = time.monotonic()
                        上次处理帧标识 = None
                        continue
                    # 候选只持续一帧时也不能继续使用旧帧判断结算按钮。
                    屏幕图像 = 复核画面
            # 重连后游戏常直接回城，且旧战斗标志可能已在登录流程中清除。
            # 断线遮罩已在上方先行复核。主世界单帧候选仍可能在战斗中短暂
            # 误报，因此只有强制新帧再次确认主世界，才进入回营确认流程。
            已回可接续主世界页 = False
            允许主页复核 = (
                bool(getattr(上下文, "_已确认进入战斗", False))
                or bool(getattr(上下文, "_启动时已有战斗", False))
                or 断线后结果可能丢失
            )
            获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
            if 允许主页复核 and callable(获取识别器):
                try:
                    页面结果 = 获取识别器().识别(屏幕图像, 战斗中=False)
                    已回可接续主世界页 = self._可接续主世界页面可信(页面结果)
                except (AttributeError, TypeError, ValueError):
                    pass
            elif 允许主页复核:
                已回主城, _, _ = self.模板识别.执行匹配(
                    屏幕图像,
                    self.主城图标模板,
                    相似度阈值=self.主城图标复核阈值,
                )
            if 已回可接续主世界页:
                已复核主页, 复核画面, 复核页面 = self._复核主世界候选(
                    上下文, 按钮区域
                )
                if 已复核主页:
                    屏幕图像 = 复核画面
                    来源 = (
                        "断线重连" if 断线后结果可能丢失
                        else "人工或游戏自动回营"
                    )
                    return self._确认无结算回城(
                        上下文, 来源, 结果已记录=结果已记录
                    )
                上下文.置脚本状态(
                    f"主世界候选未通过强制新帧复核（当前={复核页面}）；"
                    "继续等待战斗结算，不进入回营超时流程"
                )
                if 复核画面 is None:
                    上下文.脚本延时(500)
                    continue
                屏幕图像 = 复核画面
            仍在打 = self._画面仍在战斗(上下文, 屏幕图像)
            if not (仍在打 and self._像结算却说在打(上下文, 屏幕图像)):
                像结算从 = None
            elif 像结算从 is None:
                像结算从 = 当前单调时间
            elif 当前单调时间 - 像结算从 >= self.像结算几秒就算打完:
                # rc377：12/23 22:15 对手村庄顶上的白色装饰被当成倒计时，在结算页停了 5 分钟。
                上下文._倒计时不可信, 仍在打 = True, False
                上下文.置脚本状态("结算页和回营按钮已经连着几秒都在，顶上那个不是倒计时；按打完处理")
            if 仍在打:
                if (
                    not 安全观察模式
                    and 当前单调时间 - 上次实时摧毁率复核 >= 12.0
                ):
                    上次实时摧毁率复核 = 当前单调时间
                    self._等待中更新实时摧毁率(上下文, 屏幕图像)
                if not 安全观察模式:
                    self._英雄卡又亮就再放(上下文, 屏幕图像)
                    # 走到这里兵、英雄、法术和技能都已处理完，只剩等结算。
                    self._尝试切换四倍速(屏幕图像)
                上下文.脚本延时(
                    self._安全观察轮询间隔毫秒 if 安全观察模式 else self._战斗等待轮询间隔毫秒
                )
                continue
            # 执行模板匹配
            是否匹配, (x, y), _ = self.模板识别.执行匹配(
                屏幕图像,
                模板路径,
                相似度阈值=self.回营按钮相似度阈值,
            )
            # 主世界国际服的结算页常把“回营”放在左下竖向角色卡片，
            # 旧模板只覆盖中央横向按钮，容易在真实 97%/2 星结算页
            # 低分失配后一直等待。模板未命中时复用页级结算识别器，
            # 只有“结果页结构 + 左下安全卡片”同时确认才授权点击。
            视觉回营点 = None
            if not 是否匹配:
                try:
                    获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
                    if callable(获取识别器):
                        页面识别器 = 获取识别器()
                        页面结果 = 页面识别器.识别(
                            屏幕图像,
                            战斗中=False,
                        )
                        if getattr(页面结果, "页面", "") == "战斗结算":
                            视觉回营点 = 页面识别器.定位结算回营按钮(屏幕图像)
                            if 视觉回营点 is not None:
                                # 实机曾把仍在进行的战斗短暂误判为结算页，
                                # 随即把左下角兵栏当成回营卡片点击。视觉
                                # 回退必须等待新帧再次确认结算结构和按钮。
                                上下文.脚本延时(700)
                                try:
                                    复核画面 = 上下文.op.获取屏幕图像cv(
                                        *按钮区域, 强制刷新=True
                                    )
                                except TypeError:
                                    复核画面 = 上下文.op.获取屏幕图像cv(*按钮区域)
                                复核页面 = 页面识别器.识别(复核画面, 战斗中=False)
                                if getattr(复核页面, "页面", "") != "战斗结算":
                                    上下文.置脚本状态(
                                        "视觉结算仅命中单帧，重新确认后仍在战斗或转场；不点击回营"
                                    )
                                    视觉回营点 = None
                                else:
                                    视觉回营点 = 页面识别器.定位结算回营按钮(
                                        复核画面
                                    )
                                    if 视觉回营点 is not None:
                                        屏幕图像 = 复核画面
                                        是否匹配 = True
                                        x, y = 视觉回营点
                                        上下文.置脚本状态(
                                            f"模板未命中，两帧视觉确认结算页回营按钮：{x},{y}"
                                        )
                except Exception as 异常:
                    上下文.置脚本状态(f"视觉回营按钮复核失败：{异常}")
            if 是否匹配 and (
                视觉回营点 is not None
                or self._结果页按钮可信(上下文, 屏幕图像)
            ):
                # 两帧伪结算可持续数秒；OCR 甚至会从战场 UI 猜出星数。
                # 记录结果及安全点击前必须强制拿第三张新帧，并独立检查
                # 战斗倒计时/红色放弃按钮，不能沿用之前的静态候选截图。
                try:
                    try:
                        最终画面 = 上下文.op.获取屏幕图像cv(
                            *按钮区域, 强制刷新=True
                        )
                    except TypeError:
                        最终画面 = 上下文.op.获取屏幕图像cv(*按钮区域)
                except Exception:
                    上下文.置脚本状态("回营点击前无法获取新画面，跳过本次候选")
                    上下文.脚本延时(500)
                    continue
                if 检测游戏登录状态任务._检测断线弹窗(最终画面)[0]:
                    上下文.置脚本状态(
                        "回营点击前新画面出现断线候选，停止本次结算输入并复核重连"
                    )
                    上次断线检查 = float("-inf")
                    continue
                结算页已复核 = False
                if self._画面仍在战斗(上下文, 最终画面):
                    if not self._复核最终帧结算按钮(
                        上下文,
                        最终画面,
                        (x, y),
                    ):
                        放弃分数, 倒计时分数 = self._战斗HUD分数(
                            上下文, 最终画面
                        )
                        上下文.置脚本状态(
                            "回营候选复核仍有战斗信号"
                            f"（放弃按钮{放弃分数:.2f}/倒计时{倒计时分数:.2f}）；"
                            "最终结算结构或同位置回营按钮未通过复核；"
                            "不记录结果、不点击回营"
                        )
                        上下文.脚本延时(500)
                        continue
                    放弃分数, 倒计时分数 = self._战斗HUD分数(
                        上下文, 最终画面
                    )
                    上下文.置脚本状态(
                        "最终帧的强结算结构与同位置回营按钮通过复核；"
                        f"忽略单项残留战斗信号（放弃按钮{放弃分数:.2f}/"
                        f"倒计时{倒计时分数:.2f}），继续安全结算"
                    )
                    # 下游结果记录必须沿用同一帧的强结算复核结论，
                    # 避免把这个帧上已解释的单项残留HUD重新判为战斗中。
                    结算页已复核 = True
                else:
                    # 常规结算帧也必须在这张最新画面上重新确认结果页结构
                    # 与同位置回营按钮；仅有较早候选帧或 OCR 星数不能
                    # 授权把旧实时摧毁率校正成确定的 100%。
                    结算页已复核 = self._复核最终结算页证据(
                        上下文, 最终画面, (x, y)
                    )
                    if not 结算页已复核:
                        上下文.置脚本状态(
                            "最终结算帧未同时复核结算结构和同位置回营按钮；"
                            "结果按保守 OCR 记录，不执行三星摧毁率校正"
                        )
                屏幕图像 = 最终画面
                if not 是否已点击回营:
                    是否已点击回营 = True
                    if callable(节流设置):
                        节流设置("确认点击")
                    # 这里的画面已经命中回营按钮，优先用同一帧记录结果，
                    # 不要再额外截图把短暂的结果页换成主城画面。
                    self._本场统计已写入 = False
                    结果统计完整 = 结果已记录 or self.记录战斗结果(
                        上下文, 屏幕图像, 结算页已复核
                    )
                    if not 结果统计完整:
                        结果统计完整 = self._结算动画后补记或安全回营(
                            上下文, (x, y), 按钮区域, 结算页已复核
                        )
                    if not 结果统计完整:
                        上下文.置脚本状态(
                            "战斗结果/星数/摧毁率未完整确认，保留结算页并禁止进入下一场",
                            30,
                        )
                        return False
                    结果已记录 = True
                    上下文.置脚本状态("检测到回营按钮，点击返回主界面")
                    # 回营按钮已经由结算模板/页级视觉双重确认。结算页
                    # 普通点击护栏必须阻断输入，避免继续下兵或误触宝石；
                    # 因此回营必须走“已确认安全按钮”专用通道。保留
                    # 普通点击回退仅用于旧版测试上下文，生产上下文一定
                    # 提供该专用方法，并且点击后仍必须复核主世界主页。
                    安全点击 = getattr(上下文, "点击已确认安全按钮", None)
                    if callable(安全点击):
                        点击成功 = 安全点击(x, y)
                    else:
                        点击成功 = 上下文.点击(x, y)
                    if 点击成功 is False:
                        上下文.置脚本状态(
                            "回营按钮输入被拒绝，禁止误判为已回主界面"
                        )
                        return False
                    已回主界面 = self.等待主界面就绪(上下文)
                    if 已回主界面:
                        # 清除本场状态，避免下一场继承旧结算标志。
                        上下文._已确认进入战斗 = False
                        上下文._回营模板连续命中 = 0
                        清理 = getattr(上下文, "清除战斗结算保护状态", None)
                        if callable(清理):
                            清理()
                        else:
                            # 兼容旧版/轻量测试上下文。
                            上下文._战斗结束已确认 = False
                        return True
                    回营确认失败次数 += 1
                    if 回营确认失败次数 >= 2:
                        上下文.置脚本状态(
                            "两次点击回营后仍未确认主世界，停止后续输入"
                        )
                        return False
                    # 可能是结算动画尚未接受首次输入，或页面识别在过渡
                    # 期间误报结算。重新走外层页面和按钮复核，只有再次
                    # 确认回营按钮才允许第二次点击；不盲点旧坐标。
                    是否已点击回营 = False
                    上次处理帧标识 = None
                    上下文.置脚本状态(
                        "首次回营点击后未确认主世界，重新识别结算页和回营按钮"
                    )
                    continue

            # 已点击回营并记录战果后，游戏可能自动进入大本营升级剧情引导
            # （HUD 隐藏、橙色箭头、对话、过场、升级完成面板）。页面识别为
            # 未知时，只有剧情引导识别给出两帧一致的安全推进点才点击。
            if 结果已记录:
                推进剧情 = getattr(上下文, "推进剧情引导", None)
                if callable(推进剧情):
                    try:
                        已推进 = 推进剧情() is True
                    except Exception as 异常:
                        已推进 = False
                        上下文.置脚本状态(f"剧情引导识别异常，保持安全等待：{异常}")
                    if 已推进:
                        上次处理帧标识 = None
                        上下文.脚本延时(600)
                        continue

            # 间隔检测
            上下文.脚本延时(
                self._安全观察轮询间隔毫秒 if 安全观察模式 else self._战斗等待轮询间隔毫秒
            )
        finally:
            if callable(节流设置):
                节流设置(原节流场景)

        上下文.置脚本状态(
            "等待战斗真实结算及回营超过6分钟，且当前运行上下文没有可用的停止控制；"
            "保留画面并安全退出"
        )
        return False

    def _定位红色放弃按钮(self, 上下文, 屏幕图像) -> tuple[int, int] | None:
        """仅在页面确认战斗时定位左下角红色放弃按钮。"""
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2:
            return None
        try:
            获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
            if not callable(获取识别器):
                return None
            页面结果 = 获取识别器().识别(屏幕图像, 战斗中=True)
            if getattr(页面结果, "页面", "") != "战斗中":
                return None
            高, 宽 = 屏幕图像.shape[:2]
            左 = 0
            右 = max(1, int(宽 * 0.22))
            上 = int(高 * 0.67)
            区域 = 屏幕图像[上:, 左:右]
            if 区域.size == 0:
                return None
            hsv = cv2.cvtColor(区域, cv2.COLOR_BGR2HSV)
            色相 = hsv[:, :, 0]
            掩码 = (
                ((色相 <= 12) | (色相 >= 170))
                & (hsv[:, :, 1] >= 90)
                & (hsv[:, :, 2] >= 80)
            ).astype(np.uint8)
            掩码 = cv2.morphologyEx(
                掩码,
                cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)),
            )
            _, _, 统计, _ = cv2.connectedComponentsWithStats(掩码, 8)
            for x, y, 方框宽, 方框高, 面积 in 统计[1:]:
                if not (
                    面积 >= max(600, int(宽 * 高 * 0.005))
                    and 方框宽 >= max(55, int(区域.shape[1] * 0.28))
                    and 方框高 >= max(20, int(高 * 0.03))
                    and 方框宽 / max(1, 方框高) >= 1.5
                    and x <= max(40, int(区域.shape[1] * 0.25))
                    and y <= int(区域.shape[0] * 0.75)
                ):
                    continue
                scale_x = 800 / max(1, 宽)
                scale_y = 600 / max(1, 高)
                return (
                    int((x + 方框宽 / 2) * scale_x),
                    int((上 + y + 方框高 / 2) * scale_y),
                )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None
        return None

    @staticmethod
    def _停在宝箱页就敲开(上下文, 屏幕图像) -> bool:
        """停在敲宝箱页就敲（打赢送的，不花钱）。返回 True＝是宝箱页、敲过了。"""
        if 奖励宝箱.识别宝箱页(屏幕图像) is None:
            return False
        奖励宝箱.开启奖励宝箱(上下文)
        return True

    def 等待主界面就绪(self, 上下文) -> bool:
        """点击回营后连续确认新版主世界页面，防止在未知遮罩下继续任务。"""
        模板路径 = self.主城图标模板
        开始时间 = time.time()
        主世界连续确认次数 = 0
        页级识别器可用 = callable(getattr(上下文, "_获取点击页面识别器", None))
        开过几个宝箱, 地图回过 = 0, False
        上次未确认页面 = None
        上次未确认日志时间 = 0.0
        进入时开箱时间 = float(getattr(上下文, "_战后宝箱已开回主页时间", 0.0) or 0.0)
        切过 = False
        while time.time() - 开始时间 < 30:
            if not 切过 and 上次未确认页面 == "战斗结算" and time.time() - 开始时间 >= self.回营没反应秒:
                切过 = True
                切换 = getattr(上下文, "切出去再切回来", None)
                if callable(切换):
                    上下文.置脚本状态("点了「回营」很久没反应，画面还停在结算页；切出去再切回来，让游戏重新连上")
                    if 切换():
                        开始时间 = time.time()
                        上次未确认页面 = None
            屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            最新开箱时间 = float(getattr(上下文, "_战后宝箱已开回主页时间", 0.0) or 0.0)
            if 最新开箱时间 > 进入时开箱时间:
                进入时开箱时间 = 最新开箱时间
                主世界连续确认次数 = 0
                上次未确认页面 = None
                开始时间 = time.time()
            # 遮罩下的村庄仍露出资源栏和进攻入口。主页确认必须先排除
            # 顶层断线弹窗，不能把背景村庄当成可继续操作的当前页面。
            if 检测游戏登录状态任务._检测断线弹窗(屏幕图像)[0]:
                主世界连续确认次数 = 0
                上次未确认页面 = None
                上下文.置脚本状态("回营主页复核发现断线弹窗；等待重连后重新确认")
                上下文.脚本延时(500)
                continue
            # 部落战打完点「回营」回的是战争地图，再从地图回主页（rc366，默认关）。
            if getattr(上下文, "_本场为部落战", False) is True and not 地图回过:
                from 任务流程.日常 import 面板工具
                from 模块.检测.页面识别器 import 页面识别器

                if 页面识别器._部落战地图分数(屏幕图像) >= 0.85:
                    地图回过 = True
                    面板工具.从战争地图回主页(上下文, 在地图=True)
                    开始时间 = time.time()
                    continue
            # 实机 rc135：胜利之星集满后，点回营直接进入敲宝箱页面，页面识别为
            # “未知”，30 秒后进入安全待命。识别到宝箱页就按用户规则敲开它。
            # rc402：12/27 00:33 连着掉两个，只敲了第一个，第二个停在那里 67 分钟。
            if 开过几个宝箱 < 奖励宝箱.一场最多几个 and self._停在宝箱页就敲开(上下文, 屏幕图像):
                开过几个宝箱 += 1
                主世界连续确认次数 = 0
                上次未确认页面 = None
                开始时间 = time.time()
                continue
            # 实机缩放后“家乡进攻图标”模板可能只有 0.57 左右，但
            # 页面识别器同时确认了主世界资源栏和主世界入口。优先使用
            # 这个页级结果，避免已经回营却因单个模板阈值过高而停止。
            # 页级识别器可用时绝不能再回退到底层“家乡进攻图标”模板：
            # 断线弹窗、升级确认层或结算遮罩可能露出底层图标，模板命中
            # 不代表当前真的可以点击主世界入口。
            try:
                获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
                if callable(获取识别器):
                    页面结果 = 获取识别器().识别(屏幕图像, 战斗中=False)
                    if self._可接续主世界页面可信(页面结果):
                        上次未确认页面 = getattr(页面结果, "页面", "主世界主页")
                        主世界连续确认次数 += 1
                        if 主世界连续确认次数 >= 2:
                            上下文._主世界战斗模式选择页 = (
                                页面结果.页面 == "主世界战斗模式选择"
                            )
                            上下文._回营确认时刻 = time.monotonic()
                            上下文.置脚本状态(
                                f"页面识别连续确认已回到主世界（置信度 {页面结果.可信度:.2f}）"
                            )
                            return True
                    else:
                        主世界连续确认次数 = 0
                        当前页面 = getattr(页面结果, "页面", "未知")
                        if 当前页面 != "主世界主页":
                            当前单调时间 = time.monotonic()
                            if (
                                当前页面 != 上次未确认页面
                                or 当前单调时间 - 上次未确认日志时间 >= 5.0
                            ):
                                上下文.置脚本状态(
                                    f"回营后尚未确认主世界（当前={当前页面}），禁止进入下一场"
                                )
                                上次未确认页面 = 当前页面
                                上次未确认日志时间 = 当前单调时间
                    上下文.脚本延时(500)
                    最新开箱时间 = float(getattr(上下文, "_战后宝箱已开回主页时间", 0.0) or 0.0)
                    if 最新开箱时间 > 进入时开箱时间:
                        进入时开箱时间 = 最新开箱时间
                        主世界连续确认次数 = 0
                        上次未确认页面 = None
                        开始时间 = time.time()
                    continue
            except (AttributeError, TypeError, ValueError):
                # 页级识别器在真实运行中已绑定时，识别异常也不能用底层
                # 图标模板冒险通过；继续重试直到超时并保留当前画面。
                if 页级识别器可用:
                    上下文.脚本延时(500)
                    continue
            是否匹配, _, _ = self.模板识别.执行匹配(屏幕图像, 模板路径, 相似度阈值=self.回营后主城确认阈值)
            if 是否匹配:
                上下文.置脚本状态("已确认回到主界面，可进入下一场")
                return True
            上下文.脚本延时(500)
        上下文.置脚本状态("回营按钮已点击，但30秒内未确认主界面")
        return False

    @staticmethod
    def 从OCR文本判断战斗结果(OCR文本: str) -> str:
        """从结果页 OCR 文本判断胜负；识别不到时返回未知，不猜测。"""
        文本 = str(OCR文本 or "")
        if any(词 in 文本 for 词 in ("胜利", "勝利", "获胜", "獲勝", "胜出", "勝出")):
            return "胜利"
        if any(词 in 文本 for 词 in ("失败", "失敗", "战败", "戰敗")):
            return "失败"
        # 测试服/繁体结算横幅的首字经常被背景吞掉。真实截图中
        # “戰敗”会被 RapidOCR 识别成“败”或“氧败”；结果页局部
        # OCR 也可能只保留“胜”。这些单字只在结果页调用链中使用，
        # 不能再因为漏掉首字而把明确结果写成“未知”。
        if any(字 in 文本 for 字 in ("败", "敗")):
            return "失败"
        if any(字 in 文本 for 字 in ("胜", "勝")):
            return "胜利"
        return "未知"

    def 识别结果页横幅文本(self, 屏幕图像) -> str:
        """对结算横幅做一次局部 OCR，补足整屏 OCR 漏字。"""
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2:
            return ""
        try:
            高, 宽 = 屏幕图像.shape[:2]
            if 高 <= 0 or 宽 <= 0:
                return ""
            # 逻辑画布为 800x600 时，战败/胜利横幅位于 x=144..656、
            # y=96..288；使用比例坐标兼容自适应分辨率。
            左 = int(宽 * 0.18)
            右 = int(宽 * 0.82)
            上 = int(高 * 0.16)
            下 = int(高 * 0.48)
            if 右 <= 左 or 下 <= 上:
                return ""
            横幅 = 屏幕图像[上:下, 左:右]
            # 结算横幅的金色丝带会把原色 OCR 的文字吞掉，尤其是
            # 繁体“戰敗/勝利”。实机截图中灰度化后反而能稳定保留
            # 文字轮廓，因此保留原图结果，同时补跑一次灰度图；只在
            # 两者都没有文字时才使用放大灰度图，避免每次结果页都
            # 额外创建多套大图和 ONNX 缓冲。
            待识别图像列表 = [横幅]
            if getattr(横幅, "ndim", 0) == 3:
                待识别图像列表.append(cv2.cvtColor(横幅, cv2.COLOR_BGR2GRAY))
                # 横幅较大时，整块灰度 OCR 容易被战利品数字抢占；
                # 再取中间的结果词区域，专门覆盖“戰敗/勝利”所在位置。
                词区 = 屏幕图像[
                    int(高 * 0.20):int(高 * 0.42),
                    int(宽 * 0.30):int(宽 * 0.70),
                ]
                if getattr(词区, "size", 0):
                    待识别图像列表.append(
                        cv2.cvtColor(词区, cv2.COLOR_BGR2GRAY)
                    )
            文本列表 = []
            for 待识别图像 in 待识别图像列表:
                OCR结果, _ = self.ocr引擎(待识别图像, use_cls=False)
                文本 = "".join(
                    str(项[1]) for 项 in (OCR结果 or []) if len(项) > 1
                )
                if 文本:
                    文本列表.append(文本)
            return "".join(文本列表)
        except Exception:
            # 结果统计不能因为补充 OCR 失败而阻塞回营；整屏 OCR
            # 或实时摧毁率仍然会保留。
            记录当前异常()
            return ""

    def 识别结算帧(self, 屏幕图像):
        """识别一帧结算画面的 OCR、结果文字和摧毁率。"""
        OCR结果, _ = self.ocr引擎(屏幕图像)
        文本 = "".join(str(项[1]) for 项 in (OCR结果 or []) if len(项) > 1)
        结果 = self.从OCR文本判断战斗结果(文本)
        if 结果 == "未知":
            横幅文本 = self.识别结果页横幅文本(屏幕图像)
            if 横幅文本:
                文本 += 横幅文本
                结果 = self.从OCR文本判断战斗结果(文本)
        if self._像部落战结算(文本) and isinstance(屏幕图像, np.ndarray) and 屏幕图像.shape[:2] == (600, 800):
            return OCR结果, 文本, 结果, self._部落战摧毁率(屏幕图像)
        摧毁率 = self.从OCR结果提取摧毁率(
            OCR结果, 文本, 最大摧毁率=self._结算摧毁率上限()
        )
        if 摧毁率 is None and "率" in 文本 and isinstance(屏幕图像, np.ndarray) and 屏幕图像.shape[:2] == (600, 800):
            # 右上角资源数字和“摧毁率：90%”同高，有时粘成“推毁率2137445290%”（2026-12-12
            # 23:22 实机：真实 90% 被记成打完前看到的 86%）。只留中间上半截再读一次，
            # 下面的“100% 奖励”也要排除。
            中间 = np.zeros_like(屏幕图像)
            中间[:235, 180:620] = 屏幕图像[:235, 180:620]
            中间结果, _ = self.ocr引擎(中间)
            摧毁率 = self.从OCR结果提取摧毁率(
                中间结果, "".join(str(项[1]) for 项 in (中间结果 or []) if len(项) > 1),
                最大摧毁率=self._结算摧毁率上限(),
            )
        return OCR结果, 文本, 结果, 摧毁率

    @staticmethod
    def _像部落战结算(文本: str) -> bool:
        return any(词 in 文本 for 词 in ("战争地图", "戰爭地圖", "对战胜利奖励", "對戰勝利獎勵"))

    def _部落战摧毁率(self, 屏幕图像) -> int | None:
        """部落战结算页：摧毁率是中间那颗星上的小绿字，整页识字读不到，放大这一块再读。

        右边那张纸上的「100%对战胜利奖励」不是摧毁率，12/23 19:10 主号就被它搅成 0%，所以整页的百分数一律不用。
        """
        for 倍 in (2, 3):
            块 = cv2.resize(屏幕图像[80:150, 340:460], None, fx=倍, fy=倍, interpolation=cv2.INTER_CUBIC)
            项们 = self.ocr引擎(块)[0] or []
            值 = self.从OCR文本提取摧毁率(" ".join(str(项[1]) for 项 in 项们 if len(项) > 1))
            if 值 is not None:
                return 值
        return None

    # 夜世界两阶段战斗的结算页把两阶段摧毁率相加，最高显示 200%
    # （rc162 19:56 现场“摧毀率：200%”+三颗银星）。主世界最高 100%，
    # 不放宽，避免把资源数字粘连误读成 1xx%。
    两阶段摧毁率上限 = 200

    def _结算摧毁率上限(self) -> int:
        return int(getattr(self, "_本次结算摧毁率上限", 100) or 100)

    def _两阶段结算已验证(self, 结算摧毁率) -> bool:
        """仅夜世界（上限 200）且结算摧毁率已按该上限解析为 101~200 时为真。"""
        上限 = self._结算摧毁率上限()
        try:
            值 = int(结算摧毁率)
        except (TypeError, ValueError):
            return False
        return 上限 > 100 and 100 < 值 <= 上限

    @staticmethod
    def 从OCR文本提取摧毁率(OCR文本: str, 最大摧毁率: int = 100):
        """提取带百分号的摧毁率；没有识别到时返回 None。

        ``最大摧毁率`` 为 200 时（夜世界两阶段结算）接受 101~200%。
        """
        文本 = (
            str(OCR文本 or "")
            .replace("％", "%")
            .replace("摧毀", "摧毁")
            .replace("推毀", "摧毁")
            .replace("推毁", "摧毁")
            .replace("破壞率", "摧毁率")
            .replace("破坏率", "摧毁率")
        )
        if int(最大摧毁率 or 100) > 100:
            百分比列表 = [
                int(值)
                for 值 in re.findall(r"(?<!\d)(200|1\d\d|[1-9]?\d)\s*%", 文本)
                if int(值) <= int(最大摧毁率)
            ]
        else:
            百分比列表 = [int(值) for 值 in re.findall(r"(?<!\d)(100|[1-9]?\d)\s*%", 文本)]
        return 百分比列表[0] if 百分比列表 else None

    @staticmethod
    def 从OCR结果提取摧毁率(OCR结果, OCR文本: str = "", 最大摧毁率: int = 100):
        """兼容 OCR 把“摧毁率”和数字/百分号拆成多个识别框的情况。"""
        文本 = (
            str(OCR文本 or "")
            .replace("％", "%")
            .replace("摧毀", "摧毁")
            .replace("推毀", "摧毁")
            .replace("推毁", "摧毁")
            .replace("破壞率", "摧毁率")
            .replace("破坏率", "摧毁率")
        )
        直接值 = 等待战斗结束并回营任务.从OCR文本提取摧毁率(文本, 最大摧毁率)
        if 直接值 is not None:
            return 直接值

        项目 = []
        for 项 in OCR结果 or []:
            if len(项) < 2:
                continue
            框, 内容 = 项[0], str(项[1]).replace("％", "%")
            try:
                中心x = sum(float(点[0]) for 点 in 框) / len(框)
                中心y = sum(float(点[1]) for 点 in 框) / len(框)
            except Exception:
                记录当前异常()
                中心x, 中心y = 0.0, 0.0
            项目.append((中心x, 中心y, 内容))

        # 先处理“摧毁率 67”或“摧毁率67%”同框的情况。
        for _, _, 内容 in 项目:
            if any(词 in 内容 for 词 in ("摧毁", "摧毀", "推毁", "推毀", "破坏", "破壞")):
                匹配 = re.search(r"摧毁[^0-9]{0,8}(100|[1-9]?\d)", 内容)
                if 匹配:
                    return int(匹配.group(1))
        # 实机 100% 结算页曾读成“毁率31000000100%”：标签被截断且百分数
        # 与资源数字粘连。只接受以 100% 结尾的粘连串，其他长度无法可靠切分。
        for _, _, 内容 in 项目:
            if "毁率" in 内容 or "毀率" in 内容:
                粘连 = re.search(r"毁率\D{0,4}(\d{4,})\s*%", 内容.replace("毀", "毁"))
                if 粘连 and 粘连.group(1).endswith("100"):
                    return 100

        # 再找“摧毁率”标签附近的 0-100 数字，避免把顶部资源数字当结果。
        标签 = [
            (x, y)
            for x, y, 内容 in 项目
            if any(词 in 内容 for 词 in ("摧毁", "摧毀", "推毁", "推毀", "破坏", "破壞", "毁率", "毀率"))
        ]
        if 标签:
            标签x, 标签y = 标签[0]
            候选 = []
            for x, y, 内容 in 项目:
                if abs(y - 标签y) > 70:
                    continue
                上限 = int(最大摧毁率 or 100)
                数字模式 = (
                    r"(?<!\d)(200|1\d\d|[1-9]?\d)(?!\d)"
                    if 上限 > 100
                    else r"(?<!\d)(100|[1-9]?\d)(?!\d)"
                )
                数字文本 = re.findall(数字模式, 内容)
                for 数字 in 数字文本:
                    值 = int(数字)
                    if 0 <= 值 <= 上限:
                        候选.append((abs(x - 标签x) + abs(y - 标签y) * 1.5, 值))
            if 候选:
                return min(候选, key=lambda 项: 项[0])[1]
        return None

    @staticmethod
    def _统计三角星颜色(屏幕图像, *, 检测银星: bool = False) -> tuple[int, int]:
        """在结算页三角星位统计金色亮星数与夜世界第二阶段银星数。"""
        if 屏幕图像 is None or getattr(屏幕图像, "ndim", 0) != 3:
            return 0, 0
        高, 宽 = 屏幕图像.shape[:2]
        if 高 <= 0 or 宽 <= 0:
            return 0, 0
        hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
        三角星中心 = (
            (宽 * 0.388, 高 * 0.300),
            (宽 * 0.500, 高 * 0.240),
            (宽 * 0.612, 高 * 0.300),
        )
        金色掩码 = (
            (hsv[:, :, 0] >= 5)
            & (hsv[:, :, 0] <= 40)
            & (hsv[:, :, 1] >= 80)
            & (hsv[:, :, 2] >= 100)
        )
        银色掩码 = (
            (hsv[:, :, 1] <= 120)
            & (hsv[:, :, 2] >= 185)
        ) if 检测银星 else None
        亮星数 = 0
        银星数 = 0
        取样半径 = max(14, round(min(宽, 高) * 0.055))
        for 中心x, 中心y in 三角星中心:
            x = round(中心x)
            y = round(中心y)
            x1 = max(0, x - 取样半径)
            x2 = min(宽, x + 取样半径 + 1)
            y1 = max(0, y - 取样半径)
            y2 = min(高, y + 取样半径 + 1)
            区域面积 = max(1, (x2 - x1) * (y2 - y1))
            if int(np.count_nonzero(金色掩码[y1:y2, x1:x2])) / 区域面积 >= 0.18:
                亮星数 += 1
            elif (
                检测银星
                and 银色掩码 is not None
                and int(np.count_nonzero(银色掩码[y1:y2, x1:x2])) / 区域面积 >= 0.25
            ):
                银星数 += 1
        return 亮星数, 银星数

    @classmethod
    def 检测两阶段银星证据(cls, 屏幕图像) -> bool:
        """检测结算页三角星位是否存在夜世界第二阶段银星特征。"""
        _, 银星数 = cls._统计三角星颜色(屏幕图像, 检测银星=True)
        return 银星数 > 0

    @staticmethod
    def 识别星数(屏幕图像, OCR文本: str, 允许两阶段银星: bool = False):
        """优先从 OCR 读取星数，再按固定结果页星形几何检测。"""
        文本 = str(OCR文本 or "")
        匹配 = re.search(r"([0-3])\s*星", 文本)
        if 匹配:
            return int(匹配.group(1))
        # 战败的结果语义本身就确定为 0 星；先返回，避免把金色结算
        # 横幅或资源图标误当成星形区域。
        if any(词 in 文本 for 词 in ("失败", "失敗", "战败", "戰敗", "败", "敗")):
            return 0
        有结果语义 = any(
            词 in 文本
            for 词 in ("胜利", "勝利", "获胜", "獲勝", "胜出", "勝出", "胜", "勝")
        )
        # 夜世界两阶段结算（摧毁率 101~200%）不显示胜负文字，第二阶段
        # 取得的星以银色星显示（rc162 19:56 现场 200% + 三颗银星）。只有
        # 结算文本已读到超过 100% 的摧毁率时才计入银星，主世界白色文字/
        # 高光不会因此被当成星。调用方必须已按夜世界 200% 上限验证过
        # 结算摧毁率（允许两阶段银星=True）；主世界原文 OCR 误读 1xx%
        # 时不得启用银星。
        两阶段 = 允许两阶段银星 and any(
            100 < int(值) <= 200
            for 值 in re.findall(r"(?<!\d)(200|1\d\d)\s*%", 文本.replace("％", "%"))
        )
        if 屏幕图像 is None or getattr(屏幕图像, "ndim", 0) != 3:
            return None

        高, 宽 = 屏幕图像.shape[:2]
        if 高 <= 0 or 宽 <= 0:
            return None

        # CoC 结果页的三颗星不是一条水平线，而是“左下、中央上、
        # 右下”的三角排布。相对位置和大小在不同分辨率下保持稳定；
        # 只检测每个星形内部相对周边的亮度差，不再把整条金色横幅
        # 当作连通块计数。
        灰度 = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2GRAY)

        # 测试服/夜世界的结果页可能只有“摧毁率 + 星形图标”，不显示
        # “胜利/战败”文字。该布局的三颗星按“左下、中央上、右下”
        # 排列，亮星为高饱和金色，空星为低饱和灰色。先用颜色在三角
        # 布局中计数；没有强证据时仍返回 None，禁止猜测结果。
        亮星数, 银星数 = 等待战斗结束并回营任务._统计三角星颜色(
            屏幕图像, 检测银星=两阶段
        )
        if 两阶段 and not 有结果语义 and 亮星数 + 银星数 > 0:
            # 两阶段结算的星形位置与单阶段一致；银星与金星合计即本次
            # 结算页显示的两阶段星数（0~3），不再继续走金色亮度差逻辑。
            return 亮星数 + 银星数
        if not 有结果语义:
            # 一星以上是 CoC 的确定胜利证据；没有亮星时不猜战败，
            # 由结果文字或调用方明确的战败状态处理。夜世界测试服的
            # 结算横幅有时完全没有“战败”文字，但会稳定显示“摧毁率
            # xx%”和三颗全部熄灭的星；在已确认的结果页中，这组证据
            # 足以记录 0 星，不能把真实结算页留成未知而卡住回营。
            if 亮星数 > 0:
                return 亮星数
            if (
                any(
                    词 in 文本
                    for 词 in (
                        "摧毁率", "摧毀率", "推毁率", "推毀率",
                        "破坏率", "破壞率", "毁率", "毀率",
                    )
                )
                and re.search(
                    r"(?<!\d)(100|[1-9]?\d)\s*%",
                    文本.replace("％", "%"),
                )
            ):
                return 0
            return None
        半径 = min(宽 * 0.07, 高 * 0.095)

        def 星形掩码(中心x, 中心y, 半径值, 比例):
            点列表 = []
            for 索引 in range(10):
                角度 = -np.pi / 2 + 索引 * np.pi / 5
                当前半径 = 半径值 * 比例 * (1.0 if 索引 % 2 == 0 else 0.42)
                点列表.append(
                    (
                        round(中心x + 当前半径 * np.cos(角度)),
                        round(中心y + 当前半径 * np.sin(角度)),
                    )
                )
            掩码 = np.zeros((高, 宽), dtype=np.uint8)
            cv2.fillPoly(掩码, [np.asarray(点列表, dtype=np.int32)], 255)
            return 掩码.astype(bool)

        星形中心 = (
            (宽 * 0.381, 高 * 0.220),
            (宽 * 0.506, 高 * 0.125),
            (宽 * 0.625, 高 * 0.225),
        )
        已点亮 = 0
        for 中心x, 中心y in 星形中心:
            内部 = 星形掩码(中心x, 中心y, 半径, 0.62)
            外环 = (
                星形掩码(中心x, 中心y, 半径 * 1.45, 1.0)
                & ~星形掩码(中心x, 中心y, 半径, 1.05)
            )
            if not np.any(内部) or not np.any(外环):
                continue
            亮度差 = float(灰度[内部].mean() - 灰度[外环].mean())
            # 结果动画可能整体变白，故阈值不能写成绝对亮度；
            # 实机过渡结算样本中，点亮星约 6~8 以上，空星约 0~1。
            if 亮度差 >= 5.0:
                已点亮 += 1
        return 已点亮 if 已点亮 else (亮星数 if 亮星数 > 0 else None)

    @staticmethod
    def 校正星数(结果: str, 星数, 摧毁率):
        """按 CoC 结果语义校正星数，过滤结果页视觉误报。"""
        try:
            最终摧毁率 = float(摧毁率)
        except (TypeError, ValueError, OverflowError):
            最终摧毁率 = None
        if 最终摧毁率 is not None and 最终摧毁率 >= 50:
            try:
                原始星数 = int(星数)
            except (TypeError, ValueError, OverflowError):
                原始星数 = 0
            if 结果 == "失败":
                # 50% 摧毁本身确定至少一星；战败文字不能推翻该规则。
                return min(2, max(1, 原始星数))
            if 原始星数 <= 0:
                return 1
        # “战败”表示本场没有取得战斗之星；不能让结算横幅的
        # 金色连通区域把它误识别成 1~3 星。
        if 结果 == "失败":
            return 0
        # 胜利且低于 50% 时，只可能是摧毁了大本营，确定为 1 星。
        if 结果 == "胜利" and 摧毁率 is not None and 摧毁率 < 50:
            return 1
        if 结果 == "胜利" and 摧毁率 == 100:
            return 3
        if 星数 == 3 and (
            结果 == "胜利" and 摧毁率 is not None and 摧毁率 < 100
        ):
            return None
        return 星数

    @staticmethod
    def 星数校正说明(结果: str, 原始星数, 星数, 摧毁率):
        """返回本次星数校正的可解释日志；无需校正时返回空值。"""
        if 原始星数 == 星数:
            return None
        if (
            摧毁率 is not None
            and 摧毁率 >= 50
            and (原始星数 is None or 原始星数 < 1)
            and 星数 >= 1
        ):
            return "结算摧毁率达到50%，按游戏规则校正为至少1星"
        if 结果 == "失败":
            return "结算结果为战败，已按规则校正为0星"
        if 结果 == "胜利" and 摧毁率 is not None and 摧毁率 < 50:
            return "胜利但摧毁率低于50%，已按大本营被摧毁校正为1星"
        if 结果 == "胜利" and 摧毁率 == 100 and 星数 == 3:
            # 100% 摧毁在 CoC 规则上必然是三星。结果页动画、主题色
            # 或 OCR 偶尔会把亮星读成 1/2 星；这是安全的规则校正，
            # 不应再被记录成“星数与摧毁率矛盾”。
            return "最终摧毁率100%，按规则确认3星，已覆盖结果页星形误识别"
        return "结果页星数与摧毁率矛盾，已标记星数待复核"

    @staticmethod
    def 合并本场摧毁率(结算摧毁率, 实时摧毁率):
        """以最终结算页为准；仅在其缺失时回退到战斗中实时进度。

        实时 OCR 是进行中的估计值，可能误读数字，也可能来自较早帧；
        它不能覆盖游戏最终结算页的有效读数。
        """
        def 有效值(值):
            try:
                值 = int(值)
            except (TypeError, ValueError):
                return None
            return 值 if 0 <= 值 <= 200 else None

        结算值 = 有效值(结算摧毁率)
        实时值 = 有效值(实时摧毁率)
        # 「69%」有时只读到「9%」（2026-12-13 09:12，2 星 69% 被记成 1 星 9%）。摧毁率
        # 只涨不跌，所以战斗中已到 68% 时，补上漏读的首位：不小于 68、末位是 9 的 69。
        if 结算值 is not None and 实时值 is not None and 1 <= 结算值 <= 9 and 10 <= 实时值 <= 99:
            补回 = 实时值 + (结算值 - 实时值) % 10
            return 补回 if 补回 <= 99 else 结算值
        return 结算值 if 结算值 is not None else 实时值

    @staticmethod
    def 折算夜世界双阶段星数(星数, 摧毁率, *, 有银星证据: bool = False):
        """夜世界 2.0 两阶段结算将单阶段 0~3 银星折算为总星数 3~6★。

        为防止 OCR 把 ``：45%`` 误读成 ``145%`` 导致单阶段 1~3★ 被放大成
        4~6★，只有满足以下条件之一才执行 ``3 + 星数`` 折算：
        - 摧毁率正好为 200；
        - 摧毁率 > 100 且存在第二阶段银星证据（``有银星证据=True``）。

        若调用方已直接传入 4~6★ 则原样保留（上限 6★），避免重复 +3。
        """
        if 星数 is None or 摧毁率 is None:
            return 星数
        try:
            星 = int(星数)
            摧 = int(摧毁率)
        except (TypeError, ValueError):
            return 星数
        if 摧 > 100:
            if 0 <= 星 <= 3:
                if 摧 == 200 or 有银星证据:
                    return min(6, 3 + 星)
                return 星
            return min(6, max(0, 星))
        return 星

    @staticmethod
    def 校正三星摧毁率(
        结果: str, 星数, 摧毁率, *, 结算页已复核: bool = False
    ):
        """只在最终帧结算结构和回营按钮均复核后使用三星规则校正。"""
        # 只有同一帧的结算结构和回营按钮均通过独立复核后，才允许
        # 用三星规则覆盖结算 OCR 与实时进度之间的冲突。三颗星意味着
        # 完全摧毁，能修复新版结算页漏读 100% 后回退到旧实时值的问题。
        if 结算页已复核 and 结果 == "胜利" and 星数 == 3:
            try:
                if 摧毁率 is not None and int(摧毁率) >= 100:
                    # 夜世界两阶段结算 200% 已高于单阶段满值，不能压回 100。
                    return 摧毁率
            except (TypeError, ValueError):
                pass
            return 100
        return 摧毁率

    跳数字最多补看 = 5
    跳数字间隔毫秒 = 600

    def _等摧毁率跳完(self, 上下文, 首帧, 实时摧毁率):
        """结算页的摧毁率从 0% 往上跳，星星也是一颗颗亮。摧毁率只涨不跌，读到的比打的时候
        还低，就是还在跳（2026-12-23 09:31，打到 54% 的一场记成了 12%）：等连着两次读到
        一样的再算数。一直没停下来，就用打的时候看到的。"""
        画面, 文本, 结果, 星数, 摧毁率 = 首帧
        上次 = 摧毁率
        for _ in range(int(self.跳数字最多补看)):
            上下文.脚本延时(int(self.跳数字间隔毫秒))
            try:
                try:
                    新画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    新画面 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                if not isinstance(新画面, np.ndarray) or not 新画面.size:
                    continue
                _, 新文本, 新结果, 新摧毁率 = self.识别结算帧(新画面)
            except Exception:
                记录当前异常()
                continue
            if 新摧毁率 is None or 新摧毁率 < 上次:
                continue  # 这张没读好，再看一张
            新星数 = self.识别星数(
                新画面, 新文本, 允许两阶段银星=self._两阶段结算已验证(新摧毁率)
            )
            画面, 文本 = 新画面, 新文本
            结果 = 新结果 if 新结果 != "未知" else 结果
            星数 = 新星数 if 新星数 is not None else 星数
            if 新摧毁率 == 上次:
                if 新摧毁率 != 摧毁率:
                    上下文.置脚本状态(
                        f"结算页的摧毁率还在往上跳，等它停下来再记：{摧毁率}% → {新摧毁率}%"
                    )
                return 画面, 文本, 结果, 星数, 新摧毁率
            上次 = 新摧毁率
        return 画面, 文本, 结果, 星数, max(上次, 实时摧毁率)

    def 记录战斗结果(
        self, 上下文, 屏幕图像=None, 结算页已复核=False, 战斗世界="主世界"
    ) -> bool:
        """强制记录每场战斗的胜负、星数和摧毁率。

        返回值表示三项统计是否都已确认。未确认时仍保存诊断和截图，
        但调用方必须阻止回营后的下一场，避免把“待识别”伪装成完整结果。
        只有同一结算帧已通过结算结构和回营按钮复核时，才可忽略残留战斗HUD。
        """
        self._本次结算摧毁率上限 = (
            self.两阶段摧毁率上限
            if str(战斗世界 or "").strip() in {"夜世界", "建筑大师", "Builder Base"}
            else 100
        )
        try:
            if 屏幕图像 is None:
                屏幕图像 = getattr(上下文, "_战斗结束截图", None)
            if 屏幕图像 is None:
                屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            if self._画面仍在战斗(上下文, 屏幕图像) and not 结算页已复核:
                上下文.置脚本状态("战斗画面仍有放弃按钮或倒计时，拒绝记录伪结算结果")
                return False
            战斗时间线.记(上下文, "记事件", "结束")
            OCR结果, 文本, 结果, 摧毁率 = self.识别结算帧(屏幕图像)
            星数 = self.识别星数(
                屏幕图像, 文本, 允许两阶段银星=self._两阶段结算已验证(摧毁率)
            )
            if 结果 == "未知" or 星数 is None or 摧毁率 is None:
                # 结果横幅可能先于星星/百分比稳定。任一关键字段缺失时
                # 都补拍一次，避免“胜利”已识别但星数未稳就直接安全停机。
                上下文.置脚本状态("结算关键字段未完整，等待后补拍复核结果页")
                延时 = getattr(上下文, "脚本延时", None)
                if callable(延时):
                    延时(800)
                try:
                    try:
                        新屏幕图像 = 上下文.op.获取屏幕图像cv(
                            0, 0, 800, 600, 强制刷新=True
                        )
                    except TypeError:
                        新屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                except Exception:
                    # 重新抓帧失败不能阻断已经确认的回营流程；保留
                    # 首帧的摧毁率/实时值，下一场再继续采集。
                    记录当前异常()
                    新屏幕图像 = None
                if isinstance(新屏幕图像, np.ndarray) and 新屏幕图像.size:
                    新OCR结果, 新文本, 新结果, 新摧毁率 = self.识别结算帧(
                        新屏幕图像
                    )
                    新星数 = self.识别星数(
                        新屏幕图像, 新文本,
                        允许两阶段银星=self._两阶段结算已验证(新摧毁率),
                    )
                    信息已补齐 = False
                    if 结果 == "未知" and 新结果 != "未知":
                        结果 = 新结果
                        信息已补齐 = True
                    if 星数 is None and 新星数 is not None:
                        星数 = 新星数
                        信息已补齐 = True
                    if 摧毁率 is None and 新摧毁率 is not None:
                        摧毁率 = 新摧毁率
                        信息已补齐 = True
                    elif (
                        新摧毁率 is not None
                        and 摧毁率 is not None
                        and 新摧毁率 > 摧毁率
                    ):
                        摧毁率 = 新摧毁率
                        信息已补齐 = True
                    if 信息已补齐:
                        屏幕图像 = 新屏幕图像
                        文本 = 新文本
                        上下文.置脚本状态(
                            f"补拍结算帧已补齐关键字段：{结果}"
                        )
            实时摧毁率 = max(
                int(getattr(上下文, "本场实时摧毁率", 0) or 0),
                int(getattr(上下文, "本场最高实时摧毁率", 0) or 0),
            )
            if 摧毁率 is not None and 摧毁率 < 实时摧毁率:
                屏幕图像, 文本, 结果, 星数, 摧毁率 = self._等摧毁率跳完(
                    上下文, (屏幕图像, 文本, 结果, 星数, 摧毁率), 实时摧毁率
                )
            合并前摧毁率 = 摧毁率
            摧毁率 = self.合并本场摧毁率(摧毁率, 实时摧毁率)
            if 合并前摧毁率 != 摧毁率 and 实时摧毁率:
                上下文.置脚本状态(
                    f"结算摧毁率{合并前摧毁率 if 合并前摧毁率 is not None else '未识别'}%"
                    f"与实时最高{实时摧毁率}%合并为{摧毁率}%"
                )

            self.保存战斗结果截图(上下文, 屏幕图像)

            if 结算页已复核 and 摧毁率 == 0 and 星数 is None and 结果 == "未知":
                # 已通过结算结构与回营按钮复核的 0% 结算页（如夜世界未下兵
                # 超时）在 CoC 规则上必然是 0 星战败，不因 OCR 标题漏字卡住。
                星数 = 0

            是否夜世界 = str(战斗世界 or "").strip() in {"夜世界", "建筑大师", "Builder Base"}
            if 是否夜世界:
                if 星数 is None and 摧毁率 == 200:
                    星数 = 6
                else:
                    有银星证据 = False
                    if 星数 is not None and 摧毁率 is not None:
                        try:
                            摧毁率值 = int(摧毁率)
                        except (TypeError, ValueError):
                            摧毁率值 = None
                        if 摧毁率值 is not None and 100 < 摧毁率值 < 200:
                            # rc182 实机：120% 两段战斗银星模板漏检，记成 1★。本场确实
                            # 进入并下兵了第二段（只有第一段 100% 才会出现）同样是第二段证据，
                            # 且可排除“45% 误读成 145%”这类单帧 OCR 放大。
                            有银星证据 = bool(
                                getattr(上下文, "_夜世界本场已进入第二场", False)
                            ) or bool(self.检测两阶段银星证据(屏幕图像))
                    星数 = self.折算夜世界双阶段星数(
                        星数, 摧毁率, 有银星证据=有银星证据
                    )

            if 结果 == "未知" and 星数 is not None:
                # 夜世界/测试服结果页有时不渲染胜负文字，但星数仍是
                # CoC 的确定结果证据：主世界一星以上为胜利；夜世界 2.0 保留
                # 内部兼容结果字段但统计展示以星数/摧毁率分布为准。
                结果 = "胜利" if 星数 > 0 else "失败"
                if 是否夜世界:
                    上下文.置脚本状态(
                        f"夜世界2.0结算页未显示胜负文字，按实际星数 {星数}★ 记录"
                    )
                else:
                    上下文.置脚本状态(
                        f"结果页未识别胜负文字，已依据星数{星数}推断结果：{结果}"
                    )
            # CoC 的“战败”结算语义就是未取得任何战斗之星；即使
            # 星形图标被动画/背景遮挡，也必须把这场结果完整记录为 0 星。
            # 100% 胜利同理可确定为三星，不依赖图标 OCR。
            if 星数 is None and 结果 == "失败":
                星数 = 0
            elif 星数 is None and 结果 == "胜利" and 摧毁率 == 100:
                星数 = 3

            校正前摧毁率 = 摧毁率
            摧毁率 = self.校正三星摧毁率(
                结果,
                星数,
                摧毁率,
                结算页已复核=结算页已复核,
            )
            if 摧毁率 != 校正前摧毁率:
                上下文.置脚本状态(
                    "同帧结算结构和回营按钮已复核，确认胜利3星；"
                    f"按游戏规则将摧毁率{校正前摧毁率 if 校正前摧毁率 is not None else '未识别'}%校正为100%"
                )

            # Clash of Clans 的三星必须达到 100% 摧毁；“49%＋3星”
            # 是 OCR/结果页误识别，不能写入学习统计。
            原始星数 = 星数
            星数 = self.校正星数(结果, 星数, 摧毁率)
            if (
                结果 != "胜利"
                and 摧毁率 is not None
                and 摧毁率 >= 50
                and 星数 is not None
                and 星数 >= 1
            ):
                结果 = "胜利"
                上下文.置脚本状态(
                    f"结算摧毁率{摧毁率}%达到50%，按规则校正结果文字为胜利"
                )
            校正说明 = self.星数校正说明(结果, 原始星数, 星数, 摧毁率)
            if 校正说明:
                上下文.置脚本状态(校正说明)
            # 真实记录曾出现“胜利／1 星／0%”。零摧毁率不可能取得
            # 战斗之星；这说明结果页 OCR 或星形识别仍在过渡帧，不能
            # 把矛盾数据写进胜率统计，更不能据此放行下一场。
            if 摧毁率 == 0 and 星数 is not None and 星数 > 0:
                上下文.置脚本状态(
                    "结算结果矛盾：0% 摧毁率却识别到战斗之星；保留画面等待人工确认"
                )
                return False
            进度 = getattr(上下文, "_本场主世界进度", None)
            if (
                not 是否夜世界
                and 进度 is not None
                and 进度.已发起匹配
                and not getattr(上下文, "_本场已确认投放数量", 0)
                and (
                    not 进度.已尝试下兵
                    or (摧毁率 == 0 and 星数 in (0, None))
                )
            ):
                # 未确认结构的结果只能等原回营任务补拍，不能据此放行点击。
                if not 结算页已复核 and (
                    结果 not in {"胜利", "失败"} or 星数 is None or 摧毁率 is None
                ):
                    return False
                进度.排除统计 = True
                上下文.置脚本状态(
                    f"本场结算无确认下兵，摧毁率{摧毁率 if 摧毁率 is not None else '待识别'}%；"
                    "保留回营记录，本场不计入胜率、战报和阵容学习"
                )
                return True
            目标战利品 = getattr(上下文, "本场目标战利品", {}) or {}
            目标战利品.setdefault(
                "资源易窃取评分",
                getattr(上下文, "本场资源易窃取评分", None),
            )
            目标战利品.setdefault(
                "资源易窃取评分依据",
                getattr(上下文, "本场资源评估", {}),
            )
            目标战利品.setdefault(
                "资源评分状态",
                getattr(上下文, "本场资源评分状态", "未知"),
            )
            目标战利品.setdefault(
                "资源评分原因",
                getattr(上下文, "本场资源评分说明", ""),
            )

            统计状态键 = "夜世界战斗胜率" if 是否夜世界 else "战斗胜率"
            学习状态键 = "夜世界战斗学习" if 是否夜世界 else "战斗学习"
            旧状态 = 上下文.数据库.获取最新完整状态()
            统计 = dict(旧状态.状态数据.get(统计状态键, {}))
            if 是否夜世界:
                from 数据库 import 今日统计

                需要口径迁移 = bool(统计) and (
                    not isinstance(统计.get("星数分布"), dict)
                    or not isinstance(统计.get("摧毁率分布"), dict)
                    or 统计.get("统计口径") != 今日统计.夜世界统计口径
                )
                if 需要口径迁移:
                    旧迁移快照 = {
                        "完成场次": int(统计.get("完成场次", 0) or 0),
                        "识别场次": int(统计.get("识别场次", 0) or 0),
                        "累计星数": int(统计.get("累计星数", 0) or 0),
                        "累计摧毁率": int(统计.get("累计摧毁率", 0) or 0),
                        "原统计口径": str(统计.get("统计口径") or "旧版胜率口径"),
                    }
                    统计["旧口径迁移记录"] = 旧迁移快照
                    # 按新口径从本次起重新累计星数/摧毁率及分布，避免旧累计除以新分布有效场次导致均值爆表，
                    # 同时保留历史完成场次/胜负计数连续性。
                    统计["累计星数"] = 0
                    统计["累计摧毁率"] = 0
                    统计.pop("星数分布", None)
                    统计.pop("摧毁率分布", None)
            统计["完成场次"] = int(统计.get("完成场次", 0)) + 1
            if 结果 in {"胜利", "失败"}:
                统计["识别场次"] = int(统计.get("识别场次", 0)) + 1
                键 = "胜场" if 结果 == "胜利" else "负场"
                统计[键] = int(统计.get(键, 0)) + 1
            if 星数 is not None:
                统计["最近星数"] = 星数
                统计["累计星数"] = int(统计.get("累计星数", 0)) + 星数
            else:
                统计["最近星数"] = None
            if 摧毁率 is not None:
                统计["最近摧毁率"] = 摧毁率
                统计["累计摧毁率"] = int(统计.get("累计摧毁率", 0)) + 摧毁率
            else:
                统计["最近摧毁率"] = None

            if 是否夜世界:
                from 数据库 import 今日统计
                from 数据库.任务数据库 import 任务数据库

                星数分布 = {
                    **今日统计.空夜世界星数分布(),
                    **(
                        {str(k): int(v or 0) for k, v in 统计.get("星数分布", {}).items()}
                        if isinstance(统计.get("星数分布"), dict)
                        else {}
                    ),
                }
                摧毁率分布 = {
                    **今日统计.空夜世界摧毁率分布(),
                    **(
                        {str(k): int(v or 0) for k, v in 统计.get("摧毁率分布", {}).items()}
                        if isinstance(统计.get("摧毁率分布"), dict)
                        else {}
                    ),
                }
                星键 = 今日统计.规范化夜世界星数键(星数)
                if 星键 is not None:
                    星数分布[星键] = int(星数分布.get(星键, 0)) + 1
                摧毁桶 = 今日统计.分类夜世界摧毁率(摧毁率)
                if 摧毁桶 is not None:
                    摧毁率分布[摧毁桶] = int(摧毁率分布.get(摧毁桶, 0)) + 1
                星数有效场次 = sum(int(v or 0) for v in 星数分布.values())
                摧毁率有效场次 = sum(int(v or 0) for v in 摧毁率分布.values())
                三星及以上场次 = sum(int(星数分布.get(k, 0) or 0) for k in ("3", "4", "5", "6"))
                统计["星数分布"] = 星数分布
                统计["摧毁率分布"] = 摧毁率分布
                统计["星数有效场次"] = 星数有效场次
                统计["摧毁率有效场次"] = 摧毁率有效场次
                统计["三星及以上场次"] = 三星及以上场次
                统计["三星期望达成率"] = (
                    round(三星及以上场次 / 星数有效场次 * 100.0, 1)
                    if 星数有效场次 > 0
                    else None
                )
                统计["平均星数"] = (
                    round(int(统计.get("累计星数", 0)) / 星数有效场次, 2)
                    if 星数有效场次 > 0
                    else (
                        round(int(统计.get("累计星数", 0)) / 统计["完成场次"], 2)
                        if 星数 is not None
                        else 统计.get("平均星数")
                    )
                )
                统计["平均摧毁率"] = (
                    round(int(统计.get("累计摧毁率", 0)) / 摧毁率有效场次, 2)
                    if 摧毁率有效场次 > 0
                    else (
                        round(int(统计.get("累计摧毁率", 0)) / 统计["完成场次"], 2)
                        if 摧毁率 is not None
                        else 统计.get("平均摧毁率")
                    )
                )
                统计["统计口径"] = 今日统计.夜世界统计口径
                统计["胜率说明"] = "夜世界2.0以星数/摧毁率分布及≥3★达成率为准，不以1★计胜率"
            else:
                if 星数 is not None:
                    统计["平均星数"] = round(统计["累计星数"] / 统计["完成场次"], 2)
                if 摧毁率 is not None:
                    统计["平均摧毁率"] = round(统计["累计摧毁率"] / 统计["完成场次"], 2)

            统计["最近结果"] = 结果
            统计["最近战利品目标"] = {
                "金币": 目标战利品.get("金币"),
                "圣水": 目标战利品.get("圣水"),
                "黑油": 目标战利品.get("黑油"),
            }
            统计["最近资源易窃取评分"] = 目标战利品.get("资源易窃取评分")
            统计["最近资源评分状态"] = 目标战利品.get("资源评分状态")
            统计["最近资源评分说明"] = 目标战利品.get("资源评分原因", "")
            统计["最近英雄技能状态"] = (
                {} if 是否夜世界 else (getattr(上下文, "英雄技能状态", {}) or {})
            )
            诊断 = self.生成战斗诊断(
                结果, 星数, 摧毁率, 目标战利品, 上下文
            )
            学习结果 = self.更新战斗学习(
                上下文, 结果, 星数, 摧毁率, 目标战利品,
                状态键=学习状态键,
            )
            if isinstance(学习结果, dict):
                学习诊断 = str(学习结果.get("最近原因", "")).strip()
                if 学习诊断:
                    诊断 = 学习诊断
            统计["最近诊断"] = 诊断
            识别场次 = int(统计.get("识别场次", 0))
            if 是否夜世界:
                # 夜世界 2.0 不输出误导性的“1★ 胜率”，以星数/摧毁率分布及 ≥3★ 占比为准。
                统计["胜率"] = None
                if isinstance(上下文.数据库, 任务数据库):
                    今日统计.记录夜世界战斗(上下文.数据库, 星数, 摧毁率)
            else:
                统计["胜率"] = round(统计.get("胜场", 0) / 识别场次 * 100, 1) if 识别场次 else None
                from 数据库 import 今日统计
                今日统计.记录战斗(上下文.数据库, 结果, 星数)
            上下文.数据库.更新状态(统计状态键, 统计)
            try:
                更新版本统计 = getattr(上下文.数据库, "更新版本战斗统计", None)
                if callable(更新版本统计):
                    from 工具包.版本管理 import 获取本地版本号
                    当前版本 = 获取本地版本号()
                    更新版本统计(
                        版本号=当前版本,
                        世界="夜世界" if 是否夜世界 else "主世界",
                        星数=星数,
                        摧毁率=摧毁率,
                    )
            except Exception:
                记录当前异常()
            self._本场统计已写入 = True
            try:
                from 模块.运行节流与复盘 import 低星战局复盘记录器, 规范化战斗世界

                规范世界 = 规范化战斗世界(战斗世界)
                记录器映射 = getattr(上下文, "_低星复盘记录器映射", None)
                if not isinstance(记录器映射, dict):
                    记录器映射 = {}
                    上下文._低星复盘记录器映射 = 记录器映射
                记录器 = 记录器映射.get(规范世界)
                if 记录器 is None:
                    兼容记录器 = getattr(上下文, "_低星复盘记录器", None)
                    if 兼容记录器 is not None and 规范世界 == "主世界":
                        记录器 = 兼容记录器
                    elif 兼容记录器 is not None and hasattr(兼容记录器, "输出目录"):
                        记录器 = 低星战局复盘记录器(
                            输出目录=兼容记录器.输出目录,
                            连续触发次数=getattr(兼容记录器, "连续触发次数", 2),
                            摧毁率阈值=getattr(兼容记录器, "摧毁率阈值", 30),
                            最大留档数=getattr(兼容记录器, "最大留档数", 100),
                            战斗世界=规范世界,
                        )
                    else:
                        记录器 = 低星战局复盘记录器(战斗世界=规范世界)
                    记录器映射[规范世界] = 记录器
                记录器.记录战局(
                    屏幕图像=屏幕图像,
                    星数=星数,
                    摧毁率=摧毁率,
                    结果=结果,
                    战斗世界=规范世界,
                    日志回调=getattr(上下文, "置脚本状态", None),
                )
            except Exception:
                记录当前异常()
            if 是否夜世界:
                本次星数文本 = f"{星数}★" if 星数 is not None else "待识别"
                本次摧毁文本 = f"{摧毁率}%" if 摧毁率 is not None else "待识别"
                均星文本 = (
                    f"{float(统计['平均星数']):.1f}★"
                    if 统计.get("平均星数") is not None
                    else "待识别"
                )
                均摧毁文本 = (
                    f"{float(统计['平均摧毁率']):.1f}%"
                    if 统计.get("平均摧毁率") is not None
                    else "待识别"
                )
                三星率文本 = (
                    f"{float(统计['三星期望达成率']):.1f}%"
                    if 统计.get("三星期望达成率") is not None
                    else "待识别"
                )
                上下文.置脚本状态(
                    f"夜世界战绩：本次 {本次星数文本} {本次摧毁文本}｜"
                    f"均星 {均星文本}｜均摧毁 {均摧毁文本}｜"
                    f"≥3★ 占比 {三星率文本}；"
                    + (学习结果.get("本场部署摘要", "") if isinstance(学习结果, dict) else "")
                    + (f"英雄技能：{统计['最近英雄技能状态']}；" if 统计["最近英雄技能状态"] else "")
                    + f"{诊断}"
                )
            else:
                上下文.置脚本状态(
                    f"战斗结果：{结果}；星数：{星数 if 星数 is not None else '待识别'}；"
                    f"摧毁率：{摧毁率 if 摧毁率 is not None else '待识别'}%；"
                    f"当前胜率：{统计['胜率'] if 统计['胜率'] is not None else '待识别'}%；"
                    f"英雄技能：{统计['最近英雄技能状态'] or '无英雄'}；{诊断}"
                )
            # 排位的对手强很多，又只用最稳的那套打：记进来会把在用的那套拉低，比不公平。
            from 任务流程.主世界打鱼 import 战斗档案

            能比 = 是否夜世界 or not 战斗档案.正式场(上下文)
            if 能比 and 星数 is not None and 摧毁率 is not None:
                try:
                    from 模块.学习 import 技能学习, 拉平

                    当前技能策略 = str(
                        getattr(上下文, "_夜世界技能学习策略", "")
                        if 是否夜世界
                        else getattr(上下文, "_主世界技能学习策略", "")
                    )
                    if 当前技能策略:
                        技能学习.记录技能战果(
                            上下文.数据库,
                            规范世界,
                            当前技能策略,
                            星数=int(星数),
                            摧毁率=float(摧毁率),
                            强敌=None if 是否夜世界 else 拉平.是强敌(getattr(上下文, "_本场高级防空数", None)),
                        )
                except Exception:
                    记录当前异常()
            if 能比 and getattr(getattr(上下文, "设置", None), "是否自适应调整配兵", False) and 星数 is not None and 摧毁率 is not None:
                try:
                    from 模块.学习 import 拉平, 配兵探索

                    当前阵容名 = (
                        getattr(上下文, "_夜世界当前配兵阵容", "")
                        if 是否夜世界
                        else (getattr(上下文, "_主世界当前配兵阵容", "") or getattr(上下文.设置, "阵容预设", ""))
                    )
                    if 当前阵容名 and 当前阵容名 != "自定义勾选":
                        说明 = 配兵探索.记录本场阵容战果(
                            上下文.数据库,
                            规范世界,
                            str(当前阵容名),
                            # rc250：主世界按兵栏里真实的军队记，夜世界没有签名照旧。
                            None if 是否夜世界 else str(getattr(上下文, "本场阵容签名", "") or ""),
                            星数=int(星数),
                            摧毁率=float(摧毁率),
                            强敌=None if 是否夜世界 else 拉平.是强敌(getattr(上下文, "_本场高级防空数", None)),
                            实际法术=None if 是否夜世界 else getattr(上下文, "本场带的法术", None),
                        )
                        if 说明:
                            上下文.置脚本状态(说明)
                except Exception:
                    记录当前异常()
            return bool(
                结果 in {"胜利", "失败"}
                and 星数 is not None
                and 摧毁率 is not None
            )
        except Exception as 异常:
            上下文.置脚本状态(f"试战结果统计失败：{异常}")
            return False

    def 保存战斗结果截图(self, 上下文, 屏幕图像) -> None:
        """可选保存结果页，给后续模板校准/策略复盘提供样本。"""
        try:
            if not 上下文.设置.是否采集进攻界面图像:
                return
            from 工具包.运行路径 import 解析数据子路径

            目录 = 解析数据子路径("数据集", "战斗结果")
            目录.mkdir(parents=True, exist_ok=True)
            文件名 = 目录 / f"result_{int(time.time() * 1000)}.png"
            # Windows 版 OpenCV 的 imwrite 对包含中文目录的路径可能静默
            # 返回 False；先编码，再由 pathlib 写字节，确保“采集进攻
            # 界面图像”真的留下结果页样本。
            编码成功, PNG数据 = cv2.imencode(".png", 屏幕图像)
            if not 编码成功:
                raise RuntimeError("PNG 编码失败")
            文件名.write_bytes(PNG数据.tobytes())
        except Exception as 异常:
            上下文.置脚本状态(f"保存战斗结果截图失败：{异常}")

    def 更新夜世界战斗学习(
        self, 上下文, 结果: str, 星数, 摧毁率, 状态键: str = "夜世界战斗学习",
    ) -> dict | None:
        """夜世界独立学习规则（rc169 F4）。

        夜世界没有主世界的“集中资源/分散探索”策略，也没有兵种数量；
        以“兵卡”为单位：可部署单位 = 开战时彩色兵卡数 + 英雄，实际投放 =
        已投放兵卡数 + 英雄是否下场。评估看兵卡用完率、英雄是否下场和
        星数，不套用主世界 ≥30 单位的门槛。
        """
        try:
            旧状态 = 上下文.数据库.获取最新完整状态()
            学习 = dict(旧状态.状态数据.get(状态键, {}))
            近期 = list(学习.get("近期", []))
            本场 = getattr(上下文, "_夜世界本场兵栏", None)
            if not isinstance(本场, dict):
                本场 = {}
            兵卡数 = self._转换为浮点数(本场.get("兵卡数"))
            兵卡数 = int(兵卡数) if 兵卡数 is not None and 兵卡数 > 0 else None
            英雄已下场 = bool(本场.get("英雄已下场", False))
            已投放兵卡数 = max(0, int(本场.get("已投放兵卡数", 0) or 0))
            已用完兵卡数 = max(0, int(本场.get("已用完兵卡数", 0) or 0))
            可部署单位数量 = (兵卡数 + 1) if 兵卡数 is not None else None
            实际投放数量 = 已投放兵卡数 + (1 if 英雄已下场 else 0)
            if 可部署单位数量 is not None:
                实际投放数量 = min(实际投放数量, 可部署单位数量)
            部署比例 = (
                round(min(实际投放数量, 可部署单位数量) / 可部署单位数量 * 100, 1)
                if 可部署单位数量
                else None
            )
            兵卡用完率 = (
                round(min(已用完兵卡数, 兵卡数) / 兵卡数 * 100, 1)
                if 兵卡数
                else None
            )
            # 样本有效：已知兵卡数且至少投放了一半单位（含英雄）。
            策略样本有效 = bool(
                可部署单位数量 and 实际投放数量 >= 可部署单位数量 * 0.5
            )
            记录 = {
                "结果": 结果,
                "星数": 星数,
                "摧毁率": 摧毁率,
                "世界": "夜世界",
                "可部署单位数量": 可部署单位数量,
                "实际投放数量": 实际投放数量,
                "部署比例": 部署比例,
                "兵卡数": 兵卡数,
                "已用完兵卡数": 已用完兵卡数,
                "兵卡用完率": 兵卡用完率,
                "英雄已下场": 英雄已下场,
                "投放点击数": int(本场.get("投放点击数", 0) or 0),
                "策略样本有效": 策略样本有效,
                "策略": "夜世界单方向集中",
                "首个用完兵卡方向": 本场.get("首个用完兵卡方向"),
                "时间": int(time.time()),
            }
            近期.append(记录)
            学习["近期"] = 近期[-20:]
            学习["总场次"] = int(学习.get("总场次", 0)) + 1
            有效记录 = [项 for 项 in 学习["近期"] if 项.get("策略样本有效")]
            学习["有效样本数"] = len(有效记录)
            星数列表 = [
                float(项["星数"]) for 项 in 有效记录
                if self._转换为浮点数(项.get("星数")) is not None
            ]
            学习["平均星数"] = round(sum(星数列表) / len(星数列表), 2) if 星数列表 else None
            用完率列表 = [
                float(项["兵卡用完率"]) for 项 in 有效记录
                if self._转换为浮点数(项.get("兵卡用完率")) is not None
            ]
            学习["平均兵卡用完率"] = (
                round(sum(用完率列表) / len(用完率列表), 1) if 用完率列表 else None
            )
            星数值 = self._转换为浮点数(星数)
            if 可部署单位数量 is None:
                学习["下一场建议"] = "保持当前下兵"
                学习["最近原因"] = "夜世界本场未识别到兵卡清单，样本不参与学习"
            elif not 英雄已下场:
                学习["下一场建议"] = "英雄随首槽下场"
                学习["最近原因"] = (
                    f"夜世界英雄未下场；投放{实际投放数量}/{可部署单位数量}个单位"
                )
            elif 兵卡用完率 is not None and 兵卡用完率 < _夜世界兵卡用完率门槛:
                学习["下一场建议"] = "确保兵卡用完"
                学习["最近原因"] = (
                    f"夜世界兵卡用完率{兵卡用完率:.0f}%（{已用完兵卡数}/{兵卡数}），"
                    "部分兵卡未放完，可能是落点在红线内被拒或战斗提前结束"
                )
            elif 星数值 is not None and 星数值 <= 1:
                学习["下一场建议"] = "更换下兵方向"
                学习["最近原因"] = (
                    f"夜世界兵卡已用完、英雄已下场仍只有{int(星数值)}星；下一场换方向比较"
                )
            else:
                学习["下一场建议"] = "保持当前下兵"
                学习["最近原因"] = (
                    f"夜世界兵卡用完率{兵卡用完率 if 兵卡用完率 is not None else 0:.0f}%、"
                    f"英雄已下场、{int(星数值) if 星数值 is not None else '未知'}星"
                )
            方向 = 记录["首个用完兵卡方向"]
            学习["本场部署摘要"] = (
                f"用完兵卡{已用完兵卡数}/{兵卡数}，英雄{int(英雄已下场)}，首卡方向{方向 if 方向 is not None else '未知'}；"
                if 兵卡数 else ""
            )
            学习["建议依据"] = "夜世界独立规则：兵卡用完率 / 英雄是否下场 / 星数"
            上下文.数据库.更新状态(状态键, 学习)
            上下文.置脚本状态(
                f"夜世界战斗学习：投放{实际投放数量}/{可部署单位数量 if 可部署单位数量 else '未知'}个单位，"
                f"{学习['最近原因']}；下一场建议【{学习['下一场建议']}】"
            )
            return 学习
        except Exception as 异常:
            上下文.置脚本状态(f"夜世界战斗学习保存失败，不影响回营：{异常}")
            return None

    @staticmethod
    def _打完就复盘(上下文, 记录: dict | None) -> None:
        """rc380：这场为什么这样、下次改哪样；说出来，也记下来，下一场照着试。"""
        try:
            from 模块.学习 import 战斗学习

            if 话 := 战斗学习.打完复盘(记录):
                上下文.置脚本状态(f"[复盘] {话}")
        except Exception as 异常:
            上下文.置脚本状态(f"[复盘] 这场没想明白，不影响回营：{异常}")

    def 更新战斗学习(
        self, 上下文, 结果: str, 星数, 摧毁率, 目标战利品: dict,
        状态键: str = "战斗学习",
    ) -> dict | None:
        """保存可解释的在线反馈，并给下一场提供策略建议。"""
        if 状态键 == "夜世界战斗学习":
            return self.更新夜世界战斗学习(上下文, 结果, 星数, 摧毁率, 状态键=状态键)
        try:
            旧状态 = 上下文.数据库.获取最新完整状态()
            学习 = dict(旧状态.状态数据.get(状态键, {}))
            近期 = list(学习.get("近期", []))
            旧下一场建议 = str(学习.get("下一场建议", "") or "")
            兵栏清单 = getattr(上下文, "当前兵栏清单", None) or []
            可部署单位数量 = 0
            兵力数量完整 = bool(兵栏清单)
            for 兵栏项 in 兵栏清单:
                if not isinstance(兵栏项, dict) or 兵栏项.get("类别") not in {
                    "兵种", "英雄", "攻城器械"
                }:
                    continue
                数量 = self._转换为浮点数(兵栏项.get("数量"))
                if 数量 is None:
                    兵力数量完整 = False
                    break
                可部署单位数量 += max(0, int(数量))
            if not 兵力数量完整 or 可部署单位数量 <= 0:
                可部署单位数量 = None
            实际投放数量 = max(
                0, int(getattr(上下文, "_本场已确认投放数量", 0) or 0)
            )
            if 可部署单位数量 is not None:
                实际投放数量 = min(实际投放数量, 可部署单位数量)
            部署比例 = (
                round(实际投放数量 / 可部署单位数量 * 100, 1)
                if 可部署单位数量
                else None
            )
            if 可部署单位数量 is None:
                # 旧版记录缺兵力总数时，只把足量投兵样本用于启发式反馈；
                # 严格胜率对比仍要求已知总兵力和至少 90% 部署。
                策略样本有效 = 实际投放数量 >= 30
            else:
                策略样本有效 = (
                    可部署单位数量 < 8
                    or 实际投放数量 >= 可部署单位数量 * 0.5
                )
            实际方向 = getattr(
                上下文, "_本场已确认投放方向集合", set()
            ) or set()
            if not isinstance(实际方向, (list, tuple, set)):
                实际方向 = set()
            记录 = {
                "结果": 结果,
                "星数": 星数,
                "摧毁率": 摧毁率,
                "目标战利品": {
                    "金币": 目标战利品.get("金币"),
                    "圣水": 目标战利品.get("圣水"),
                    "黑油": 目标战利品.get("黑油"),
                },
                "资源易窃取评分": 目标战利品.get("资源易窃取评分"),
                "资源易窃取评分依据": 目标战利品.get("资源易窃取评分依据", {}),
                "资源评分状态": 目标战利品.get("资源评分状态"),
                "资源评分说明": 目标战利品.get("资源评分原因", ""),
                "策略": getattr(上下文, "本场进攻策略", "集中资源"),
                "方向": getattr(上下文, "本场进攻方向", []),
                "目标数量": int(getattr(上下文, "本场进攻目标数量", 0) or 0),
                "边缘目标数量": int(getattr(上下文, "本场边缘目标数量", 0) or 0),
                "进攻方向数量": int(getattr(上下文, "本场进攻方向数量", 0) or 0),
                "可部署单位数量": 可部署单位数量,
                "实际投放数量": 实际投放数量,
                "部署比例": 部署比例,
                "策略样本有效": 策略样本有效,
                "实际投放方向": sorted({str(方向) for 方向 in 实际方向 if 方向}),
                "英雄技能": getattr(上下文, "英雄技能状态", {}),
                "阵容": str(getattr(上下文, "本场阵容签名", "") or ""),
                "时间": int(time.time()),
            }
            近期.append(记录)
            # rc182：空军换边改为只看本场布局（进攻._空军按本场布局选边），
            # 不再把上一个对手的低星方向带到下一场。
            if 状态键 == "战斗学习":
                try:
                    from 任务流程.主世界打鱼 import 阵容学习
                    阵容学习.记录战斗结果(
                        上下文.数据库, 记录["阵容"], 结果, 星数, 摧毁率
                    )
                except Exception as 异常:
                    上下文.置脚本状态(f"阵容学习：战果记录失败，不影响回营：{异常}")
                from 任务流程.主世界打鱼 import 战斗档案
                self._打完就复盘(上下文, 战斗档案.保存(上下文, 记录))
                if getattr(上下文, "_本场为部落战", False) is True:
                    上下文._部落战本场结果 = {"星数": 星数, "摧毁率": 摧毁率}
                if bool(getattr(上下文, "_本场为排位赛", False)):
                    try:
                        from 任务流程.主世界打鱼 import 排位状态

                        排位状态.记录排位战果(上下文, 星数, 摧毁率)
                    except Exception as 异常:
                        上下文.置脚本状态(f"[排位战果] 记录失败，不影响回营：{异常}")
            学习["近期"] = 近期[-20:]
            学习["总场次"] = int(学习.get("总场次", 0)) + 1
            学习["胜场"] = int(学习.get("胜场", 0)) + (1 if 结果 == "胜利" else 0)
            学习["负场"] = int(学习.get("负场", 0)) + (1 if 结果 == "失败" else 0)
            有效百分比 = [项["摧毁率"] for 项 in 学习["近期"] if 项.get("摧毁率") is not None]
            学习["平均摧毁率"] = round(sum(有效百分比) / len(有效百分比), 1) if 有效百分比 else None
            低表现次数 = 统计连续低表现次数(
                学习["近期"],
                记录有效判断=self._战斗记录可用于策略学习,
            )
            已完成分散覆盖 = self._战斗记录已完成分散覆盖(记录)
            最近评分证据 = None
            最近评分距离 = None
            for 距离, 候选记录 in enumerate(
                reversed(学习["近期"][-5:])
            ):
                if not self._战斗记录可用于策略学习(候选记录):
                    continue
                评分 = self._转换为浮点数(
                    候选记录.get("资源易窃取评分")
                )
                可达折算 = self._读取高价值资源可达折算(候选记录)
                if 评分 is not None and 可达折算 is not None:
                    最近评分证据 = (候选记录, 评分, 可达折算)
                    最近评分距离 = 距离
                    break

            def 是否低表现(候选记录: dict) -> bool:
                try:
                    if 候选记录.get("结果") == "胜利":
                        return False
                    return (
                        候选记录.get("结果") == "失败"
                        or (
                            候选记录.get("星数") is not None
                            and int(候选记录["星数"]) <= 1
                        )
                        or (
                            候选记录.get("摧毁率") is not None
                            and int(候选记录["摧毁率"]) < 50
                        )
                    )
                except (TypeError, ValueError, OverflowError):
                    return False

            最新高可达低表现 = (
                低表现次数 >= 2
                and 最近评分距离 == 0
                and 最近评分证据 is not None
                and 是否低表现(最近评分证据[0])
                and 最近评分证据[1] >= 8.0
                and 最近评分证据[2] >= 70.0
            )

            本场获得胜利 = 结果 == "胜利"

            if 本场获得胜利:
                已取得星数 = self._转换为浮点数(星数)
                星数说明 = (
                    f"{int(已取得星数)}星"
                    if 已取得星数 is not None
                    else "胜利"
                )
                if 已完成分散覆盖:
                    学习["下一场建议"] = "分散探索"
                    学习["建议依据"] = (
                        f"本场双方向探索取得{星数说明}胜利，优先保留胜率有效策略"
                    )
                else:
                    学习["下一场建议"] = "集中资源"
                    学习["建议依据"] = (
                        f"本场单方向集中取得{星数说明}胜利，优先保留胜率有效策略"
                    )
            elif 低表现次数 >= 2 and 已完成分散覆盖:
                评分记录, 目标评分, 高价值可达折算 = (
                    最近评分证据
                    if 最近评分证据 is not None
                    else (None, None, None)
                )
                if (
                    评分记录 is not None
                    and self._战斗记录已完成分散覆盖(评分记录)
                    and 是否低表现(评分记录)
                    and 目标评分 is not None
                    and 目标评分 >= 8.0
                    and 高价值可达折算 is not None
                    and 高价值可达折算 >= 70.0
                ):
                    学习["下一场建议"] = "集中资源"
                    学习["建议依据"] = (
                        f"最近{最近评分距离}场内的已评分低表现目标评分"
                        f"{目标评分:.1f}、高价值可达折算{高价值可达折算:.1f}%；"
                        "分散覆盖已完成，改为集中主力验证兵力密度"
                    )
                elif (
                    评分记录 is not None
                    and self._战斗记录已完成分散覆盖(评分记录)
                    and 是否低表现(评分记录)
                ):
                    学习["下一场建议"] = "提高目标可达评分"
                    学习["建议依据"] = (
                        f"最近{最近评分距离}场内的已评分低表现目标评分"
                        f"{目标评分:.1f}、高价值可达折算{高价值可达折算:.1f}%；"
                        "仍低于集中突破门槛，继续筛选更易到达阵营"
                    )
                else:
                    # 没有评分证据能把低表现归因到目标可达性时，不提高搜索门槛；
                    # 改集中主力，形成可验证的策略变化。
                    学习["下一场建议"] = "集中资源"
                    if 最近评分证据 is None:
                        学习["建议依据"] = (
                            "近几场低表现且已完成多方向覆盖，但最近五场评分不可用；"
                            "不再盲目提高搜索门槛，下一场集中主力验证"
                        )
                    else:
                        学习["建议依据"] = (
                            "最近评分记录未显示目标可达性是低表现原因；"
                            "不提高搜索门槛，下一场集中主力验证"
                        )
            else:
                学习["下一场建议"] = "分散探索" if 低表现次数 >= 2 else "集中资源"
                学习["建议依据"] = (
                    "低表现后分散覆盖尚未完成，继续探索入口"
                    if 低表现次数 >= 2
                    else "近期连续低表现不足两场，保持集中攻击"
                )
            学习["最近原因"] = self.生成战斗诊断(
                结果, 星数, 摧毁率, 目标战利品, 上下文
            )
            if 最新高可达低表现:
                _, 目标评分, 高价值可达折算 = 最近评分证据
                if 已完成分散覆盖:
                    学习["下一场建议"] = "集中资源"
                    学习["最近原因"] = (
                        f"高评分高可达目标已完成双方向覆盖但仍低摧毁（评分{目标评分:.1f}、"
                        f"高价值可达折算{高价值可达折算:.1f}%）；"
                        "下一场集中主力方向、减少分兵并观察突破效果"
                    )
                    学习["建议依据"] = (
                        "本场已完成双方向实际投放且目标可达性达标；"
                        "下一场集中单方向验证兵力密度"
                    )
                else:
                    学习["下一场建议"] = "提高目标可达评分"
                    学习["最近原因"] = (
                        f"高评分高可达目标本场低表现（评分{目标评分:.1f}、"
                        f"高价值可达折算{高价值可达折算:.1f}%）；"
                        "下一场提高目标可达评分并继续双方向探索，积累同类样本后再比较策略"
                    )
                    学习["建议依据"] = (
                        "连续低表现且当前目标可达性已达门槛；下一场临时收紧搜索门槛，"
                        "只在可靠候选中继续双方向探索"
                    )
            elif (
                低表现次数 >= 2
                and "集中主力" in str(学习["最近原因"])
            ):
                # 集中方向建议只有在本场实际采用分散策略时才执行。
                # 若本场已经单方向集中仍低表现，下一场必须换成双方向探索，
                # 避免学习层把刚失败的策略原样重复下发。
                if 已完成分散覆盖:
                    学习["下一场建议"] = "集中资源"
                    本场评分不可用 = (
                        self._转换为浮点数(
                            目标战利品.get("资源易窃取评分")
                        ) is None
                        or self._读取高价值资源可达折算(
                            目标战利品
                        ) is None
                    )
                    评分说明 = (
                        "本场目标可达评分不可用；"
                        if 本场评分不可用 else ""
                    )
                    学习["建议依据"] = (
                        f"优先执行诊断：{评分说明}"
                        "本场已完成双方向覆盖且仍低表现，"
                        "下一场集中单方向验证兵力密度"
                    )
                else:
                    学习["下一场建议"] = "分散探索"
                    学习["最近原因"] = (
                        "高可达目标本场已集中单方向仍低摧毁；"
                        "下一场改为双方向探索，比较不同入口的突破效果"
                    )
                    学习["建议依据"] = (
                        "本场已集中单方向仍低表现，下一场改为双方向探索，"
                        "避免重复当前策略"
                    )
            elif (
                低表现次数 >= 2
                and "提高目标可达评分" in str(学习["最近原因"])
            ):
                # 明确的可达性诊断必须同步到搜索器读取的正式建议字段；
                # 否则旧的泛化分散标签会让下一场继续接受较差目标。
                学习["下一场建议"] = "提高目标可达评分"
                学习["建议依据"] = (
                    "优先执行诊断：连续低表现且最新战斗诊断要求提高目标可达评分，"
                    "下一场提高搜索目标门槛"
                )
            if 策略样本有效:
                滚动比较 = self._比较近期实际策略表现(学习["近期"])
                if 滚动比较:
                    学习["下一场建议"] = 滚动比较["建议"]
                    学习["最近原因"] = 滚动比较["说明"]
                    学习["建议依据"] = 滚动比较["说明"]
            if not 策略样本有效:
                if 旧下一场建议 not in {
                    "集中资源", "集中主力", "提高目标可达评分", "分散探索"
                }:
                    当前策略 = str(getattr(上下文, "本场进攻策略", ""))
                    if "提高目标可达评分" in 当前策略:
                        旧下一场建议 = "提高目标可达评分"
                    elif "分散探索" in 当前策略:
                        旧下一场建议 = "分散探索"
                    else:
                        旧下一场建议 = "集中资源"
                学习["下一场建议"] = (
                    "集中资源" if 旧下一场建议 == "集中主力" else 旧下一场建议
                )
                if 可部署单位数量 is None:
                    学习["最近原因"] = (
                        f"兵栏总兵力未知，仅确认投放{实际投放数量}个单位；"
                        "本场结果不用于策略归因，先复核兵栏识别与下兵反馈"
                    )
                    学习["建议依据"] = (
                        f"总兵力未知且确认投放不足30个，暂保留历史建议"
                        f"【{学习['下一场建议']}】；待兵力记录完整后再比较策略"
                    )
                else:
                    学习["最近原因"] = (
                        f"仅确认投放{实际投放数量}/{可部署单位数量}个可用单位"
                        f"（{部署比例:.1f}%）；本场结果不用于策略归因，"
                        "先复核兵栏选择与下兵反馈"
                    )
                    学习["建议依据"] = (
                        f"部署不足一半，暂保留历史建议【{学习['下一场建议']}】；"
                        "待兵力实际投放完整后再比较目标和进攻方向"
                    )
            上下文.数据库.更新状态(状态键, 学习)
            上下文.置脚本状态(
                f"学习反馈：{学习['最近原因']}；下一场建议【{学习['下一场建议']}】；"
                f"依据【{学习['建议依据']}】"
            )
            return 学习
        except Exception as 异常:
            上下文.置脚本状态(f"战斗学习记录失败：{异常}")
            return None

    @staticmethod
    def 生成战斗诊断(
        结果: str, 星数, 摧毁率, 目标战利品: dict, 上下文=None
    ) -> str:
        if 结果 == "未知":
            return "未识别战斗结果：已保留结束画面，检查结果页模板与OCR"
        if 摧毁率 is None:
            return "未识别最终摧毁率：需要保留结果页截图复核"
        if 结果 == "失败":
            if 摧毁率 < 50:
                try:
                    实际投放数量 = int(
                        getattr(上下文, "_本场已确认投放数量", 0) or 0
                    )
                except (TypeError, ValueError, OverflowError):
                    实际投放数量 = 0
                实际方向 = getattr(
                    上下文, "_本场已确认投放方向集合", set()
                ) or set()
                if not isinstance(实际方向, (list, tuple, set)):
                    实际方向 = ()
                有效方向 = {"左上", "右上", "左下", "右下"}
                实际方向数量 = len({
                    str(方向)
                    for 方向 in 实际方向
                    if str(方向) in 有效方向
                })
                if 实际投放数量 < 4:
                    return (
                        f"实际下兵反馈仅确认{实际投放数量}个单位，样本不足以归因于目标阵营；"
                        "检查兵栏反馈、战斗计时和部署流程"
                    )

                目标评分 = 等待战斗结束并回营任务._转换为浮点数(
                    目标战利品.get("资源易窃取评分")
                )
                高价值可达折算 = (
                    等待战斗结束并回营任务._读取高价值资源可达折算(
                        目标战利品
                    )
                )
                if (
                    目标评分 is not None
                    and 目标评分 >= 8.0
                    and 高价值可达折算 is not None
                    and 高价值可达折算 >= 70.0
                ):
                    return (
                        "高评分且高可达资源目标仍低摧毁：可达评分已足够，"
                        "下一场集中主力方向、减少分兵并观察突破效果"
                    )
                if 实际投放数量 >= 8 and 实际方向数量 >= 3:
                    if 目标评分 is None or 高价值可达折算 is None:
                        return (
                            "本场目标可达评分不可用，无法据此归因敌方阵营；"
                            "已确认多方向实际投放但摧毁率低，"
                            "下一场集中主力到单方向验证兵力密度"
                        )
                    return (
                        "已确认多方向实际投放但摧毁率低："
                        "更可能是敌方核心防御或内圈储存建筑不可达；"
                        "下一场优先筛选可达评分更高的阵营"
                    )
                计划策略 = str(getattr(上下文, "本场进攻策略", "") or "")
                if 实际方向数量 == 1 and "单侧" in 计划策略:
                    # 空军单侧集中推进本来就只走一个方向（2026-12-11 统计：近 20 场
                    # 16 场是它），不能报“入口覆盖不足”误导排查。
                    return (
                        f"按计划单侧集中投放（{计划策略}）但摧毁率低：主力突破不足；"
                        "下一场优先选高价值资源更靠近边缘的阵营"
                    )
                if 实际方向数量 < 2:
                    return (
                        f"实际下兵仅覆盖{实际方向数量}个方向，入口覆盖不足以评估阵型；"
                        "检查目标识别、边界候选点和兵栏反馈"
                    )
                return "失败且摧毁率低：检查敌方布局、兵种等级和攻城器械"
            return "失败但摧毁率尚可：检查大本营/星数目标和英雄技能"
        if 星数 is not None and 星数 < 2:
            return (
                "单星胜利：本场已赢下战斗，下一场优先保留当前胜率策略；"
                "积累完整投兵样本后再优化星数"
            )
        if 摧毁率 < 50:
            return "资源获取偏少：摧毁率低，下一场扩大入口分布"
        if not any(目标战利品.get(资源) for 资源 in ("金币", "圣水", "黑油")):
            评分状态 = 目标战利品.get("资源评分状态")
            if not 评分状态 and 上下文 is not None:
                评分状态 = getattr(上下文, "本场资源评分状态", None)
            if 评分状态 in {"不可用", "未确认", "未知", None}:
                return (
                    "本场未获得目标战利品数据：未经过敌方搜索页或启动时已在战斗中；"
                    "不判定为搜索页OCR故障"
                )
            return "结果正常但目标战利品缺失：检查搜索页资源 OCR"
        return "本场表现正常，保留当前策略"

    @staticmethod
    def _转换为浮点数(值):
        try:
            return float(值) if 值 is not None else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _读取高价值资源可达折算(战斗数据: dict):
        依据 = 战斗数据.get("资源易窃取评分依据", {})
        if not isinstance(依据, dict):
            return None
        for 键 in ("高价值资源可达折算", "高价值资源可达比例"):
            数值 = 等待战斗结束并回营任务._转换为浮点数(依据.get(键))
            if 数值 is not None:
                return 数值
        return None

    @staticmethod
    def _战斗记录可用于策略学习(战斗记录: dict) -> bool:
        return 战斗记录可用于策略学习(战斗记录)

    @staticmethod
    def _战斗记录已完成分散覆盖(战斗记录: dict) -> bool:
        if not 等待战斗结束并回营任务._战斗记录可用于策略学习(战斗记录):
            return False
        try:
            实际投放数量 = int(战斗记录.get("实际投放数量") or 0)
            实际方向 = 战斗记录.get("实际投放方向", ())
            if not isinstance(实际方向, (list, tuple, set)):
                return False
            有效方向 = {"左上", "右上", "左下", "右下"}
            实际方向数量 = len({
                str(方向)
                for 方向 in 实际方向
                if str(方向) in 有效方向
            })
        except (TypeError, ValueError, OverflowError):
            return False
        return (
            实际投放数量 >= 4
            and 实际方向数量 >= 2
        )

    @staticmethod
    def _比较近期实际策略表现(近期记录: list[dict]) -> dict | None:
        """目标质量接近且完整投兵样本足够时，比较实际方向策略表现。"""
        分组 = {"单方向": [], "多方向": []}
        有效方向 = {"左上", "右上", "左下", "右下"}
        for 记录 in list(近期记录 or [])[-20:]:
            if not 等待战斗结束并回营任务._战斗记录可用于策略学习(记录):
                continue
            实际数量 = 等待战斗结束并回营任务._转换为浮点数(
                记录.get("实际投放数量")
            )
            可部署数量 = 等待战斗结束并回营任务._转换为浮点数(
                记录.get("可部署单位数量")
            )
            if 实际数量 is None:
                continue
            # 总兵力未知时无法证明这是完整投放样本，不用于策略胜率对比。
            if 可部署数量 is None or 可部署数量 < 8:
                continue
            if 实际数量 < 可部署数量 * 0.9:
                continue
            实际方向 = 记录.get("实际投放方向", ())
            if not isinstance(实际方向, (list, tuple, set)):
                continue
            方向数量 = len({
                str(方向)
                for 方向 in 实际方向
                if str(方向) in 有效方向
            })
            if 方向数量 == 1:
                方向组 = "单方向"
            elif 方向数量 >= 2:
                方向组 = "多方向"
            else:
                continue

            评分 = 等待战斗结束并回营任务._转换为浮点数(
                记录.get("资源易窃取评分")
            )
            可达率 = 等待战斗结束并回营任务._读取高价值资源可达折算(记录)
            摧毁率 = 等待战斗结束并回营任务._转换为浮点数(
                记录.get("摧毁率")
            )
            if (
                记录.get("结果") not in {"胜利", "失败"}
                or 评分 is None
                or 可达率 is None
                or 摧毁率 is None
            ):
                continue
            分组[方向组].append({
                "胜利": 记录.get("结果") == "胜利",
                "摧毁率": 摧毁率,
                "评分": 评分,
                "可达率": 可达率,
            })

        单向 = 分组["单方向"]
        多向 = 分组["多方向"]
        if len(单向) < 6 or len(多向) < 6:
            return None

        def 平均值(项目, 键):
            return sum(项[键] for 项 in 项目) / len(项目)

        单向评分 = 平均值(单向, "评分")
        多向评分 = 平均值(多向, "评分")
        单向可达 = 平均值(单向, "可达率")
        多向可达 = 平均值(多向, "可达率")
        if abs(单向评分 - 多向评分) > 0.7 or abs(单向可达 - 多向可达) > 8:
            return None

        单向胜率 = sum(项["胜利"] for 项 in 单向) / len(单向)
        多向胜率 = sum(项["胜利"] for 项 in 多向) / len(多向)
        单向摧毁 = 平均值(单向, "摧毁率")
        多向摧毁 = 平均值(多向, "摧毁率")
        胜率差 = 多向胜率 - 单向胜率
        摧毁差 = 多向摧毁 - 单向摧毁
        if abs(胜率差) < 0.12 or abs(摧毁差) < 8 or 胜率差 * 摧毁差 <= 0:
            return None

        if 胜率差 > 0:
            建议, 胜方 = "分散探索", "多方向"
        else:
            建议, 胜方 = "集中资源", "单方向"
        说明 = (
            f"滚动策略对比（完整投兵、目标质量接近）：多方向"
            f"{sum(项['胜利'] for 项 in 多向)}/{len(多向)}胜、"
            f"均摧毁{多向摧毁:.1f}%；单方向"
            f"{sum(项['胜利'] for 项 in 单向)}/{len(单向)}胜、"
            f"均摧毁{单向摧毁:.1f}%；下一场暂偏向{胜方}"
        )
        return {"建议": 建议, "说明": 说明}


from 工具包.识别参数 import 应用识别参数 as _应用识别参数

_应用识别参数(等待战斗结束并回营任务, "结算")

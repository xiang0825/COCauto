"""任务上下文的弹窗识别与安全清理（星级奖励、活动、部落竞赛、选择卡片、宝箱、
零食、敲宝箱、军队配置、圣水车、更换部队、升级详情、英雄详情）。

第 15 项从 基础任务框架.py 原样拆出，由 ``任务上下文`` 继承；调用方式不变。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import time
from typing import Any

from 核心.核心异常们 import 图像获取失败
from 任务流程.上下文_公共 import cv2, np, 是安全主页结果
from 模块.检测.关闭X import 像关闭X
from 工具包.商店安全词 import (
    _规范文本 as _规范商店危险文本,
    匹配领奖页危险词,
    是否右侧常驻商店HUD项,
)


def _任务上下文类():
    """识别参数会热更新到 任务上下文 上，按调用时的类读取。"""
    from 任务流程.基础任务框架 import 任务上下文

    return 任务上下文


class 弹窗清理Mixin:
    def 处理战斗星级奖励弹窗(self, 强制=True) -> bool:
        """安全确认夜世界战斗后的“胜利之星奖励”弹窗。

        该弹窗底下仍保留主页资源栏，若直接按主页识别结果继续任务，
        下一轮攻击按钮会被弹窗遮挡。只有页面识别器同时确认蓝紫面板和
        中央绿色确定按钮时才允许精确点击；识别不到时保持阻断，不发送
        ESC、不进入商店，也不点击任何宝石入口。
        """
        if getattr(self, "_内存保护已触发", False):
            return False
        try:
            战后候选 = getattr(self, "_最近战后奖励按钮候选", None)
            点击识别帧 = getattr(self, "_点击识别截图", None)
            if (
                战后候选
                and 点击识别帧 is not None
                and len(战后候选) == 3
                and 战后候选[2] == id(点击识别帧)
            ):
                操作, 确认点, _ = 战后候选
                self._最近战后奖励按钮候选 = None
                self._战斗中 = False
                self._已确认进入战斗 = False
                点击成功 = self.点击已确认安全按钮(
                    确认点[0], 确认点[1], 延时=350
                )
                if not 点击成功:
                    self.置脚本状态(
                        f"战后奖励{操作}按钮输入被安全护栏拒绝；保持当前画面"
                    )
                    return True
                if 操作 == "领取":
                    # 领取后先按用户描述敲开宝箱（锤子计数到 3 → 再敲 3 次 → 等 3 秒 → 敲 1 次）；
                    # 敲不开或没回到主世界时，保持原来的“跳过动画”兜底流程。
                    from 任务流程.主世界打鱼.奖励宝箱 import 开启奖励宝箱
                    try:
                        # 实机 rc137：领取后要过几秒才出现宝箱页，立刻检查会错过。
                        已开箱 = 开启奖励宝箱(self, 等待出现秒=10.0)
                    except Exception as 异常:
                        self.置脚本状态(f"奖励宝箱处理异常，改走跳过动画：{异常}")
                        已开箱 = False
                    if 已开箱:
                        self._战后奖励动画处理中 = False
                        self._战后星级奖励检查截止时间 = 0.0
                        self._战后宝箱已开回主页时间 = time.monotonic()
                        状态 = "已领取胜利之星奖励并敲开宝箱，已回到主世界"
                    else:
                        self._战后奖励动画处理中 = True
                        self._战后星级奖励检查截止时间 = time.monotonic() + 180.0
                        状态 = "已领取胜利之星奖励，等待宝箱动画安全结束"
                elif 操作 == "跳过动画":
                    self._战后奖励动画处理中 = True
                    self._战后星级奖励检查截止时间 = time.monotonic() + 180.0
                    状态 = "已确认跳过宝箱动画入口，等待奖励保留确认页"
                else:
                    self._战后奖励动画处理中 = False
                    self._战后星级奖励检查截止时间 = 0.0
                    状态 = "已确认跳过宝箱动画，游戏提示奖励仍会发放"
                self._战后奖励OCR缓存帧ID = None
                self.清除战斗结算保护状态()
                self.置脚本状态(状态)
                return True

            if bool(getattr(self, "_战斗中", False)):
                return False
            识别器 = self._获取点击页面识别器()
            屏幕图像 = self._获取点击识别截图(强制=bool(强制))
            页面结果 = 识别器.识别(屏幕图像, 战斗中=False)
            if getattr(页面结果, "页面", "") != "战斗星级奖励":
                if str(getattr(页面结果, "页面", "")).endswith("主页"):
                    self._战斗结束已确认 = False
                return False
            确认点 = 识别器.定位战斗星级奖励确定按钮(屏幕图像)
            if 确认点 is None:
                self.置脚本状态("已识别星级奖励弹窗但未确认按钮位置，阻止后续输入")
                return True
            点击成功 = self.点击已确认安全按钮(
                确认点[0], 确认点[1], 延时=300
            )
            if not 点击成功:
                self.置脚本状态("星级奖励确认按钮输入被拒绝，保持当前画面")
                return True
            # 星级奖励弹窗是回营后的最后一层过渡遮罩。只清除
            # _战斗结束已确认 会留下“最近页面=战斗星级奖励”，下一轮
            # 夜世界入口仍会被结算护栏拒绝；必须使用与回营相同的完整
            # 状态清理，重新让下一轮从主页确认世界和入口。
            self.清除战斗结算保护状态()
            # 夜世界星星奖励日常任务（night_star_bonus）按此计数判断今日已领。
            self._夜世界星级奖励确认次数 = int(
                getattr(self, "_夜世界星级奖励确认次数", 0) or 0
            ) + 1
            self.置脚本状态(
                f"已确认夜世界星级奖励弹窗，安全点击确定：{确认点[0]},{确认点[1]}"
            )
            return True
        except Exception as 异常:
            self.置脚本状态(f"星级奖励弹窗处理失败，阻止后续输入：{异常}")
            return True

    星级奖励标题词 = ("勝利之星", "胜利之星", "勝利之星獎勵", "胜利之星奖励")
    星级奖励确定词 = ("確定", "确定")
    星级奖励危险词 = (
        "宝石", "寶石", "购买", "購買", "加速", "立即完成",
        "跳过", "跳過", "商店购买", "充值",
    )

    def 安全待命确认战斗星级奖励(self) -> bool:
        """安全待命中只点击夜世界“勝利之星獎勵！”单按钮弹窗的“確定”。

        rc162 19:56 现场：弹窗已被识别为“战斗星级奖励”(0.96)，但安全
        待命一律只读等待，弹窗永不消失导致 180 秒后卡死。这里只做一件事：
        新截图确认页面与中央确定按钮 → 整帧 OCR 确认“勝利之星”标题与
        “確定”文字、无宝石/购买/加速等危险字样、中央无宝石模板 → 只点
        確定 → 再抓新帧确认弹窗已消失。任何一步不满足都不发送输入。
        返回 True 仅表示确认弹窗已经消失。
        """
        if getattr(self, "_内存保护已触发", False) or getattr(
            self, "_宝石保护已触发", False
        ):
            return False
        停止事件 = getattr(self, "停止事件", None)
        if 停止事件 is not None and callable(getattr(停止事件, "is_set", None)) and 停止事件.is_set():
            return False
        try:
            识别器 = self._获取点击页面识别器()
            屏幕 = self._刷新部落竞赛复核截图()
            页面 = 识别器.识别(屏幕, 战斗中=False)
            if (
                getattr(页面, "页面", "") != "战斗星级奖励"
                or float(getattr(页面, "可信度", 0.0) or 0.0) < 0.90
            ):
                return False
            确认点 = 识别器.定位战斗星级奖励确定按钮(屏幕)
            if 确认点 is None:
                self.置脚本状态("安全待命星级奖励弹窗未定位到確定按钮，不点击")
                return False
            OCR返回 = self.获取OCR引擎()(屏幕)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            有效OCR项 = [
                项 for 项 in (OCR结果 or [])
                if isinstance(项, (list, tuple)) and len(项) > 1
            ]
            文本 = "".join(str(项[1]) for 项 in 有效OCR项).replace(" ", "").replace("\n", "")
            # 排除背景主页右侧常驻“商店”按钮文字（仅限精确“商店”二字落于右侧 HUD 区），
            # 防止夜世界胜利之星弹窗背景露出右侧“商店”图标时被误拦。
            去HUD原始文本 = " ".join(
                str(项[1]) for 项 in 有效OCR项 if not 是否右侧常驻商店HUD项(项)
            )
            去HUD文本 = 去HUD原始文本.replace(" ", "").replace("\n", "")
            规范文本 = _规范商店危险文本(去HUD文本)
            危险词 = next(
                (词 for 词 in self.星级奖励危险词 if _规范商店危险文本(词) in 规范文本),
                None,
            ) or 匹配领奖页危险词(去HUD原始文本)
            if 危险词 is not None:
                self.页面恢复失败 = True
                self.置脚本状态(
                    f"[安全拦截] 星级奖励弹窗画面出现『{危险词}』，禁止点击并保留现场"
                )
                return False
            if not any(词 in 文本 for 词 in self.星级奖励标题词) or not any(
                词 in 文本 for 词 in self.星级奖励确定词
            ):
                self.置脚本状态(
                    "安全待命星级奖励弹窗未通过『勝利之星』+『確定』OCR 确认，不点击"
                )
                return False
            宝石命中, 命中说明 = self._存在中央宝石危险模板(屏幕)
            if 宝石命中:
                self.页面恢复失败 = True
                self._宝石保护已触发 = True
                self.置脚本状态(
                    f"[安全拦截] 星级奖励弹窗中央出现宝石模板（{命中说明}），禁止点击"
                )
                return False
            self._战斗中 = False
            if not self.点击已确认安全按钮(确认点[0], 确认点[1], 延时=350):
                self.置脚本状态("安全待命星级奖励確定按钮输入被安全护栏拒绝，保持只读")
                return False
            self.置脚本状态(
                f"安全待命已确认勝利之星獎勵弹窗，只点击確定：{确认点[0]},{确认点[1]}"
            )
            self.脚本延时(800)
            新屏幕 = self._刷新部落竞赛复核截图()
            新页面 = 识别器.识别(新屏幕, 战斗中=False)
            if getattr(新页面, "页面", "") == "战斗星级奖励":
                self.置脚本状态("安全待命点击確定后星级奖励弹窗仍在，保持只读待命")
                return False
            self.清除战斗结算保护状态()
            self._夜世界星级奖励确认次数 = int(
                getattr(self, "_夜世界星级奖励确认次数", 0) or 0
            ) + 1
            self.置脚本状态(
                f"安全待命确认星级奖励弹窗已消失（当前：{getattr(新页面, '页面', '未知')}）"
            )
            return True
        except Exception as 异常:
            self.置脚本状态(f"安全待命星级奖励弹窗处理失败，保持只读：{异常}")
            return False

    @staticmethod
    def _检测升级详情弹窗关闭点(屏幕图像) -> tuple[int, int] | None:
        """只检测升级详情弹窗右上角的红色关闭按钮。

        CoC 的“正在升级/立即完成”面板没有稳定的文字模板，而且不同
        版本的标题会在简体、繁体和活动名称之间变化。宝石按钮绝不能
        作为恢复目标，所以这里不做 OCR 点击，也不返回底部绿色按钮；
        只有同时满足中央灰色标题栏、右上角红色方形按钮和尺寸约束时，
        才返回一个可安全关闭的参考坐标。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None
        try:
            高, 宽 = 屏幕图像.shape[:2]
            if 高 < 120 or 宽 < 240 or len(屏幕图像.shape) < 3:
                return None
            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)

            # 升级详情弹窗的标题栏位于中央上方，颜色偏灰且饱和度低；
            # 这一步用于排除主世界右侧其它红色控件。
            标题栏 = hsv[
                int(高 * 0.035):int(高 * 0.14),
                int(宽 * 0.08):int(宽 * 0.82),
            ]
            if 标题栏.size == 0:
                return None
            低饱和明亮像素 = cv2.inRange(
                标题栏,
                (0, 0, 55),
                (180, 105, 235),
            )
            标题栏支持度 = cv2.countNonZero(低饱和明亮像素) / float(
                标题栏.shape[0] * 标题栏.shape[1]
            )
            if 标题栏支持度 < 0.60:
                return None

            色相 = hsv[:, :, 0]
            红色遮罩 = (
                ((色相 <= 15) | (色相 >= 165))
                & (hsv[:, :, 1] >= 100)
                & (hsv[:, :, 2] >= 100)
            ).astype("uint8")
            # 只看中央弹窗预期的右上角，排除最右侧主世界控件。
            x起点, x终点 = int(宽 * 0.80), int(宽 * 0.95)
            y终点 = int(高 * 0.20)
            区域 = 红色遮罩[:y终点, x起点:x终点]
            if 区域.size == 0:
                return None
            区域 = cv2.morphologyEx(
                区域,
                cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)),
            )
            _, _, 统计, 重心 = cv2.connectedComponentsWithStats(区域, 8)
            候选 = []
            for 序号 in range(1, len(统计)):
                x, y, 方宽, 方高, 面积 = [int(值) for 值 in 统计[序号]]
                全局x = x + x起点
                全局y = y
                中心x, 中心y = [float(值) for 值 in 重心[序号]]
                中心x += x起点
                if not (
                    宽 * 0.83 <= 中心x <= 宽 * 0.925
                    and 高 * 0.025 <= 中心y <= 高 * 0.16
                    and 宽 * 0.025 <= 方宽 <= 宽 * 0.085
                    and 高 * 0.045 <= 方高 <= 高 * 0.14
                    and 面积 >= 方宽 * 方高 * 0.25
                    and 方宽 / max(1, 方高) <= 1.8
                ):
                    continue
                候选.append((面积, 全局x, 全局y, 方宽, 方高, 中心x, 中心y))
            if not 候选:
                return None

            # 主世界活动弹窗的右上角 X 可能同时落在同一几何范围内，
            # 且通常比升级详情 X 更靠右。升级详情的 X 在实际 CoC 布局
            # 约占宽度 0.83；有多个候选时优先这个内侧候选，避免把活动
            # 弹窗的 X 当成升级面板关闭点。单个候选仍保留宽屏兼容范围，
            # 以免固定分辨率测试或主题布局被误拒绝。
            内侧候选 = [项 for 项 in 候选 if 项[5] <= 宽 * 0.86]
            _, _, _, _, _, 中心x, 中心y = max(
                内侧候选 or 候选,
                key=lambda 项: 项[0],
            )
            # 上层所有输入都使用 800×600 参考画布；这里统一换算，
            # 因而 1280×720、1920×1080 等截图仍能点击同一视觉位置。
            return (
                int(round(中心x * 800 / 宽)),
                int(round(中心y * 600 / 高)),
            )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None

    @staticmethod
    def _检测主世界活动弹窗关闭点(屏幕图像) -> tuple[int, int] | None:
        """识别覆盖主世界的活动/奖励弹窗右上角红色 X。

        CoC 会在主世界上方弹出赛季、活动或奖励面板。资源栏和家乡入口
        仍然露在弹窗后面，单靠主页锚点会误以为页面可操作。这里仅接受
        右上区域内带白色 X 的红色方形按钮，并要求同时存在大面积中央面板；
        主世界常驻红色徽标没有白色 X 或面板证据，不会触发。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None
        try:
            高, 宽 = 屏幕图像.shape[:2]
            if 高 < 300 or 宽 < 500 or len(屏幕图像.shape) < 3:
                return None
            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
            色相 = hsv[:, :, 0]
            红色 = (
                ((色相 <= 15) | (色相 >= 165))
                & (hsv[:, :, 1] >= 115)
                & (hsv[:, :, 2] >= 120)
            ).astype(np.uint8)
            x起点, x终点 = int(宽 * 0.78), int(宽 * 0.98)
            y终点 = int(高 * 0.24)
            区域 = 红色[:y终点, x起点:x终点]
            if 区域.size == 0:
                return None
            区域 = cv2.morphologyEx(
                区域,
                cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)),
            )
            _, _, 统计, 重心 = cv2.connectedComponentsWithStats(区域, 8)
            灰度 = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2GRAY)
            候选 = []
            for 序号 in range(1, len(统计)):
                x, y, 方宽, 方高, 面积 = [int(值) for 值 in 统计[序号]]
                中心x, 中心y = [float(值) for 值 in 重心[序号]]
                中心x += x起点
                if not (
                    # 高分辨率/右锚定活动面板的关闭 X 可能贴近屏幕右边缘；
                    # 旧上限 0.96 会把 1280×720 实机的中心 x=1229 排除，
                    # 随后世界切换入口会被活动面板遮挡。
                    宽 * 0.82 <= 中心x <= 宽 * 0.98
                    and 高 * 0.025 <= 中心y <= 高 * 0.20
                    and 宽 * 0.025 <= 方宽 <= 宽 * 0.10
                    and 高 * 0.035 <= 方高 <= 高 * 0.16
                    and 面积 >= 方宽 * 方高 * 0.22
                    and 0.55 <= 方宽 / max(1, 方高) <= 1.8
                ):
                    continue
                左 = max(0, x + x起点)
                上 = max(0, y)
                右 = min(宽, 左 + 方宽)
                下 = min(高, 上 + 方高)
                if 右 <= 左 or 下 <= 上:
                    continue
                灰色块 = 灰度[上:下, 左:右]
                饱和度 = hsv[上:下, 左:右, 1]
                亮白 = (饱和度 < 100) & (灰色块 > 180)
                if int(np.count_nonzero(亮白)) < max(8, int(方宽 * 方高 * 0.015)):
                    continue
                面板区域 = 灰度[
                    int(高 * 0.08):int(高 * 0.88),
                    int(宽 * 0.08):int(宽 * 0.90),
                ]
                if 面板区域.size == 0:
                    continue
                中央亮度 = float(np.mean(面板区域))
                边缘亮度 = float(np.mean(np.concatenate((
                    灰度[:max(1, int(高 * 0.08))].ravel(),
                    灰度[int(高 * 0.92):].ravel(),
                ))))
                # 不同活动主题的面板与主世界对比度可能很低；只用作
                # 辅助证据，红色 X 和白色交叉线仍是必要条件。
                if abs(中央亮度 - 边缘亮度) < 5.0:
                    continue
                if not 像关闭X(屏幕图像, 中心x, 中心y):
                    continue
                候选.append((面积, 中心x, 中心y))
            if not 候选:
                return None
            _, 中心x, 中心y = max(候选, key=lambda 项: 项[0])
            return (
                int(round(中心x * 800 / 宽)),
                int(round(中心y * 600 / 高)),
            )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None

    def _检测主世界建筑详情关闭点(self, 屏幕图像) -> tuple[int, int] | None:
        """识别主世界选中建筑详情面板的安全关闭点。

        实机测试服会在主世界中央保留“取消/立即完成/加速建筑”等建筑
        详情面板。主页攻击按钮仍然可见，但点击会被面板吞掉；这个面板
        不能用 ESC 关闭，因为根页面误发 ESC 可能回到模拟器桌面。只有
        OCR 同时确认详情按钮结构，并在右上角找到红色关闭控件时，才返
        回关闭点；绝不使用底部“立即完成”或宝石坐标。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None
        try:
            高, 宽 = 屏幕图像.shape[:2]
            if 高 < 300 or 宽 < 500 or len(屏幕图像.shape) < 3:
                return None

            # 先做右上角红色关闭 X 轻量视觉预检（仅 76×120 区域），
            # 找不到红 X 直接退出，避免在普通主页反复运行 600×800 全图 OCR。
            x起点, x终点 = int(宽 * 0.90), int(宽 * 0.995)
            y终点 = int(高 * 0.20)
            右上图 = 屏幕图像[:y终点, x起点:x终点]
            if 右上图.size == 0:
                return None
            hsv = cv2.cvtColor(右上图, cv2.COLOR_BGR2HSV)
            色相 = hsv[:, :, 0]
            区域 = (
                ((色相 <= 15) | (色相 >= 165))
                & (hsv[:, :, 1] >= 70)
                & (hsv[:, :, 2] >= 60)
            ).astype("uint8")
            区域 = cv2.morphologyEx(
                区域,
                cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)),
            )
            _, _, 统计, 重心 = cv2.connectedComponentsWithStats(区域, 8)
            # rc246：真关闭钮是红底白叉。只看红色时，熔岩墙、圣诞装饰这类
            # 红色小块也会过关；正在升级的建筑选中后底部恰好有「取消/立即
            # 完成」，于是把 (727,92)/(769,50) 的资源栏当成 X 去点，弹出的
            # 资源提示框盖住黑油数字，读成 2500。实机真 X 框内白色 78~185
            # 像素，假候选为 0。
            灰度 = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2GRAY)
            全图hsv = None
            候选 = []
            for 序号 in range(1, len(统计)):
                x, y, 方宽, 方高, 面积 = [int(值) for 值 in 统计[序号]]
                中心x, 中心y = [float(值) for 值 in 重心[序号]]
                中心x += x起点
                if not (
                    宽 * 0.90 <= 中心x <= 宽 * 0.995
                    and 高 * 0.025 <= 中心y <= 高 * 0.20
                    and 4 <= 方宽 <= 宽 * 0.10
                    and 4 <= 方高 <= 高 * 0.12
                    and 面积 >= 8
                ):
                    continue
                if 全图hsv is None:
                    全图hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
                左x = x起点 + x
                白色X = (
                    (全图hsv[y:y + 方高, 左x:左x + 方宽, 1] < 110)
                    & (灰度[y:y + 方高, 左x:左x + 方宽] > 175)
                )
                if int(np.count_nonzero(白色X)) < max(10, int(方宽 * 方高 * 0.02)):
                    continue
                候选.append((面积, 中心x, 中心y))
            if not 候选:
                return None

            OCR返回 = self.获取OCR引擎()(屏幕图像)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            文本 = "".join(
                self._规范升级弹窗OCR文本(项[1])
                for 项 in (OCR结果 or [])
                if isinstance(项, (list, tuple)) and len(项) > 1
            )
            有取消 = "取消" in 文本
            有立即完成 = any(词 in 文本 for 词 in (
                "立即完成", "立即完成", "加速建筑", "加速建筑工人",
            ))
            if not (有取消 and 有立即完成):
                return None
            _, 中心x, 中心y = max(候选, key=lambda 项: 项[0])
            return (
                int(round(中心x * 800 / 宽)),
                int(round(中心y * 600 / 高)),
            )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None

    部落竞赛页面集合 = frozenset({"部落竞赛面板", "部落竞赛任务详情"})
    部落竞赛标题词 = ("部落竞赛", "部落競賽", "部落競赛", "部落竞賽")
    部落竞赛关闭危险词 = (
        "宝石", "寶石", "购买", "購買", "跳过", "跳過",
        "重置", "加速",
    )

    def _刷新部落竞赛复核截图(self):
        try:
            return self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            return self.op.获取屏幕图像cv(0, 0, 800, 600)

    @staticmethod
    def _部落竞赛关闭点转800坐标(关闭点, 图像) -> tuple[int, int] | None:
        """把识别器返回的原图坐标换算到 800x600 点击坐标并限定在右上角。"""
        if not isinstance(关闭点, (tuple, list)) or len(关闭点) != 2:
            return None
        try:
            x, y = float(关闭点[0]), float(关闭点[1])
        except (TypeError, ValueError):
            return None
        if isinstance(图像, np.ndarray) and 图像.ndim >= 2:
            高, 宽 = 图像.shape[:2]
            if 宽 > 0 and 高 > 0 and (宽, 高) != (800, 600):
                x = x * 800.0 / 宽
                y = y * 600.0 / 高
        坐标 = (int(round(x)), int(round(y)))
        if not (640 <= 坐标[0] <= 780 and 5 <= 坐标[1] <= 110):
            return None
        return 坐标

    def 清理部落竞赛面板(self, 屏幕图像=None) -> bool:
        """非部落竞赛流程时安全关闭残留的部落竞赛面板/任务详情。

        rc154 启动时游戏停在部落竞赛面板：页面识别器已确认面板，但
        活动弹窗关闭器只认“活动”文案，于是直接安全停止。这里只做一件
        事：两帧确认同一面板和同一右上角红 X，OCR 确认竞赛标题且画面
        内没有宝石/购买/跳过/重置/加速字样、中央没有宝石模板，停止事件
        未置位时才点一次 X；点后复核已离开面板才返回 True。绝不点任务
        卡、开始、放弃或奖励。识别不清时返回 False 且不发送输入；点击后
        仍在面板或命中危险字样时同时设置 ``页面恢复失败``。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        if getattr(self, "_部落竞赛面板已确认", False):
            # 部落竞赛任务自己正在操作面板，不能被通用清理器关掉。
            return False
        if getattr(self, "_内存保护已触发", False) or getattr(
            self, "_宝石保护已触发", False
        ):
            return False
        停止事件 = getattr(self, "停止事件", None)

        def 已停止() -> bool:
            return bool(
                停止事件 is not None
                and callable(getattr(停止事件, "is_set", None))
                and 停止事件.is_set()
            )

        if 已停止():
            return False
        try:
            识别器 = self._获取点击页面识别器()
            第一帧 = 屏幕图像 if 屏幕图像 is not None else self._刷新部落竞赛复核截图()
            第一结果 = 识别器.识别(第一帧, 战斗中=False)
            当前页 = str(getattr(第一结果, "页面", "") or "")
            if 当前页 not in self.部落竞赛页面集合:
                return False
            第一关闭点 = self._部落竞赛关闭点转800坐标(
                识别器.定位部落竞赛关闭按钮(第一帧), 第一帧
            )

            # 重新截图确认：页面、关闭点都必须在新帧上复现。
            self.脚本延时(350)
            if 已停止():
                return False
            第二帧 = self._刷新部落竞赛复核截图()
            第二结果 = 识别器.识别(第二帧, 战斗中=False)
            第二页 = str(getattr(第二结果, "页面", "") or "")
            第二关闭点 = self._部落竞赛关闭点转800坐标(
                识别器.定位部落竞赛关闭按钮(第二帧), 第二帧
            )
            if (
                第二页 not in self.部落竞赛页面集合
                or 第一关闭点 is None
                or 第二关闭点 is None
                or abs(第一关闭点[0] - 第二关闭点[0]) > 20
                or abs(第一关闭点[1] - 第二关闭点[1]) > 20
            ):
                self.置脚本状态(
                    f"{当前页}重新截图复核未通过（新帧：{第二页 or '未知'}，"
                    f"关闭点{第一关闭点}/{第二关闭点}），不点击"
                )
                return False

            OCR返回 = self.获取OCR引擎()(第二帧)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            文本 = "".join(
                str(项[1])
                for 项 in (OCR结果 or [])
                if isinstance(项, (list, tuple)) and len(项) > 1
            ).replace(" ", "").replace("\n", "")
            危险词 = next(
                (词 for 词 in self.部落竞赛关闭危险词 if 词 in 文本), None
            )
            if 危险词 is not None:
                self.页面恢复失败 = True
                self.置脚本状态(
                    f"[安全拦截] {第二页}画面出现『{危险词}』，"
                    "禁止点击关闭按钮并保留现场"
                )
                return False
            if not any(词 in 文本 for 词 in self.部落竞赛标题词):
                self.置脚本状态(
                    f"{第二页}未通过竞赛标题 OCR 确认，不点击右上角X"
                )
                return False
            宝石命中, 命中说明 = self._存在中央宝石危险模板(第二帧)
            if 宝石命中:
                self.页面恢复失败 = True
                self._宝石保护已触发 = True
                self.置脚本状态(
                    f"[安全拦截] {第二页}中央出现宝石模板（{命中说明}），"
                    "禁止点击关闭按钮并保留现场"
                )
                return False
            if 已停止():
                return False

            self.置脚本状态(
                f"两帧确认{第二页}，点击右上角红X{第二关闭点[0]},{第二关闭点[1]}关闭；"
                "不点任务卡、开始、放弃、购买或宝石"
            )
            if not self.点击已确认安全按钮(*第二关闭点, 延时=600):
                self.页面恢复失败 = True
                self.置脚本状态(f"{第二页}右上角X点击未执行，停止后续输入")
                return False
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            self._最近点击页面结果 = None

            for 序号 in range(5):
                if 已停止():
                    return False
                if 序号:
                    self.脚本延时(400)
                新画面 = self._刷新部落竞赛复核截图()
                新页面 = str(
                    getattr(识别器.识别(新画面, 战斗中=False), "页面", "") or ""
                )
                if 新页面 not in self.部落竞赛页面集合:
                    self.置脚本状态(
                        f"{第二页}已关闭（当前：{新页面 or '未知'}），交回主页稳定检查"
                    )
                    return True
            self.页面恢复失败 = True
            self.置脚本状态(f"{第二页}点击右上角X后仍未关闭，禁止后续点击")
            return False
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("清理部落竞赛面板", 异常)
            else:
                self.置脚本状态(f"部落竞赛面板清理异常，未继续点击：{异常}")
            return False

    def _活动关闭点新帧复核(self, 关闭点, 关闭说明: str) -> bool:
        """两张新帧都在 ±16px 内复现同一类右上角 X，且页面不是夜世界。"""
        检测 = (
            self._检测主世界建筑详情关闭点
            if 关闭说明 == "主世界建筑详情面板"
            else self._检测主世界活动弹窗关闭点
        )
        for 序号 in range(2):
            if 序号:
                self.脚本延时(350)
            try:
                画面 = self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            if 画面 is None:
                return False
            try:
                结果 = self._获取点击页面识别器().识别(画面, 战斗中=False)
            except Exception:
                记录当前异常()
                return False
            if getattr(结果, "世界", "") == "夜世界" or getattr(结果, "页面", "") in {
                "夜世界主页", "断线弹窗", "战斗中", "战斗结算",
            }:
                return False
            新点 = 检测(画面)
            if (
                新点 is None
                or abs(int(新点[0]) - int(关闭点[0])) > 16
                or abs(int(新点[1]) - int(关闭点[1])) > 16
            ):
                return False
        return True

    def 清理主世界活动弹窗(self, 屏幕图像=None) -> bool:
        """关闭已确认的主世界活动弹窗；识别不清时绝不点击。"""
        self._活动关闭点未复现 = False
        if bool(getattr(self, "_战斗中", False)):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)

            # 活动/建筑面板的几何 X 可能在夜世界或其它页面中出现相似
            # 形状。先用轻量页面识别确认上下文；夜世界、战斗、结算和
            # 未知页一律不把右上角 X 当作“主世界活动弹窗”来点，避免
            # 启动阶段在夜世界反复点击错误坐标而卡死登录检测。
            活动OCR确认 = False
            try:
                页面结果 = self._获取点击页面识别器().识别(
                    屏幕图像,
                    战斗中=False,
                )
                页面不是主世界 = (
                    getattr(页面结果, "页面", "") != "主世界主页"
                    or getattr(页面结果, "世界", "") != "主世界"
                )
                if 页面不是主世界:
                    OCR返回 = self.获取OCR引擎()(屏幕图像)
                    OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
                    活动OCR确认 = self._OCR确认主世界活动弹窗(OCR结果)
                    if not 活动OCR确认:
                        # rc184：断线重连后若传入的是过渡帧或已进入夜世界/星级奖励页，
                        # 标记未复现以便登录阶段继续观察，避免误判“关闭失败”立即停机。
                        if getattr(页面结果, "页面", "") in {
                            "夜世界主页", "战斗星级奖励", "未知",
                        } or getattr(页面结果, "世界", "") == "夜世界":
                            self._活动关闭点未复现 = True
                        return False
                    self.置脚本状态(
                        "轻量页面识别命中升级详情几何特征，但 OCR 确认是活动面板；"
                        "继续执行活动关闭复核"
                    )
            except Exception:
                # 页面识别器不可用时继续使用下面的专用 OCR/几何复核；
                # 不能因为诊断器异常直接发送关闭点击。
                记录当前异常()
                return False

            # 先做轻量关闭点预检：普通主页没有任何活动/建筑关闭点时直接退出，
            # 避免每次检查都对 600×800 主页跑全图英雄详情 OCR。
            关闭点 = self._检测主世界活动弹窗关闭点(屏幕图像)
            关闭说明 = "主世界活动/奖励弹窗"
            if 关闭点 is None:
                关闭点 = self._检测主世界建筑详情关闭点(屏幕图像)
                关闭说明 = "主世界建筑详情面板"
            if 关闭点 is None:
                return False

            # 英雄详情页会同时露出主页 HUD、普通升级结构和红色 X。
            # 它必须留给英雄升级任务处理，不能被主世界通用清理器关掉。
            if self._当前画面是英雄升级详情(屏幕图像):
                self.置脚本状态(
                    "检测到英雄升级详情，交由英雄任务继续处理；"
                    "主世界护栏不关闭、不点击立即完成或宝石"
                )
                return False

            # 英雄详情的 X 关闭后，测试服会短暂保留英雄殿堂列表。该
            # 列表仍露出主世界 HUD，并且右上角可能有一个与面板 X 相似
            # 的红色控件；不能沿用普通活动/建筑面板坐标，否则会点到
            # HUD 或让殿堂列表继续覆盖后续任务。先用同一帧 OCR 确认
            # 新版右侧“建造和英雄”面板遮住旧入口；仅点击面板外实测
            # 的安全海面点收起，禁止 ESC/BACK 和任何升级/宝石卡片。
            def 识别英雄殿堂文字(图像):
                if 图像 is None or not hasattr(图像, "shape"):
                    return ""
                高, 宽 = 图像.shape[:2]
                from 任务流程.世界跳转.新版界面坐标 import 新版建造面板OCR区域, 锚定
                区域左, 区域上, 区域右, 区域下 = 锚定(新版建造面板OCR区域)
                左 = int(宽 * 区域左 / 800)
                上 = int(高 * 区域上 / 600)
                右 = int(宽 * 区域右 / 800)
                下 = int(高 * 区域下 / 600)
                裁剪 = 图像[上:下, 左:右]
                if 裁剪.size == 0:
                    return ""
                OCR返回 = self.获取OCR引擎()(裁剪)
                OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
                return "".join(
                    self._规范升级弹窗OCR文本(项[1])
                    for 项 in (OCR结果 or [])
                    if isinstance(项, (list, tuple)) and len(项) > 1
                )

            try:
                英雄文本 = 识别英雄殿堂文字(屏幕图像)
            except Exception:
                记录当前异常()
                英雄文本 = ""
            # 底层英雄建筑详情卡也会显示“英雄殿堂[等级]”，但没有
            # “建议升级/可使用”列表段；必须命中列表特征才允许再次点
            # 顶部入口，避免把详情卡误判成殿堂列表而反复点击入口。
            英雄面板标题 = any(标题 in 英雄文本 for 标题 in (
                "英雄殿堂", "建筑和英雄", "建造和英雄", "建築和英雄"
            ))
            英雄面板锚点 = any(词 in 英雄文本 for 词 in (
                "建议升级", "可使用", "升级中", "其他升级", "建造升级"
            ))
            英雄殿堂仍在 = 英雄面板标题 and 英雄面板锚点
            if 英雄殿堂仍在:
                self.置脚本状态(
                    "检测到新版英雄侧栏，使用面板外安全点收起；"
                    "禁止点击右上角相似控件、立即完成和宝石"
                )
                from 任务流程.世界跳转.新版界面坐标 import 建造面板外侧安全点, 锚定
                if not self.点击已确认安全按钮(*锚定(建造面板外侧安全点), 延时=700):
                    self.页面恢复失败 = True
                    self.置脚本状态(
                        "英雄侧栏外侧安全收起未通过复核，禁止继续点击"
                    )
                    return False
                清理缓存 = getattr(self.op, "清理截图缓存", None)
                if callable(清理缓存):
                    清理缓存()
                for _ in range(6):
                    self.脚本延时(250)
                    try:
                        try:
                            新画面 = self.op.获取屏幕图像cv(
                                0, 0, 800, 600, 强制刷新=True
                            )
                        except TypeError:
                            新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                        新文本 = 识别英雄殿堂文字(新画面)
                        新标题 = any(标题 in 新文本 for 标题 in (
                            "英雄殿堂", "建筑和英雄", "建造和英雄", "建築和英雄"
                        ))
                        新锚点 = any(词 in 新文本 for 词 in (
                            "建议升级", "可使用", "升级中", "其他升级", "建造升级"
                        ))
                        新殿堂仍在 = 新标题 and 新锚点
                        if not 新殿堂仍在:
                            self.置脚本状态(
                            "新版英雄侧栏已安全收起"
                            )
                            return True
                    except Exception as 异常:
                        self.置脚本状态(
                            f"英雄殿堂关闭后复核失败，继续等待新画面：{异常}"
                        )
                self.页面恢复失败 = True
                self.置脚本状态(
                    "英雄侧栏外侧安全收起后仍可见，禁止后续点击"
                )
                return False
            # rc183 实机 H183D：断线重载后传入的是载入过渡帧，X 判定在旧帧上，
            # 实际点击时游戏已进入夜世界主页，(708,108) 落在宝石栏 → 打开商店。
            # 点击前必须两张新帧在同一位置复现同一类 X，且不是夜世界。
            if not self._活动关闭点新帧复核(关闭点, 关闭说明):
                # 未发送任何输入：标记给调用方“继续观察”，不能当作关闭失败而停机。
                self._活动关闭点未复现 = True
                self.置脚本状态(
                    f"{关闭说明}右上角X未在两张新帧同一位置复现（或已是夜世界），"
                    "拒绝点击，重新识别"
                )
                return False
            # rc184：同坐标连续关闭节流保护，避免断线重连后活动弹窗反复点同一
            # 右上角 X（如 708,108）4–5 次落到下方宝石/资源栏误开商店。
            现在时间 = time.monotonic()
            关闭记录 = [
                项 for 项 in (getattr(self, "_活动弹窗关闭点击记录", None) or [])
                if 现在时间 - 项[0] <= 20.0
            ]
            同点次数 = sum(
                1 for _, 旧x, 旧y in 关闭记录
                if abs(旧x - 关闭点[0]) <= 16 and abs(旧y - 关闭点[1]) <= 16
            )
            if 同点次数 >= 3:
                self._活动关闭点未复现 = True
                self.置脚本状态(
                    f"{关闭说明}右上角X（{关闭点[0]},{关闭点[1]}）20秒内已点击{同点次数}次仍未消失，"
                    "停止重复点击以防误触底层资源/商店栏"
                )
                return False
            self.置脚本状态(
                f"检测到{关闭说明}，安全关闭右上角X：{关闭点[0]},{关闭点[1]}"
            )
            if not self.点击已确认安全按钮(
                关闭点[0], 关闭点[1], 延时=260
            ):
                self.页面恢复失败 = True
                self.置脚本状态("活动弹窗关闭输入未通过安全复核，禁止继续点击")
                return False
            关闭记录.append((time.monotonic(), 关闭点[0], 关闭点[1]))
            self._活动弹窗关闭点击记录 = 关闭记录
            清理缓存 = getattr(self.op, "清理截图缓存", None)
            if callable(清理缓存):
                清理缓存()
            return True
        except Exception as 异常:
            self.页面恢复失败 = True
            self.置脚本状态(f"活动弹窗关闭失败，禁止继续点击：{异常}")
            return False

    def 清理选择卡片弹窗(self, 屏幕图像=None) -> bool:
        """关闭已确认的选择卡片弹窗，并确认回到安全主页（主世界/夜世界）或断线恢复页。

        测试服的超级部队选择卡片会覆盖主世界 HUD，不能复用普通
        活动弹窗清理器：后者要求当前页已经是主世界。这里先由页面
        识别器确认“中央红色卡片 + 右上角白色 X”，只点击该 X，禁止
        点击卡片、购买、确认或任何宝石入口。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        if getattr(self, "_内存保护已触发", False):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            识别器 = self._获取点击页面识别器()
            页面结果 = 识别器.识别(屏幕图像, 战斗中=False)
            if getattr(页面结果, "页面", "") != "选择卡片弹窗":
                return False
            关闭点 = 识别器.定位选择卡片弹窗关闭按钮(屏幕图像)
            if 关闭点 is None:
                self.页面恢复失败 = True
                self.置脚本状态(
                    "已识别选择卡片弹窗但未确认安全关闭X，禁止继续点击"
                )
                return False
            self.置脚本状态(
                f"检测到选择卡片弹窗，安全关闭右上角X：{关闭点[0]},{关闭点[1]}；"
                "禁止点击卡片、商店和宝石"
            )
            if not self.点击已确认安全按钮(
                关闭点[0], 关闭点[1], 延时=260
            ):
                self.页面恢复失败 = True
                self.置脚本状态(
                    "选择卡片弹窗关闭输入未通过安全复核，禁止继续点击"
                )
                return False
            清理缓存 = getattr(self.op, "清理截图缓存", None)
            if callable(清理缓存):
                清理缓存()
            for _ in range(8):
                self.脚本延时(220)
                try:
                    try:
                        新画面 = self.op.获取屏幕图像cv(
                            0, 0, 800, 600, 强制刷新=True
                        )
                    except TypeError:
                        新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                    新结果 = 识别器.识别(新画面, 战斗中=False)
                    if getattr(新结果, "页面", "") == "断线弹窗":
                        # 关闭测试服卡片后可能先出现连接中断提示；卡片
                        # 已经安全关闭，此时交给登录流程的断线恢复器，
                        # 不再把断线页误判为“卡片关闭失败”。
                        self._点击识别截图 = None
                        self._点击识别截图时间 = 0.0
                        self.置脚本状态(
                            "选择卡片弹窗已关闭，但画面出现断线弹窗；"
                            "交给登录恢复流程处理"
                        )
                        return True
                    回到世界 = 是安全主页结果(
                        新结果,
                        主世界最低可信度=0.50,
                        夜世界最低可信度=0.70,
                    )
                    if 回到世界:
                        self._点击识别截图 = None
                        self._点击识别截图时间 = 0.0
                        self.置脚本状态(
                            f"选择卡片弹窗已安全关闭，已确认回到{回到世界}主页"
                        )
                        return True
                    if getattr(新结果, "页面", "") == "选择卡片弹窗":
                        continue
                except Exception as 异常:
                    self.置脚本状态(
                        f"选择卡片弹窗关闭后复核失败，继续等待新画面：{异常}"
                    )
            self.页面恢复失败 = True
            self.置脚本状态(
                "选择卡片弹窗关闭后未确认回到主世界或夜世界主页，禁止后续点击"
            )
            return False
        except Exception as 异常:
            self.页面恢复失败 = True
            self.置脚本状态(f"选择卡片弹窗清理失败，禁止继续点击：{异常}")
            return False

    @staticmethod
    def _规范宝箱领奖OCR文本(文本: str) -> str:
        """规范宝箱领奖页 OCR 字形（繁简统一、容错 續/績）。"""
        转换 = str.maketrans({
            "續": "续", "繼": "继", "績": "续",
            "寶": "宝", "購": "购", "買": "买",
            "禮": "礼", "萬": "万", "億": "亿",
        })
        return "".join(str(文本 or "").translate(转换).split()).lower()

    @classmethod
    def _校验宝箱领奖页OCR(
        cls,
        图像: np.ndarray,
        OCR结果,
        继续点: tuple[int, int],
    ) -> tuple[bool, str]:
        """校验宝箱领奖页 OCR：拒绝宝石/商店危险词，且确认底部居中存在“继续/繼續”。"""
        if not isinstance(图像, np.ndarray) or 图像.ndim < 2 or 图像.size == 0:
            return False, "无效图像"
        高, 宽 = 图像.shape[:2]
        项目 = [
            项 for 项 in (OCR结果 or [])
            if isinstance(项, (list, tuple)) and len(项) >= 2
        ]
        for 项 in 项目:
            规范文本 = cls._规范宝箱领奖OCR文本(项[1])
            for 危险词 in cls.宝箱领奖危险词:
                if _规范商店危险文本(危险词) in _规范商店危险文本(项[1]) or 危险词 in 规范文本:
                    return False, f"命中危险词:{危险词}"
            商店命中 = 匹配领奖页危险词(项[1])
            if 商店命中 is not None:
                return False, f"命中危险词:{商店命中}"

        for 项 in 项目:
            规范文本 = cls._规范宝箱领奖OCR文本(项[1])
            if not any(词 in 规范文本 for 词 in cls.宝箱领奖继续词):
                continue
            框 = cls._解析升级弹窗OCR框(项)
            if 框 is None:
                continue
            x1, y1, x2, y2 = 框
            中心x = (x1 + x2) / 2.0 * 800.0 / max(1, 宽)
            中心y = (y1 + y2) / 2.0 * 600.0 / max(1, 高)
            if (
                260.0 <= 中心x <= 540.0
                and 440.0 <= 中心y <= 575.0
                and abs(中心x - 继续点[0]) <= 80.0
                and abs(中心y - 继续点[1]) <= 45.0
            ):
                return True, f"OCR确认:{规范文本}"
        return False, "未确认底部居中继续文字"

    def 标记过渡画面保护(self, 原因: str = "", 时长秒: float = 2.0) -> None:
        """登记弹窗关闭、重连切屏、选墙拉近后的短过渡窗口（供宝石双帧防抖参考）。"""
        try:
            时长 = max(0.5, min(5.0, float(时长秒)))
        except (TypeError, ValueError):
            时长 = 2.0
        截止 = time.monotonic() + 时长
        旧截止 = float(getattr(self, "_过渡保护截止时间", 0.0) or 0.0)
        if 截止 >= 旧截止:
            self._过渡保护截止时间 = 截止
            self._过渡保护原因 = str(原因 or "")

    def _是否处于过渡保护窗口(self) -> tuple[bool, str]:
        截止 = float(getattr(self, "_过渡保护截止时间", 0.0) or 0.0)
        if 截止 > 0.0 and time.monotonic() < 截止:
            return True, str(getattr(self, "_过渡保护原因", "") or "过渡窗口")
        return False, ""

    def _存在中央宝石危险模板(self, 屏幕图像) -> tuple[bool, str]:
        """检测中央弹窗区域的宝石/商店危险模板，不触发输入或 ESC。"""
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 3 or 屏幕图像.size == 0:
            return False, ""
        获取识图 = getattr(self, "获取模板识别器", None)
        if not callable(获取识图):
            return False, ""
        识图引擎 = 获取识图()
        if 识图引擎 is None or not callable(getattr(识图引擎, "_安全加载模板", None)):
            return False, ""
        高, 宽 = 屏幕图像.shape[:2]
        区域左, 区域上 = 180, 130
        区域右, 区域下 = min(宽, 620), min(高, 450)
        if 区域右 <= 区域左 or 区域下 <= 区域上:
            return False, ""
        危险区域 = 屏幕图像[区域上:区域下, 区域左:区域右]
        中央命中列表 = []
        for 模板 in ("宝石.bmp", "宝石1.bmp"):
            命中, 坐标 = self._多尺度匹配宝石图标(
                识图引擎,
                危险区域,
                模板,
                比例列表=(0.80, 1.00),
            )
            if 命中:
                中央命中列表.append((模板, (int(坐标[0]) + 区域左, int(坐标[1]) + 区域上)))
        for 模板 in ("宝石2.bmp", "宝石3.bmp"):
            命中, 坐标 = self._多尺度匹配宝石图标(
                识图引擎,
                危险区域,
                模板,
                比例列表=(1.00,),
            )
            if 命中:
                中央命中列表.append((模板, (int(坐标[0]) + 区域左, int(坐标[1]) + 区域上)))
        for _参考模板, 参考坐标 in 中央命中列表:
            同区域命中 = [
                项 for 项 in 中央命中列表
                if abs(项[1][0] - 参考坐标[0]) <= 28
                and abs(项[1][1] - 参考坐标[1]) <= 28
            ]
            if len(同区域命中) >= 2:
                return True, f"{'、'.join(项[0] for 项 in 同区域命中)}@{参考坐标[0]},{参考坐标[1]}"
        return False, ""

    def 清理宝箱领奖页(self, 屏幕图像=None) -> bool:
        """安全收起已确认的宝箱/魔法零食领奖全屏页。

        必须同时满足：
        1. 页面识别器确认页面为 ``宝箱领奖页`` 并定位到底部居中绿色按钮；
        2. 中央宝石模板零命中；
        3. OCR 未出现任何宝石/购买/商店等危险词，且底部居中按钮区确认存在“继续/繼續”文字；
        4. 单轮及累计连续点击严格受限于 ``宝箱领奖最多点击次数``（默认 3 次），点击后强制
           复核是否已安全退出领奖页。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        if getattr(self, "_内存保护已触发", False):
            return False
        if getattr(self, "_正在清理宝箱领奖页", False):
            return False

        上限 = max(1, int(getattr(self, "宝箱领奖最多点击次数", 3) or 3))
        if int(getattr(self, "_宝箱领奖连续点击次数", 0) or 0) >= 上限:
            self.页面恢复失败 = True
            self.置脚本状态(
                f"宝箱领奖页安全点击已达上限（{上限}次），禁止继续盲点，保留当前画面"
            )
            return False

        self._正在清理宝箱领奖页 = True
        try:
            识别器 = self._获取点击页面识别器()
            首次用入参 = 屏幕图像 is not None
            while int(getattr(self, "_宝箱领奖连续点击次数", 0) or 0) < 上限:
                停止事件 = getattr(self, "停止事件", None)
                if 停止事件 is not None and 停止事件.is_set():
                    return False
                if 首次用入参:
                    当前图像 = 屏幕图像
                    首次用入参 = False
                else:
                    try:
                        当前图像 = self.op.获取屏幕图像cv(
                            0, 0, 800, 600, 强制刷新=True
                        )
                    except TypeError:
                        当前图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)

                页面结果 = 识别器.识别(当前图像, 战斗中=False)
                当前页 = str(getattr(页面结果, "页面", "") or "")
                if 当前页 != "宝箱领奖页":
                    if int(getattr(self, "_宝箱领奖连续点击次数", 0) or 0) == 0:
                        return False
                    当前可信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
                    if 当前页 in {"主世界主页", "夜世界主页"} and 当前可信度 >= 0.70:
                        self._最近点击页面结果 = 页面结果
                        self._宝箱领奖连续点击次数 = 0
                        self.页面恢复失败 = False
                        self.置脚本状态(f"宝箱领奖页已收起并确认回到{当前页}")
                        return True
                    self.页面恢复失败 = True
                    self.置脚本状态(f"宝箱领奖页点击继续后状态变为{当前页 or '未知'}，未确认主页")
                    return False

                继续点 = 识别器.定位宝箱领奖继续按钮(当前图像)
                if 继续点 is None:
                    self.页面恢复失败 = True
                    self.置脚本状态("已识别宝箱领奖页但未确认底部居中继续按钮，禁止盲点")
                    return False

                宝石命中, 命中说明 = self._存在中央宝石危险模板(当前图像)
                if 宝石命中:
                    self.页面恢复失败 = True
                    self._宝石保护已触发 = True
                    self.置脚本状态(
                        f"[安全拦截] 宝箱领奖页检测到中央宝石危险模板（{命中说明}），"
                        "禁止点击继续按钮"
                    )
                    return False

                try:
                    OCR返回 = self.获取OCR引擎()(当前图像)
                    OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
                except Exception as 异常:
                    if self.是否内存异常(异常):
                        self.触发内存保护("宝箱领奖页OCR", 异常)
                    else:
                        self.页面恢复失败 = True
                        self.置脚本状态(f"宝箱领奖页OCR失败，拒绝盲点继续按钮：{异常}")
                    return False

                校验通过, 校验原因 = self._校验宝箱领奖页OCR(当前图像, OCR结果, 继续点)
                if not 校验通过:
                    self.页面恢复失败 = True
                    self.置脚本状态(
                        f"[安全拦截] 宝箱领奖页未通过OCR安全校验（{校验原因}），"
                        "禁止点击任何按钮"
                    )
                    return False

                停止事件 = getattr(self, "停止事件", None)
                if 停止事件 is not None and 停止事件.is_set():
                    return False

                当前次数 = int(getattr(self, "_宝箱领奖连续点击次数", 0) or 0) + 1
                self._宝箱领奖连续点击次数 = 当前次数
                self.置脚本状态(
                    f"检测到宝箱领奖页，OCR已确认繼續按钮，执行第{当前次数}/{上限}次安全点击："
                    f"{继续点[0]},{继续点[1]}"
                )
                if not self.点击已确认安全按钮(继续点[0], 继续点[1], 延时=450):
                    self.页面恢复失败 = True
                    self.置脚本状态("宝箱领奖页继续按钮输入未通过安全复核，禁止继续点击")
                    return False

                清理缓存 = getattr(self.op, "清理截图缓存", None)
                if callable(清理缓存):
                    清理缓存()
                self._点击识别截图 = None
                self._点击识别截图时间 = 0.0

                继续下一轮领奖 = False
                for 复核序号 in range(6):
                    停止事件 = getattr(self, "停止事件", None)
                    if 停止事件 is not None and 停止事件.is_set():
                        return False
                    self.脚本延时(250)
                    try:
                        try:
                            新画面 = self.op.获取屏幕图像cv(
                                0, 0, 800, 600, 强制刷新=True
                            )
                        except TypeError:
                            新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                        新结果 = 识别器.识别(新画面, 战斗中=False)
                        新页面 = str(getattr(新结果, "页面", "") or "")
                        新置信度 = float(getattr(新结果, "可信度", 0.0) or 0.0)
                        if 新页面 in {"主世界主页", "夜世界主页"} and 新置信度 >= 0.70:
                            self._最近点击页面结果 = 新结果
                            self._宝箱领奖连续点击次数 = 0
                            self.页面恢复失败 = False
                            self.置脚本状态(
                                f"宝箱领奖页已安全点击继续，已确认回到{新页面}"
                            )
                            return True
                        if 新页面 in {
                            "断线弹窗", "选择卡片弹窗", "升级详情弹窗",
                            "圣水车弹窗", "活动弹窗", "部落竞赛面板", "部落竞赛任务详情",
                            "战斗星级奖励", "多按钮弹窗",
                        }:
                            self._最近点击页面结果 = 新结果
                            self._宝箱领奖连续点击次数 = 0
                            self.置脚本状态(
                                f"宝箱领奖页已安全点击继续，后续界面为{新页面}"
                            )
                            return True
                        if 新页面 == "宝箱领奖页" and 复核序号 >= 2:
                            继续下一轮领奖 = True
                            break
                    except Exception as 异常:
                        self.置脚本状态(f"宝箱领奖页点击后复核异常：{异常}")
                if 继续下一轮领奖:
                    continue
                self.页面恢复失败 = True
                self.置脚本状态("宝箱领奖页点击继续后未确认回到主页，禁止继续点击")
                return False

            self.页面恢复失败 = True
            self.置脚本状态(
                f"宝箱领奖页安全点击已达上限（{上限}次），停止继续点击，保留当前画面"
            )
            return False
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("清理宝箱领奖页", 异常)
            else:
                self.页面恢复失败 = True
                self.置脚本状态(f"宝箱领奖页安全清理异常，禁止继续点击：{异常}")
            return False
        finally:
            self._正在清理宝箱领奖页 = False

    @classmethod
    def _解析零食提示弹窗OCR(cls, 屏幕图像, OCR结果) -> dict[str, Any]:
        """解析新版 2★/5★ 零食包与登录 24h 自动生效提示弹窗 OCR。

        硬安全红线：
        - 命中任何宝石/购买/礼包/通行证/免费等 A2 危险词时，一律拦截拒绝点击；
        - 严禁点击「确定/確定/OK/使用/立即使用/确认使用/激活/兑换/领取并使用/出售/丢弃」等确认或消耗动作按钮；
        - 仅允许返回右上角关闭 X 或底部整词匹配的「取消/关闭」安全关闭坐标。
        """
        from 任务流程.建筑升级.升级安全识别 import 匹配商店付费危险词, _规范文本

        高, 宽 = (600, 800)
        if isinstance(屏幕图像, np.ndarray) and 屏幕图像.ndim >= 2 and 屏幕图像.size:
            高, 宽 = 屏幕图像.shape[:2]
        项目 = [
            项 for 项 in (OCR结果 or [])
            if isinstance(项, (list, tuple)) and len(项) >= 2
        ]
        if not 项目:
            return {"命中": False, "可安全关闭": False, "原因": "OCR为空", "关闭点": None}

        规范文本列表 = [_规范文本(项[1]) for 项 in 项目]
        合并文本 = "".join(规范文本列表)
        识别词 = tuple(_规范文本(词) for 词 in (getattr(cls, "零食弹窗识别词", ()) or ()) if _规范文本(词))
        if not any(词 in 合并文本 for 词 in 识别词):
            return {"命中": False, "可安全关闭": False, "原因": "未命中零食弹窗特征词", "关闭点": None}

        # rc184：夜世界/主世界「战斗星级奖励」弹窗可能包含「胜利之星奖励」或
        # 背景右下角「商店」按钮。若画面仅含星级奖励文案而不含任何明确零食关键词，
        # 不应按零食弹窗拦截，交由星级奖励专用安全流程处理（绝不削弱真实零食弹窗的硬危险词防线）。
        明确零食词 = (
            "零食", "糕点", "糕點", "切片", "自动生效", "自動生效",
            "battlebake", "clancastlecake", "magicsnack",
        )
        if (
            not any(_规范文本(词) in 合并文本 for 词 in 明确零食词)
            and any(_规范文本(词) in 合并文本 for 词 in ("战斗星级奖励", "戰鬥星級獎勵", "星级奖励", "星級獎勵"))
        ):
            return {
                "命中": False,
                "可安全关闭": False,
                "原因": "属于战斗星级奖励弹窗，非零食提示弹窗",
                "关闭点": None,
            }

        硬危险词 = (
            "宝石", "寶石", "购买", "購買", "礼包", "禮包", "特惠",
            "通行证", "通行證", "月卡", "充值", "儲值", "商店",
            "免费", "免費", "加速", "补足", "補足", "重置",
        )
        for 文本 in 规范文本列表:
            if not 文本:
                continue
            for 词 in 硬危险词:
                规范词 = _规范文本(词)
                if 规范词 and 规范词 in 文本:
                    return {
                        "命中": True,
                        "可安全关闭": False,
                        "原因": f"命中硬危险词:{词}",
                        "关闭点": None,
                    }
            商店词 = 匹配商店付费危险词(文本)
            if 商店词:
                return {
                    "命中": True,
                    "可安全关闭": False,
                    "原因": f"命中商店付费危险词:{商店词}",
                    "关闭点": None,
                }

        禁点词 = tuple(_规范文本(词) for 词 in (getattr(cls, "零食弹窗禁点动作词", ()) or ()) if _规范文本(词))
        安全词集合 = {
            _规范文本(词)
            for 词 in (getattr(cls, "零食弹窗安全关闭词", ()) or ())
            if _规范文本(词)
        }
        # 无论外部配置如何，硬编码兜底严禁把确认/消耗词当作安全关闭按钮
        禁止安全词 = {
            "确定", "確定", "ok", "确认", "確認", "继续", "繼續", "好的", "知道了",
            "continue", "use", "activate", "redeem",
        }
        安全词集合 -= 禁止安全词

        def _取中心(项) -> tuple[int, int] | None:
            try:
                框 = 项[0]
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                if not xs or not ys:
                    return None
                return round((min(xs) + max(xs)) / 2.0), round((min(ys) + max(ys)) / 2.0)
            except (TypeError, ValueError, IndexError):
                return None

        禁点坐标列表 = []
        关闭X候选 = []
        安全按钮候选 = []
        for 项, 文本 in zip(项目, 规范文本列表):
            if not 文本:
                continue
            中心 = _取中心(项)
            if 中心 is None:
                continue
            x, y = 中心
            if 文本 in 禁止安全词 or any(词 in 文本 for 词 in 禁点词):
                禁点坐标列表.append((x, y, 文本))
                continue
            if 文本 in {"x", "×", "✕", "✖", "关闭", "關閉"} and x >= 宽 * 0.60 and y <= 高 * 0.42:
                关闭X候选.append((x, y))
                continue
            # 严格整词匹配取消/关闭，杜绝子串误命中
            if 文本 in 安全词集合 and y >= 高 * 0.48:
                安全按钮候选.append((x, y, 文本))

        def _远离禁点(x: int, y: int) -> bool:
            return all(abs(x - 禁x) > 35 or abs(y - 禁y) > 25 for 禁x, 禁y, _ in 禁点坐标列表)

        for x, y in 关闭X候选:
            if _远离禁点(x, y):
                return {"命中": True, "可安全关闭": True, "原因": "右上关闭X", "关闭点": (x, y)}
        for x, y, 文本 in 安全按钮候选:
            if _远离禁点(x, y):
                return {"命中": True, "可安全关闭": True, "原因": f"安全关闭按钮:{文本}", "关闭点": (x, y)}

        原因 = "仅检测到确认/消耗动作按钮，无安全取消或关闭X" if 禁点坐标列表 else "未定位到明确取消或关闭X按钮"
        return {"命中": True, "可安全关闭": False, "原因": 原因, "关闭点": None}

    def 清理零食提示弹窗(self, 屏幕图像=None) -> bool:
        """安全关闭新版 2★/5★ 零食包弹窗或登录 24h 魔法零食自动生效提示。

        严格四重安全门：
        1. 重入保护 + 单轮最多尝试 2 次；
        2. 中央宝石模板零命中；
        3. OCR 排除 A2 危险词及「使用/立即使用/激活/兑换/出售」等消耗动作；
        4. 仅点击已定位的右上角 X 或底部「确定/继续/知道了/好的」，点击后复核弹窗消失。
        """
        if getattr(self, "_正在清理零食提示弹窗", False):
            return False
        上限 = int(getattr(self, "零食弹窗最大安全关闭次数", 2) or 2)
        已尝试 = int(getattr(self, "_零食提示弹窗安全关闭次数", 0) or 0)
        if 已尝试 >= 上限:
            self.置脚本状态(f"零食提示弹窗安全关闭已达上限（{上限}次），保留当前画面")
            return False
        self._正在清理零食提示弹窗 = True
        try:
            当前图像 = 屏幕图像
            if 当前图像 is None:
                op = getattr(self, "op", None)
                获取图 = getattr(op, "获取屏幕图像cv", None)
                if callable(获取图):
                    try:
                        当前图像 = 获取图(0, 0, 800, 600, 强制刷新=True)
                    except TypeError:
                        当前图像 = 获取图(0, 0, 800, 600)
            if not isinstance(当前图像, np.ndarray) or 当前图像.ndim < 2 or not 当前图像.size:
                return False

            # 战斗星级奖励弹窗交由专用安全确认流程处理，不在此处误拦截。
            获取识别器 = getattr(self, "_获取点击页面识别器", None)
            if callable(获取识别器):
                try:
                    页面结果 = 获取识别器().识别(当前图像, 战斗中=False)
                    if getattr(页面结果, "页面", "") == "战斗星级奖励":
                        return False
                except Exception:
                    记录当前异常()

            检查宝石 = getattr(self, "_匹配中央宝石危险模板", None)
            if callable(检查宝石):
                命中说明 = 检查宝石(当前图像)
                if 命中说明:
                    self.置脚本状态(f"[安全拦截] 零食提示弹窗检测到中央宝石危险模板（{命中说明}），禁止点击")
                    return False

            OCR引擎 = self.获取OCR引擎()
            OCR返回 = OCR引擎(当前图像)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            解析 = self._解析零食提示弹窗OCR(当前图像, OCR结果)
            if not 解析.get("命中"):
                return False
            if not 解析.get("可安全关闭") or 解析.get("关闭点") is None:
                self.置脚本状态(
                    f"[安全拦截] 零食提示弹窗拒绝点击（{解析.get('原因', '未知原因')}），保留现场"
                )
                return False

            关闭x, 关闭y = 解析["关闭点"]
            self._零食提示弹窗安全关闭次数 = 已尝试 + 1
            self.置脚本状态(
                f"检测到零食提示弹窗，执行第{self._零食提示弹窗安全关闭次数}/{上限}次安全关闭"
                f"（{解析.get('原因')} @ {关闭x},{关闭y}）"
            )
            点击安全 = getattr(self, "点击已确认安全按钮", None)
            if callable(点击安全):
                点击结果 = 点击安全(int(关闭x), int(关闭y), 延时=500)
            else:
                点击结果 = self.点击(int(关闭x), int(关闭y), 延时=500, 是否精确点击=True)
            if 点击结果 is False:
                self.置脚本状态("零食提示弹窗安全关闭点击被安全层拒绝，保留现场")
                return False

            # 点击后用新帧复核弹窗已消失
            op = getattr(self, "op", None)
            获取图 = getattr(op, "获取屏幕图像cv", None)
            if callable(获取图):
                try:
                    复核图像 = 获取图(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    复核图像 = 获取图(0, 0, 800, 600)
                if isinstance(复核图像, np.ndarray) and 复核图像.size:
                    复核返回 = OCR引擎(复核图像)
                    复核结果 = 复核返回[0] if isinstance(复核返回, tuple) else 复核返回
                    复核解析 = self._解析零食提示弹窗OCR(复核图像, 复核结果)
                    if not 复核解析.get("命中"):
                        self._零食提示弹窗安全关闭次数 = 0
                        self.置脚本状态("零食提示弹窗已安全关闭并复核消失")
                        return True
                    self.置脚本状态("零食提示弹窗关闭后仍未消失，停止连点")
                    return False
            self._零食提示弹窗安全关闭次数 = 0
            return True
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("清理零食提示弹窗", 异常)
            self.置脚本状态(f"零食提示弹窗安全清理异常，禁止继续点击：{异常}")
            return False
        finally:
            self._正在清理零食提示弹窗 = False

    def 清理敲宝箱页(self, 屏幕图像=None) -> bool:
        """在确认处于敲宝箱页时安全调用奖励宝箱开箱流程（带重入锁与次数上限）。"""
        if bool(getattr(self, "_战斗中", False)):
            return False
        if getattr(self, "_内存保护已触发", False):
            return False
        if getattr(self, "_宝石保护已触发", False):
            return False
        if getattr(self, "_正在开启奖励宝箱", False):
            return False
        停止事件 = getattr(self, "停止事件", None)
        if (
            停止事件 is not None
            and callable(getattr(停止事件, "is_set", None))
            and 停止事件.is_set()
        ):
            return False

        上限 = max(1, int(getattr(self, "敲宝箱最多尝试次数", 3) or 3))
        if int(getattr(self, "_敲宝箱连续尝试次数", 0) or 0) >= 上限:
            self.页面恢复失败 = True
            self.置脚本状态(
                f"敲宝箱页安全处理已达上限（{上限}次），禁止继续点击，保留当前画面"
            )
            return False

        from 任务流程.主世界打鱼 import 奖励宝箱

        当前图像 = 屏幕图像
        if 当前图像 is None:
            取图 = getattr(getattr(self, "op", None), "获取屏幕图像cv", None)
            if not callable(取图):
                return False
            try:
                try:
                    当前图像 = 取图(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    当前图像 = 取图(0, 0, 800, 600)
            except Exception as 异常:
                if self.是否内存异常(异常):
                    self.触发内存保护("清理敲宝箱页截图", 异常)
                else:
                    self.置脚本状态(f"敲宝箱页截图失败，禁止盲点：{异常}")
                return False
        if 奖励宝箱.识别宝箱页(当前图像) is None:
            return False

        self._敲宝箱连续尝试次数 = int(getattr(self, "_敲宝箱连续尝试次数", 0) or 0) + 1
        try:
            已开箱 = bool(奖励宝箱.开启奖励宝箱(self))
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("清理敲宝箱页", 异常)
            else:
                self.页面恢复失败 = True
                self.置脚本状态(f"敲宝箱页安全清理异常，禁止继续点击：{异常}")
            return False
        finally:
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            self._最近点击页面结果 = None

        if (
            停止事件 is not None
            and callable(getattr(停止事件, "is_set", None))
            and 停止事件.is_set()
        ):
            return False
        if 已开箱:
            self._敲宝箱连续尝试次数 = 0
            self.页面恢复失败 = False
            self.置脚本状态("敲宝箱页已安全开启并回到主世界")
            return True
        self.页面恢复失败 = True
        self.置脚本状态("敲宝箱页未能完成安全开箱或未确认回到主页，禁止继续点击")
        return False

    def 关闭军队配置页(self, 屏幕图像=None) -> bool:
        """关闭已确认的军队配置页，并连续确认已经回到主世界。

        军队配置页本身没有主世界主页锚点，但右上角的红色 ``X`` 与
        活动弹窗相同。不能直接复用 ``清理主世界活动弹窗``，因为它会
        先要求页面已经是主世界主页，导致启动时手动打开军队页时永远
        安全停住。调用方必须先通过军队配置页攻击按钮和中央面板确认；
        本方法只允许点击已确认的右上角 X，绝不发送 ESC/BACK，也不触
        碰底部攻击、强化、商店或宝石按钮。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)

            # 由进攻入口的同一套视觉规则确认中央军队面板与右下攻击
            # 按钮，防止把普通页面右上角的红色控件当成关闭目标。
            from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
            检测器 = 打开进攻页面任务.__new__(打开进攻页面任务)
            if 检测器._检测攻击按钮(屏幕图像) is None:
                return False
            关闭点 = self._检测主世界活动弹窗关闭点(屏幕图像)
            if 关闭点 is None:
                return False
            self.置脚本状态(
                f"已确认军队配置页，安全点击右上角关闭X：{关闭点[0]},{关闭点[1]}"
            )
            if not self.点击已确认安全按钮(
                关闭点[0], 关闭点[1], 延时=320
            ):
                self.页面恢复失败 = True
                self.置脚本状态("军队配置页关闭输入未通过安全复核，禁止继续点击")
                return False
            清理缓存 = getattr(self.op, "清理截图缓存", None)
            if callable(清理缓存):
                清理缓存()

            # 关闭后只接受连续的主世界主页证据；过渡帧、未知页和夜世界
            # 均不能算关闭成功，也不再发送第二个盲点。
            for _ in range(6):
                try:
                    新画面 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                结果 = self._获取点击页面识别器().识别(
                    新画面,
                    战斗中=False,
                )
                if (
                    getattr(结果, "页面", "") == "主世界主页"
                    and getattr(结果, "世界", "") == "主世界"
                    and float(getattr(结果, "可信度", 0.0) or 0.0) >= 0.50
                ):
                    self.置脚本状态(
                        f"军队配置页已关闭，连续确认回到主世界（{结果.摘要()}）"
                    )
                    return True
                self.脚本延时(250)
            self.页面恢复失败 = True
            self.置脚本状态("军队配置页已点击关闭但未确认回到主世界，禁止继续点击")
            return False
        except Exception as 异常:
            self.页面恢复失败 = True
            self.置脚本状态(f"军队配置页安全关闭失败，禁止继续点击：{异常}")
            return False

    @staticmethod
    def _OCR确认升级详情页(OCR结果) -> bool:
        """确认升级详情页标题，兼容升级中和待确认两种文案。

        国际服测试版本的升级中面板常显示“正在将…升至84级”，而不是
        “正在进行升级”。这两类页面都只允许关闭右上角 X，绝不能把底部
        的“立即完成”或宝石数量当成恢复按钮。把文字判断独立出来，便于
        用固定 OCR 回归样本覆盖简体、繁体和进行中页面。
        """
        OCR文本 = "".join(
            str(项[1]) for 项 in OCR结果 or []
            if isinstance(项, (list, tuple)) and len(项) > 1
        ).replace(" ", "").replace("\n", "")
        if not OCR文本:
            return False
        有升级中标题 = any(标题 in OCR文本 for 标题 in (
            "正在进行升级", "正在進行升級", "正在进行升級", "正在進行升级",
            "正在将", "正在將",
        ))
        # “正在将…升至…级”是当前实机测试服的升级中标题；标题中同时
        # 出现“立即完成/剩余时间”时，即使英雄名称 OCR 有误也仍可安全
        # 认定为升级详情页，因为后续只会点击几何确认过的右上角 X。
        有升级中结构 = (
            "升至" in OCR文本
            and any(词 in OCR文本 for 词 in ("立即完成", "剩余时间", "剩餘時間", "级", "級"))
        )
        有升级确认标题 = (
            "升至" in OCR文本
            and ("?" in OCR文本 or "？" in OCR文本)
        )
        return 有升级中标题 or 有升级中结构 or 有升级确认标题

    @staticmethod
    def _OCR确认主世界活动弹窗(OCR结果) -> bool:
        """确认覆盖主世界 HUD 的活动面板，避免误当成升级详情。

        活动面板与升级详情共用灰色标题栏和红色右上角 X。活动页还会
        同时出现“活动/活動”标题以及活动剩余时间或部落竞赛文案；只把
        这些 OCR 组合当作活动证据。单独出现“剩余时间”不能授权输入，
        因为升级面板也会显示该文案。
        """
        文本 = "".join(
            str(项[1])
            for 项 in OCR结果 or []
            if isinstance(项, (list, tuple)) and len(项) > 1
        ).replace(" ", "").replace("\n", "")
        if not 文本:
            return False
        有活动标题 = any(词 in 文本 for 词 in _任务上下文类().活动弹窗标题词)
        有活动内容 = any(词 in 文本 for 词 in _任务上下文类().活动弹窗内容词)
        return 有活动标题 and 有活动内容

    @staticmethod
    def _点在框内(点, 框, 截图尺寸=None) -> bool:
        """判断 800×600 逻辑坐标的点是否落在截图坐标系的框内。"""
        try:
            x, y = float(点[0]), float(点[1])
            if 截图尺寸 is not None:
                高, 宽 = 截图尺寸[:2]
                x *= float(宽) / 800.0
                y *= float(高) / 600.0
            左, 上, 右, 下 = 框
            return 左 <= x <= 右 and 上 <= y <= 下
        except (TypeError, ValueError, IndexError):
            return False

    def _建造菜单展开放行当前点击(self, 屏幕图像=None) -> bool:
        """建造菜单展开（已两帧确认）时仅放行右上角关闭 X，其余坐标一律阻断。"""
        try:
            if 屏幕图像 is None:
                屏幕图像 = getattr(self, "_点击识别截图", None)
            if 屏幕图像 is None:
                屏幕图像 = self._获取点击识别截图(强制=False)
            关闭框 = self._获取点击页面识别器().定位建造菜单关闭按钮(屏幕图像)
            鼠标 = getattr(self, "鼠标", None)
            待点 = (getattr(鼠标, "_x", None), getattr(鼠标, "_y", None))
        except Exception as 异常:
            self.置脚本状态(f"建造菜单关闭X复核异常，拒绝点击：{异常}")
            return False
        if 关闭框 is None or None in 待点:
            self.置脚本状态("建造菜单关闭X未能在同帧确认，拒绝点击")
            return False
        尺寸 = getattr(屏幕图像, "shape", None)
        if self._点在框内(待点, 关闭框, 尺寸):
            return True
        self.置脚本状态(
            f"建造菜单展开仅允许点击右上角关闭X，拒绝点击({待点[0]},{待点[1]})"
        )
        return False

    def _圣水车弹窗放行当前点击(self, 屏幕图像=None) -> bool:
        """圣水车弹窗只放行“收集”按钮与右上角关闭 X，其它一律拒绝。

        待发送坐标取自鼠标控制器（``移动到`` 已先于 ``左键点击`` 执行）；
        按钮框由页面识别器在同一帧重新定位。顶部行内的绿色按钮、
        商店/宝石或面板外任何位置都不放行。无法确认时同样拒绝。
        """
        try:
            if 屏幕图像 is None:
                屏幕图像 = getattr(self, "_点击识别截图", None)
            if 屏幕图像 is None:
                屏幕图像 = self._获取点击识别截图(强制=False)
            按钮 = self._获取点击页面识别器().定位圣水车弹窗按钮(屏幕图像)
            鼠标 = getattr(self, "鼠标", None)
            待点 = (getattr(鼠标, "_x", None), getattr(鼠标, "_y", None))
        except Exception as 异常:
            self.置脚本状态(f"圣水车弹窗按钮复核异常，拒绝点击：{异常}")
            return False
        if not 按钮 or None in 待点:
            self.置脚本状态("圣水车弹窗按钮未能在同帧确认，拒绝点击")
            return False
        尺寸 = getattr(屏幕图像, "shape", None)
        for 名称 in ("收集", "关闭"):
            框 = 按钮.get(名称)
            if 框 is not None and self._点在框内(待点, 框, 尺寸):
                return True
        self.置脚本状态(
            f"圣水车弹窗只允许点击收集按钮或关闭X，拒绝点击({待点[0]},{待点[1]})"
        )
        return False

    def 关闭圣水车弹窗(self, 屏幕图像=None) -> bool:
        """只点击圣水车弹窗右上角 X，并确认回到夜世界主页。

        不点击“收集”或任何其它按钮；未识别到圣水车弹窗时返回 False
        且不发送输入。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            按钮 = self._获取点击页面识别器().定位圣水车弹窗按钮(屏幕图像)
        except Exception as 异常:
            self.置脚本状态(f"圣水车弹窗关闭预检失败，未发送输入：{异常}")
            return False
        if not 按钮 or 按钮.get("关闭") is None:
            return False
        左, 上, 右, 下 = 按钮["关闭"]
        高, 宽 = 屏幕图像.shape[:2]
        x = int(round((左 + 右) / 2 * 800.0 / 宽))
        y = int(round((上 + 下) / 2 * 600.0 / 高))
        self.置脚本状态(f"安全点击圣水车弹窗右上角关闭X：{x},{y}")
        if not self.点击已确认安全按钮(x, y, 延时=300):
            self.置脚本状态("圣水车弹窗关闭点击被拒绝")
            return False
        self._最近点击页面结果 = None
        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        for _ in range(4):
            self.脚本延时(300)
            try:
                try:
                    新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                结果 = self._获取点击页面识别器().识别(新画面, 战斗中=False)
            except Exception:
                记录当前异常()
                continue
            if getattr(结果, "页面", "") == "夜世界主页":
                self.置脚本状态("圣水车弹窗已关闭，已确认回到夜世界主页")
                return True
        self.置脚本状态("圣水车弹窗已点击关闭，但未确认夜世界主页", 级别="警告")
        return False

    def 关闭更换部队弹窗(self, 最多尝试: int = 2) -> bool:
        """收起夜世界战斗中误开的“更換部隊”换兵弹层并确认回到战斗页。

        只在新截图明确识别为“更换部队弹窗”时点击弹层外的来源兵卡
        卡面（选中兵种并收起弹层）；不点弹层里的兵卡（会换兵），不点
        绿色换兵箭头，不发送 ESC。返回 True 表示已用新截图确认回到
        “战斗中”；未识别到弹层时不发送任何输入并返回 False。
        """
        def 抓帧():
            try:
                return self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                return self.op.获取屏幕图像cv(0, 0, 800, 600)

        try:
            识别器 = self._获取点击页面识别器()
        except Exception as 异常:
            self.置脚本状态(f"换兵弹层关闭预检失败，未发送输入：{异常}")
            return False
        for 次数 in range(1, max(1, int(最多尝试)) + 1):
            if getattr(self, "停止事件", None) is not None and self.停止事件.is_set():
                return False
            try:
                画面 = 抓帧()
                结果 = 识别器.识别(画面, 战斗中=True)
                关闭点 = 识别器.定位更换部队弹窗关闭点(画面)
            except Exception as 异常:
                self.置脚本状态(f"换兵弹层关闭预检失败，未发送输入：{异常}")
                return False
            页面 = str(getattr(结果, "页面", "") or "")
            if 页面 != "更换部队弹窗" or 关闭点 is None:
                if 次数 == 1:
                    return False
                # 已点过一次且新截图不再是换兵弹层：弹层已收起，页面
                # 是否可下兵由调用方继续用自己的战斗页确认决定。
                self.置脚本状态(
                    f"更换部队弹窗已收起（当前={页面 or '未知'}），交给调用方复核战斗页"
                )
                return True
            x, y = 关闭点
            self.置脚本状态(
                f"新截图确认更换部队弹窗（第{次数}次），点击弹层外来源兵卡收起：{x},{y}"
            )
            if not self.点击已确认安全按钮(x, y, 延时=400):
                self.置脚本状态("更换部队弹窗收起点击被拒绝，保留当前画面")
                return False
            self._最近点击页面结果 = None
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            for _ in range(3):
                self.脚本延时(250)
                try:
                    复核 = 识别器.识别(抓帧(), 战斗中=True)
                except Exception:
                    记录当前异常()
                    continue
                复核页面 = str(getattr(复核, "页面", "") or "")
                if 复核页面 == "战斗中":
                    self.置脚本状态("更换部队弹窗已收起，新截图确认回到战斗页")
                    return True
                if 复核页面 == "更换部队弹窗":
                    break
                if 复核页面 not in {"战斗过渡", "未知"}:
                    self.置脚本状态(
                        f"更换部队弹窗已收起，当前页面为{复核页面}，交给调用方处理"
                    )
                    return True
        self.置脚本状态("更换部队弹窗未能确认收起，停止继续点击", 级别="警告")
        return False

    def 关闭误开的窗口(self, 说明: str = "", *, 允许关英雄详情: bool = False) -> bool:
        """恢复用：误开了商人、帮手小屋这类带右上角红 X 的大窗口时，只点 X 关掉。

        两张新画面都在同一位置看到中央标题栏和红 X 才点。英雄详情默认留给英雄任务；
        调用方确认当前没有英雄任务（刷墙、待命收尾）时传 ``允许关英雄详情=True``。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        上一点 = None
        for 序号 in range(2):
            if 序号:
                self.脚本延时(350)
            try:
                画面 = self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            except 图像获取失败:
                return False
            点 = self._检测升级详情弹窗关闭点(画面)
            if 点 is None or (
                上一点 is not None and max(abs(点[0] - 上一点[0]), abs(点[1] - 上一点[1])) > 6
            ):
                return False
            上一点 = 点
        self.置脚本状态(f"{说明 or '恢复'}：两张画面都看到带红 X 的窗口，只点 X 关闭，不点其它按钮")
        # rc296：宝石保护锁着时红 X 也点不下去，待命里会一直重复。这里只点红 X，暂时放行；
        # 没确认回到主页就把锁放回去。
        原锁 = getattr(self, "_宝石保护已触发", False)
        self._宝石保护已触发 = False
        关掉了 = False
        try:
            关掉了 = self.关闭升级详情弹窗(画面, 仅凭版式=True, 允许关英雄详情=允许关英雄详情)
        finally:
            if 原锁 and not 关掉了:
                self._宝石保护已触发 = True
        return 关掉了

    def 关闭升级详情弹窗(
        self,
        屏幕图像=None,
        仅凭版式: bool = False,
        允许关英雄详情: bool = False,
        允许目标世界: str | None = None,
    ) -> bool:
        """安全关闭升级详情弹窗；绝不点击宝石或立即完成。

        ``仅凭版式``：没有升级标题也可以关，只给 ``关闭误开的窗口`` 用。普通点击护栏
        不放宽，否则会关掉任务自己打开的窗口。

        返回 True 只表示已经点过关闭按钮并重新确认主世界主页。没有
        检测到该弹窗时返回 False 且不改变页面状态；检测到但关闭后无法
        确认主页时设置 ``页面恢复失败``，调用方必须停止后续输入。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            关闭点 = self._检测升级详情弹窗关闭点(屏幕图像)
            if 关闭点 is None:
                return False
            # 英雄详情与普通建筑详情共用右上角 X，但英雄页必须由英雄任务
            # 的专用收尾逻辑关闭；否则在选择英雄后会被这里提前关闭。
            if not 允许关英雄详情 and self._当前画面是英雄升级详情(屏幕图像):
                self.置脚本状态(
                    "当前为英雄升级详情，保留页面交给英雄任务；"
                    "通用升级护栏不关闭"
                )
                return False
        except Exception as 异常:
            self.置脚本状态(f"升级详情弹窗预检失败，未发送输入：{异常}")
            self.页面恢复失败 = True
            return False

        def 有升级详情标题(图像) -> bool:
            try:
                OCR结果, _ = self.获取OCR引擎()(图像)
            except Exception as 异常:
                self.置脚本状态(f"升级详情标题复核失败，未发送关闭点击：{异常}")
                return False
            if self._OCR确认升级详情页(OCR结果):
                return True

            # 部分资源/英雄辅助面板标题只有“6级炼金术士”等名称，不含
            # “正在升级/升至”。只有同一帧仍有严格几何确认的中央详情窗红 X，
            # 且页级识别以高置信度判为升级详情时，才允许执行关闭 X。
            # 这只关闭详情窗，不会触碰底部升级、宝石或资源转换按钮。
            try:
                try:
                    页面结果 = self._获取点击页面识别器().识别(
                        图像,
                        战斗中=False,
                    )
                except TypeError:
                    页面结果 = self._获取点击页面识别器().识别(图像)
            except Exception:
                记录当前异常()
                return False
            if (
                getattr(页面结果, "页面", "") == "升级详情弹窗"
                # 识别器对弹窗返回的世界是 None，以前这里永远不成立（rc202 停在商人页 13 分钟）。
                and (
                    getattr(页面结果, "世界", "") in {"未知", "主世界"}
                    or (仅凭版式 and not getattr(页面结果, "世界", None))
                )
                and float(getattr(页面结果, "可信度", 0.0) or 0.0) >= 0.90
            ):
                self.置脚本状态(
                    "OCR未识别标准升级标题，但同帧几何关闭X和高置信度详情页识别一致；"
                    "只允许关闭X"
                )
                return True
            return False

        # 几何红色 X 只能作为候选，不能单独授权点击：主世界活动/奖励
        # 弹窗也可能有相似的灰色标题栏。确认页只允许点右上角 X 取消，
        # 绝不点击底部绿色确认/宝石按钮。
        if not 有升级详情标题(屏幕图像):
            return False

        self.置脚本状态(
            f"检测到升级详情弹窗，安全点击右上角关闭{关闭点[0]},{关闭点[1]}；"
            "禁止点击立即完成、宝石和商店"
        )
        if not self.点击已确认安全按钮(关闭点[0], 关闭点[1], 延时=220):
            self.页面恢复失败 = True
            self.置脚本状态("升级详情弹窗关闭按钮输入失败，禁止继续点击")
            return False

        # 清掉弹窗之前的页面缓存，强制用新帧确认，不把未知/旧画面
        # 当成主页继续打开进攻页。
        目标世界 = str(
            允许目标世界
            if 允许目标世界 is not None
            else (getattr(self, "_待命恢复世界", "") or "主世界")
        )
        目标主页 = "夜世界主页" if 目标世界 == "夜世界" else "主世界主页"
        需连续确认 = 2 if 目标主页 == "夜世界主页" else 1
        主页确认计数 = 0
        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        截止时间 = time.monotonic() + 2.5
        # rc376：电脑慢时认一张图要四五秒，光看时间的话一张都没看完就判「没关成」（12/23 17:09）。
        看过几张 = 0
        while time.monotonic() < 截止时间 or 看过几张 < 3:
            停止 = getattr(self, "停止事件", None)
            if 停止 is not None and 停止.is_set() is True:
                break
            看过几张 += 1
            try:
                try:
                    新画面 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                # 确认页的 X 可能只关闭一层，随后露出“正在进行升级”
                # 面板。每一层都必须重新拿到升级标题证据，再只点右上角
                # X；不能看到背景主页特征就提前返回。
                剩余关闭点 = self._检测升级详情弹窗关闭点(新画面)
                if 剩余关闭点 is not None and 有升级详情标题(新画面):
                    主页确认计数 = 0
                    if not self.点击已确认安全按钮(
                        剩余关闭点[0], 剩余关闭点[1], 延时=220
                    ):
                        self.页面恢复失败 = True
                        self.置脚本状态("升级详情第二层关闭输入失败，禁止继续点击")
                        return False
                    self.置脚本状态(
                        f"检测到升级详情仍有一层面板，继续安全关闭X："
                        f"{剩余关闭点[0]},{剩余关闭点[1]}"
                    )
                    self._点击识别截图 = None
                    self._点击识别截图时间 = 0.0
                    continue
                # 几何候选但没有升级标题时，可能只是主世界活动/奖励
                # X；它不能阻止已经确认的主世界返回结果，也不能被本
                # 方法点击。
                if 剩余关闭点 is not None:
                    剩余关闭点 = None
                结果 = self._获取点击页面识别器().识别(
                    新画面,
                    战斗中=False,
                )
                self._最近点击页面结果 = 结果
                if 结果.页面 == "建造菜单展开":
                    主页确认计数 = 0
                    # 从右侧“建筑和英雄”建造菜单点出的升级详情关闭后，底层仍会
                    # 露出建造菜单抽屉；顺手收起建造菜单再复核主页，避免把合法
                    # 露出的建造菜单判成页面恢复失败而进入安全待命。
                    self.置脚本状态("升级详情弹窗已关闭，检测到露出建造菜单，自动收起建造菜单")
                    try:
                        from 任务流程.建造菜单公共 import 建造菜单助手

                        建造菜单助手(self)._公共_关闭建造菜单(
                            self, ESC说明="关闭升级详情后的建造菜单"
                        )
                    except Exception:
                        记录当前异常()
                        self.点击已确认安全按钮(786, 18, 延时=350)
                    self._点击识别截图 = None
                    self._点击识别截图时间 = 0.0
                    看过几张 = 0
                    # 收起建造菜单后截图与页面识别本身可能耗时 2~3 秒，必须留足窗口完成双帧复核。
                    截止时间 = max(截止时间, time.monotonic() + 5.0)
                    self.脚本延时(250)
                    continue
                if 结果.页面 == 目标主页 and 剩余关闭点 is None:
                    主页确认计数 += 1
                    if 主页确认计数 >= 需连续确认:
                        self.页面恢复失败 = False
                        self.置脚本状态(
                            f"升级详情弹窗已关闭，已确认回到{目标主页}（{结果.摘要()}）"
                        )
                        return True
                    # 已拿到首帧目标主页确认，延长截止时间以完成第二帧复核，避免因慢帧误判恢复失败。
                    截止时间 = max(截止时间, time.monotonic() + 3.0)
                else:
                    主页确认计数 = 0
            except Exception as 异常:
                主页确认计数 = 0
                self.置脚本状态(f"升级详情弹窗关闭后的主页复核失败：{异常}")
            self.脚本延时(180)

        self.页面恢复失败 = True
        self.置脚本状态(
            f"升级详情弹窗已尝试关闭，但未确认{目标主页}；"
            "保留当前画面并禁止后续点击"
        )
        return False

    def 关闭意外英雄升级详情弹窗(self, 屏幕图像=None) -> bool:
        """关闭地图拖动误触打开的英雄详情，只允许点击右上角 X。

        世界入口搜索本身只应拖动地图，但实机复测发现一条穿过基地中央
        的拖动轨迹会打开野蛮人之王详情。该页面底部有绿色资源确认按钮，
        不能让世界切换流程继续拖动或把它当普通主页处理。这里把“英雄
        详情标题 + 详情右上角 X + 关闭后主页复核”做成独立安全通道，
        不触碰绿色确认、宝石、商店或返回键。
        """
        self._意外英雄详情已检测 = False
        if bool(getattr(self, "_战斗中", False)):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            # 先用廉价的右上角 X 几何候选过滤普通地图帧，避免世界入口
            # 每次边缘拖动都启动一次 OCR。只有存在详情 X 时才做标题识别。
            关闭点 = self._检测升级详情弹窗关闭点(屏幕图像)
            if 关闭点 is None:
                return False
            try:
                页面结果 = self.识别点击画面(强制=True)
            except Exception:
                记录当前异常()
                页面结果 = None
            是英雄详情 = self._当前画面是英雄升级详情(屏幕图像)
            if not 是英雄详情:
                # 详情标题 OCR 失败时也不能继续拖动：同一位置的红 X
                # 可能属于评分/奖励/其它多按钮面板，必须保留画面等待
                # 专用流程或人工确认，绝不穿透面板。
                if getattr(页面结果, "页面", "") == "多按钮弹窗":
                    self._意外英雄详情已检测 = True
                    self.页面恢复失败 = True
                    self.置脚本状态(
                        "地图拖动后检测到未确认的多按钮弹窗，OCR未确认英雄详情；"
                        "禁止继续拖动或点击面板"
                    )
                return False
            self._意外英雄详情已检测 = True
        except Exception as 异常:
            self.页面恢复失败 = True
            self.置脚本状态(f"拖动后英雄详情预检失败，禁止继续搜索：{异常}")
            return False

        if 关闭点 is None:
            self.页面恢复失败 = True
            self.置脚本状态(
                "拖动后确认处于英雄升级详情，但未确认右上角关闭X；"
                "禁止继续拖动，禁止点击绿色确认和宝石"
            )
            return False

        self.置脚本状态(
            f"地图拖动误触英雄升级详情，安全点击右上角关闭X{关闭点[0]},{关闭点[1]}；"
            "禁止点击绿色确认、宝石和商店"
        )
        if not self.点击已确认安全按钮(关闭点[0], 关闭点[1], 延时=250):
            self.页面恢复失败 = True
            self.置脚本状态("英雄详情关闭X点击失败，禁止继续世界入口搜索")
            return False

        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        截止时间 = time.monotonic() + 2.5
        while time.monotonic() < 截止时间:
            try:
                try:
                    新画面 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                if self._当前画面是英雄升级详情(新画面):
                    self.脚本延时(180)
                    continue
                结果 = self.识别点击画面(强制=True)
                self._最近点击页面结果 = 结果
                if getattr(结果, "页面", "") in {"主世界主页", "夜世界主页"}:
                    self.页面恢复失败 = False
                    self.置脚本状态(
                        f"英雄详情已安全关闭，已确认回到主页（{结果.摘要()}）"
                    )
                    return True
            except Exception as 异常:
                self.置脚本状态(f"英雄详情关闭后的主页复核失败：{异常}")
            self.脚本延时(180)

        self.页面恢复失败 = True
        self.置脚本状态(
            "英雄详情已尝试关闭但未确认回到主页，保留当前画面并停止世界入口搜索"
        )
        return False

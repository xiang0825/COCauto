"""任务上下文的宝石/商店危险页护栏（检查宝石商店危险页面、无宝石商店页、
商店入口禁点、宝石图标多尺度匹配、宝石保护 ESC 并确认主页）。

第 15 项从 基础任务框架.py 原样拆出，由 ``任务上下文`` 继承；调用方式不变。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import re
import time

from 任务流程.上下文_公共 import cv2, np, 是安全主页结果
from 工具包.商店安全词 import (
    _规范文本 as _规范商店危险文本,
    匹配商店付费危险词,
    识别宝石购买页面,
    是否右侧常驻商店HUD项,
)


class 宝石护栏Mixin:
    def _画面含付费或充值风险(self, 屏幕图像) -> str | None:
        """用 OCR 检查当前画面是否含充值、真钱价格或宝石不足购买提示。"""
        if 屏幕图像 is None:
            return None
        获取OCR = getattr(self, "获取OCR引擎", None)
        if not callable(获取OCR):
            return None
        try:
            返回 = 获取OCR()(屏幕图像)
            结果 = 返回[0] if isinstance(返回, tuple) else 返回
            文本们 = [
                str(项[1]) for 项 in (结果 or [])
                if isinstance(项, (list, tuple)) and len(项) > 1
            ]
        except Exception:
            记录当前异常()
            return None
        宝石购买 = 识别宝石购买页面(文本们)
        if 宝石购买:
            return f"宝石购买/充值页（{宝石购买}）"
        for 文 in 文本们:
            命中 = 匹配商店付费危险词(文)
            if 命中 and not 是否右侧常驻商店HUD项(文):
                return f"付费危险词（{命中}）"
        return None

    def 点击工人操作按钮(self, x: int, y: int, *, 用途: str, 延时: int = 150) -> bool:
        """受账号模式保护的工人/英雄升级按钮点击：大号模式一律拒绝。"""
        from 模块 import 账号模式 as _账号模式

        模式 = getattr(self, "账号模式", _账号模式.大号)
        if not _账号模式.可以派工人(模式):
            self.置脚本状态(f"大号模式禁止执行工人操作（{用途}），已拒绝点击")
            return False
        if "王" in 用途 or "英雄" in 用途:
            if not _账号模式.可以升王(模式):
                self.置脚本状态(f"大号模式禁止升级英雄（{用途}），已拒绝点击")
                return False
        op = getattr(self, "op", None)
        截图 = op.获取屏幕图像cv(0, 0, 800, 600) if op is not None and callable(getattr(op, "获取屏幕图像cv", None)) else None
        风险 = self._画面含付费或充值风险(截图)
        if 风险:
            self.置脚本状态(f"工人操作前检测到{风险}，拒绝点击（{用途}）")
            return False
        return bool(self.点击已确认安全按钮(x, y, 延时=延时))

    def 点击宝石许可按钮(
        self,
        x: int,
        y: int,
        *,
        用途: str,
        预期花费: int,
        读宝石余额,
        延时: int = 150,
    ) -> bool:
        """A4 宝石使用许可护栏：仅新手号白名单用途可用，点前点后强制核对宝石余额。

        - 大号模式、非白名单用途、非正整数花费：一律拒绝；
        - 任何充值/真钱/宝石不足去购买页面：一律拒绝；
        - 点前余额不足或读不到：一律拒绝；
        - 点后核对扣费，若扣费超过预期或无法核对，立刻置页面恢复失败。
        """
        from 模块 import 账号模式 as _账号模式

        模式 = getattr(self, "账号模式", _账号模式.大号)
        if not _账号模式.可以花宝石(模式, 用途):
            self.置脚本状态(f"账号模式={模式} 不允许宝石用途【{用途}】，已拒绝点击")
            return False
        if isinstance(预期花费, bool) or not isinstance(预期花费, int) or 预期花费 <= 0:
            self.置脚本状态(f"宝石许可预期花费无效（{预期花费}），已拒绝点击")
            return False
        if not callable(读宝石余额):
            self.置脚本状态("缺少宝石余额读取函数，拒绝执行宝石许可点击")
            return False
        op = getattr(self, "op", None)
        截图 = op.获取屏幕图像cv(0, 0, 800, 600) if op is not None and callable(getattr(op, "获取屏幕图像cv", None)) else None
        风险 = self._画面含付费或充值风险(截图)
        if 风险:
            self.置脚本状态(f"宝石许可点击前检测到{风险}，绝不花真钱，已拒绝点击")
            return False
        try:
            点前余额 = 读宝石余额()
        except Exception as 异常:
            self.置脚本状态(f"读取点前宝石余额失败（{异常}），已拒绝点击")
            return False
        if isinstance(点前余额, bool) or not isinstance(点前余额, int) or 点前余额 < 预期花费:
            self.置脚本状态(
                f"宝石余额不足或不可读（当前={点前余额}，需要={预期花费}），拒绝点击【{用途}】"
            )
            return False

        成功 = bool(self.点击已确认安全按钮(x, y, 延时=延时))
        if not 成功:
            return False
        try:
            点后余额 = 读宝石余额()
        except Exception:
            记录当前异常()
            点后余额 = None
        实际花费 = (
            点前余额 - 点后余额
            if isinstance(点后余额, int) and not isinstance(点后余额, bool)
            else None
        )
        一致 = 实际花费 == 预期花费
        记录列表 = getattr(self, "宝石花费记录", None)
        if not isinstance(记录列表, list):
            记录列表 = []
            self.宝石花费记录 = 记录列表
        记录列表.append({
            "时间": time.time(),
            "模式": 模式,
            "用途": 用途,
            "预期花费": 预期花费,
            "点前余额": 点前余额,
            "点后余额": 点后余额,
            "实际花费": 实际花费,
            "核对一致": 一致,
        })
        if 实际花费 is None or 实际花费 > 预期花费 or 实际花费 < 0:
            self.页面恢复失败 = True
            self.置脚本状态(
                f"宝石花费核对异常（用途={用途}，预期={预期花费}，点前={点前余额}，点后={点后余额}），已停止后续操作"
            )
            return False
        self.置脚本状态(
            f"新手号宝石许可操作完成（{用途}）：余额 {点前余额}→{点后余额}（花费 {实际花费}/{预期花费}）"
        )
        return True

    def _关掉哥布林宝石提示(self) -> bool:
        """「实验室很忙，给我宝石我帮您研究」：只点右上角红叉，绝不碰绿色宝石按钮。关掉了返回 True。

        以前认出来就整个停机等人关；自动重启后窗还在，又停（12/24 21:08～21:30 副号）。
        """
        from 模块.检测.页面识别器 import 页面识别器

        取图 = getattr(getattr(self, "op", None), "获取屏幕图像cv", None)
        if not callable(取图) or getattr(self, "_正在关哥布林提示", False):
            return False
        self._正在关哥布林提示 = True
        try:
            for 次 in range(3):
                叉 = 页面识别器.定位哥布林宝石提示关闭按钮(取图(0, 0, 800, 600, 强制刷新=True))
                if 叉 is None:
                    if 次:
                        self.置脚本状态("哥布林要宝石才帮忙研究：不花，已点红叉关掉，接着做别的")
                    return True
                if 次 == 2 or self.点击已确认安全按钮(*叉, 延时=900) is False:
                    return False
        except Exception:
            记录当前异常()
        finally:
            self._正在关哥布林提示 = False
        return False

    def 检查宝石商店危险页面(self, 强制: bool = False) -> bool:
        """识别宝石/商店弹窗，ESC 退出后恢复任务，不允许点宝石。

        宝石图标在主世界右上角本来就会常驻，因此只在中部弹窗区域
        (y=80..520)匹配，并且只接受中央弹窗范围内的命中，避免把正常
        资源栏或地图上的绿色物体误判成危险页面。四个模板来自
        img/宝石*.bmp；它们是图像拦截信号，不是可点击目标。
        """
        # 城墙升级确认页右下角带有资源图标，可能与旧版宝石模板发生
        # 相似匹配。该标志只在“升级标题 + 资源费用”双重确认后、仅包围
        # 一次已计算好的确认按钮点击，不能让宝石护栏把合法资源升级点
        # 误拦截并发送 ESC。
        if getattr(self, "_城墙升级确认中", False):
            return False
        if getattr(self, "_宝石保护已触发", False):
            # 上一次危险页复核失败时会保留保护锁，防止任务在未知画面
            # 继续输入；但锁不能永久粘住。先用一次轻量页面识别检查
            # 是否已经恢复到高置信主世界，恢复后只清状态，不发送
            # ESC，也不重新扫描宝石模板。
            try:
                页面结果 = self.识别点击画面(强制=True)
                页面名称 = str(getattr(页面结果, "页面", "") or "")
                页面置信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
                if (
                    页面名称 in {"主世界主页", "夜世界主页"}
                    and 页面置信度 >= 0.70
                ):
                    self.页面恢复失败 = False
                    self._宝石保护已触发 = False
                    self.置脚本状态(
                        "已重新确认高置信主世界主页，清除上次宝石护栏残留状态；"
                        "不发送ESC，允许任务继续"
                    )
                    return False
                # rc296：锁着的时候建造菜单的红叉也点不掉，待命里会一直重复。只放行红叉。
                if 页面名称 == "建造菜单展开" and self._建造菜单展开放行当前点击():
                    return False
            except Exception:
                记录当前异常()
            return True

        # 结算动画的视觉锚点可能只稳定一帧，下一帧底层主世界 HUD
        # 就会短暂露出。若立即重新运行中央宝石模板，结算页背景很容易
        # 被误判为“危险页面”，随后发送 ESC，正是正式日志中导致入口
        # 任务终止的跨帧回归。最近确认过结算视觉时只阻断本次输入，
        # 不发送返回键；让回营/主页状态机接管下一步。
        最近结算视觉时间 = float(getattr(self, "_最近结算视觉时间", 0.0) or 0.0)
        if 最近结算视觉时间 and not getattr(self, "_军队编辑中", False):
            结算视觉保护秒数 = 2.5
            if time.monotonic() - 最近结算视觉时间 < 结算视觉保护秒数:
                if not getattr(self, "_结算视觉跨帧阻断日志", False):
                    self.置脚本状态(
                        "结算视觉刚跨帧消失，暂不扫描宝石模板；"
                        "阻断当前输入并交给回营/主页复核"
                    )
                    self._结算视觉跨帧阻断日志 = True
                return True
            self._最近结算视觉时间 = 0.0
            self._结算视觉跨帧阻断日志 = False

        # 战斗结算页可能只在某一帧被识别到，下一帧结算横幅会短暂消失，
        # 页面识别器又可能把底层 HUD 归类为主世界。只要战斗状态机已经
        # 确认本场结束，就必须把后续普通输入交给回营流程，不能重新运行
        # 中央宝石模板并发送 ESC；否则会出现“已识别结算页 -> 宝石误报 ->
        # 回营失败”的跨帧回归。回营专用的“已确认安全按钮”不经过这里，
        # 点击成功并确认主世界后会清除该标志。
        最近页面 = getattr(getattr(self, "_最近点击页面结果", None), "页面", "")
        if (
            not getattr(self, "_战斗中", False)
            and not getattr(self, "_军队编辑中", False)
            and not bool(getattr(self, "_战斗结束已确认", False))
            and 最近页面 in {"战斗结算", "战斗奖励选择", "战斗星级奖励"}
            and self._过期结算缓存已回到主页()
        ):
            最近页面 = getattr(getattr(self, "_最近点击页面结果", None), "页面", "")
        if (
            not getattr(self, "_战斗中", False)
            and not getattr(self, "_军队编辑中", False)
            and (
                bool(getattr(self, "_战斗结束已确认", False))
                or 最近页面 in {"战斗结算", "战斗奖励选择", "战斗星级奖励"}
            )
        ):
            if not getattr(self, "_结算输入已锁定日志", False):
                self.置脚本状态(
                    "本场结算状态已锁定，阻止普通输入和宝石扫描；交给回营流程"
                )
                self._结算输入已锁定日志 = True
            return True

        # 战斗画面没有商店/宝石购买入口。仍然做一次轻量页面识别，让
        # 每次输入都能知道自己是否还在战斗；但不运行宝石模板的重检查，
        # 避免高频下兵时增加 ADB/CPU 压力或误发 ESC 中断战斗。
        if getattr(self, "_战斗中", False):
            结果 = self.识别点击画面(强制=强制)
            if self._奖励候选挂起护栏(结果):
                return True
            # 战斗中无法取到新画面时，不能继续盲目下兵：这会不断创建
            # ADB 客户端并扩大 transport 卡死。保留战斗，不再发送输入。
            if 结果 is None:
                if not getattr(self, "_战斗护栏失败已记录", False):
                    self.置脚本状态("战斗护栏无法确认当前画面，阻止后续下兵并等待任务安全停止")
                    self._战斗护栏失败已记录 = True
                return True
            if self._系统维护页阻断输入(结果):
                return True
            if 结果.页面 == "断线弹窗":
                self.页面恢复失败 = True
                self.置脚本状态(
                    "战斗中检测到 CoC 连接中断弹窗，停止后续输入并保留当前画面"
                )
                try:
                    self.停止事件.set()
                except Exception:
                    记录当前异常()
                return True
            if 结果.页面 == "战斗结算":
                # 实战中偶尔会有一帧被视觉识别器误报为结算页，
                # 下一帧仍是战场。单帧直接锁定结算会打断高速批量下兵，
                # 甚至让上层误以为本场已经结束。这里做一次短延时强制复核；
                # 明确回到战斗时清除候选并继续下兵。
                self._战斗结算待确认次数 = int(
                    getattr(self, "_战斗结算待确认次数", 0) or 0
                ) + 1
                复核结果 = None
                try:
                    延时函数 = getattr(self, "脚本延时", None)
                    if callable(延时函数):
                        延时函数(180)
                    self._点击识别截图 = None
                    self._点击识别截图时间 = 0.0
                    复核结果 = self.识别点击画面(强制=True)
                except Exception:
                    记录当前异常()
                    复核结果 = None
                if 复核结果 is not None and 复核结果.页面 == "战斗中":
                    if not self._结算后战斗输入可放行(复核结果):
                        self.置脚本状态(
                            "战斗结算后复核帧为战斗中，但未连续确认强战斗画面；阻止本次输入"
                        )
                        return True
                    self._战斗结算待确认次数 = 0
                    self._战斗结束已确认 = False
                    self._战斗过渡已阻止日志 = False
                    self.置脚本状态(
                        "战斗结算单帧误报，跨帧复核仍在战斗中，继续下兵"
                    )
                    return False
                if 复核结果 is None or getattr(复核结果, "页面", "") not in {
                    "战斗结算", "战斗奖励选择", "战斗星级奖励"
                }:
                    self.置脚本状态(
                        "战斗结算候选页未获得明确复核，阻止本次输入但不结束战斗"
                    )
                    return True
                self._战斗结束已确认 = True
                if not getattr(self, "_结算点击已拦截日志", False):
                    self.置脚本状态("跨帧复核确认战斗结算页，阻止继续下兵")
                    self._结算点击已拦截日志 = True
                return True
            if 结果.页面 == "战斗奖励选择":
                # 结算横幅先出现、回营按钮后出现时，页面识别器会在
                # 过渡动画里看到“奖励选择”特征。MuMu 的实际渲染可能
                # 持续数秒；过早把它当成用户必须处理的奖励页，会让
                # 战斗任务停在结算动画，下一轮无法回营。这里延长复核
                # 窗口，只接受“战斗结算/仍在战斗”两种明确结果，绝不
                # 点击奖励卡片，也不发送 ESC。
                复核结果 = None
                try:
                    延时函数 = getattr(self, "脚本延时", None)
                    for 复核序号 in range(10):
                        if callable(延时函数):
                            延时函数(800 if 复核序号 == 0 else 500)
                        self._点击识别截图 = None
                        self._点击识别截图时间 = 0.0
                        复核结果 = self.识别点击画面()
                        复核页面 = getattr(复核结果, "页面", "") if 复核结果 else ""
                        if 复核页面 != "战斗奖励选择":
                            break
                except Exception:
                    记录当前异常()
                    复核结果 = None
                if 复核结果 is not None and 复核结果.页面 == "战斗结算":
                    self._战斗结束已确认 = True
                    self._战斗奖励弹窗已确认 = False
                    self.置脚本状态("奖励页过渡复核为战斗结算，交给回营流程")
                    return True
                if 复核结果 is not None and 复核结果.页面 == "战斗中":
                    self._战斗奖励弹窗已确认 = False
                    if not self._结算后战斗输入可放行(复核结果):
                        return True
                    self.置脚本状态("奖励页特征复核为战斗中，判定为过渡误报，继续下兵")
                    return False
                if 复核结果 is not None and 复核结果.页面 == "搜索对手中":
                    self._战斗奖励弹窗已确认 = False
                    self.置脚本状态("奖励候选跨帧复核为搜敌过渡，继续等待游戏匹配")
                    return True
                # 奖励卡片覆盖在战场上：先 OCR 确认标题并按策略选一张卡，
                # 弹窗关闭后放行本次输入继续战斗。确认不了时仍只阻断当前
                # 输入，交给进攻/回营状态机继续观察；不要立刻设置停止事件，
                # 因为真实结算动画可能还没有渲染出“回营”。
                if self.尝试选择战斗奖励():
                    return False
                self._战斗奖励弹窗已确认 = True
                if not getattr(self, "_战斗奖励弹窗已记录", False):
                    self.置脚本状态(
                        "检测到战斗奖励选择弹窗，已禁止下兵和法术输入；"
                        "不选择奖励、不发送ESC，等待结算页或回营按钮继续渲染"
                    )
                    self._战斗奖励弹窗已记录 = True
                return True
            if 结果.页面 == "战斗过渡":
                # 奖励选择候选挂起状态必须保留原有跨帧确认语义，不能跳过。
                依据列表 = tuple(getattr(结果, "依据", ()) or ())
                是否奖励挂起 = any("奖励选择候选" in str(项) for 项 in 依据列表)
                if not 是否奖励挂起:
                    复核结果 = None
                    try:
                        延时函数 = getattr(self, "脚本延时", None)
                        for _ in range(2):
                            if callable(延时函数):
                                延时函数(180)
                            self._点击识别截图 = None
                            self._点击识别截图时间 = 0.0
                            复核结果 = self.识别点击画面(强制=True)
                            复核页面 = str(getattr(复核结果, "页面", "") or "") if 复核结果 is not None else ""
                            if 复核页面 != "战斗过渡":
                                break
                    except Exception:
                        记录当前异常()
                        复核结果 = None
                    if 复核结果 is not None and 复核结果.页面 == "战斗中":
                        if not self._结算后战斗输入可放行(复核结果):
                            return True
                        self._战斗过渡已阻止日志 = False
                        self.置脚本状态(
                            "战斗过渡单帧抖动，跨帧复核仍在战斗中，继续下兵"
                        )
                        return False
                    if 复核结果 is not None and 复核结果.页面 == "断线弹窗":
                        self.页面恢复失败 = True
                        self.置脚本状态(
                            "战斗中检测到 CoC 连接中断弹窗，停止后续输入并保留当前画面"
                        )
                        try:
                            self.停止事件.set()
                        except Exception:
                            记录当前异常()
                        return True
                    if 复核结果 is not None:
                        结果 = 复核结果
            if 结果.页面 != "战斗中":
                # 战斗中识别到已回主页同样只阻断输入（不置粘性的
                # _战斗结束已确认，避免没有回营清理的路径被锁住）；
                # 由下兵/回营状态机自行识别主页并结束本场。
                if not getattr(self, "_战斗过渡已阻止日志", False):
                    self.置脚本状态(
                        f"战斗护栏尚未确认战斗画面（当前={结果.页面}），阻止下兵输入"
                    )
                    self._战斗过渡已阻止日志 = True
                return True
            if not self._结算后战斗输入可放行(结果):
                return True
            self._战斗过渡已阻止日志 = False
            return False

        当前时间 = time.monotonic()
        try:
            # 这张截图同时供页面识别和下方危险区域识别，普通点击前
            # 的鼠标回调会命中 160ms 缓存，不会再次 screencap。
            屏幕图像 = self._获取点击识别截图(强制=强制)
            页面结果 = self.识别点击画面()
            if self._奖励候选挂起护栏(页面结果):
                return True
            if self._系统维护页阻断输入(页面结果):
                return True
            if getattr(页面结果, "页面", "") == "战斗过渡":
                if not getattr(self, "_奖励候选输入挂起日志", False):
                    self.置脚本状态(
                        "点击护栏：页面仍在过渡状态，阻断当前输入"
                    )
                    self._奖励候选输入挂起日志 = True
                return True
            self._奖励候选输入挂起日志 = False

            # 页面识别优先于中央宝石模板：结算动画和主世界地图中的
            # 绿色/金色纹理可能与旧版宝石小图高度相似。此前即使本帧
            # 已确认是结算页，仍会继续做模板匹配并发送 ESC，导致回营
            # 流程被打断；高置信主世界也会被误判为危险商店页。结算/
            # 奖励页只阻断当前输入，交给回营状态机；主世界则跳过这次
            # 宝石扫描。真正不确定的中央弹窗仍继续走模板保护。
            页面名称 = str(getattr(页面结果, "页面", "") or "")
            try:
                页面置信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
            except (TypeError, ValueError):
                页面置信度 = 0.0
            if 页面名称 == "哥布林宝石提示" and self._关掉哥布林宝石提示():
                return True                          # 这一下点击不发，窗已经关了，任务接着跑
            if 页面名称 == "哥布林宝石提示":
                self.页面恢复失败 = True
                if not getattr(self, "_哥布林宝石提示已记录", False):
                    self.置脚本状态(
                        "检测到哥布林10宝石提示覆盖主世界，禁止把底层资源栏当作主页；"
                        "不点击宝石，关闭弹窗后再启动任务"
                    )
                    self._哥布林宝石提示已记录 = True
                try:
                    self.停止事件.set()
                except (AttributeError, TypeError):
                    pass
                return True
            if (
                页面名称 in {"战斗结算", "战斗奖励选择", "战斗星级奖励"}
                # 编辑军队页（OCR 已确认“我的军队”）会被页面识别误判成结算页；
                # 此时不可能处于战斗结算，跳过结算阻断，但继续下面的宝石模板检查。
                and not getattr(self, "_军队编辑中", False)
            ):
                if 页面名称 == "战斗结算":
                    self._最近结算视觉时间 = time.monotonic()
                if not getattr(self, "_非战斗结算输入已拦截", False):
                    self.置脚本状态(
                        f"点击护栏：已识别{页面名称}，阻断输入但不发送ESC；"
                        "交给回营流程处理"
                    )
                    self._非战斗结算输入已拦截 = True
                return True
            if (
                页面名称 in {"主世界主页", "夜世界主页"}
                and 页面置信度 >= 0.70
            ):
                self._宝箱领奖连续点击次数 = 0
                self._敲宝箱连续尝试次数 = 0
                # 宝石/商店护栏在上一帧识别到危险页、但 ESC 后未能
                # 立即拿到新画面时，会把 ``页面恢复失败`` 保留下来，
                # 以防其它任务穿透未知页面继续点击。若后续这一帧已经
                # 重新连续识别为高置信主世界，说明旧护栏锁已经恢复，
                # 必须清掉旧失败状态；否则进攻入口会把当前主页误报成
                # “升级详情弹窗处理失败”，导致永远无法开始下一场。
                # 这里只复位宝石护栏自己留下的锁，不发送任何输入，
                # 也不放宽主世界页面本身的识别条件。
                if (
                    getattr(self, "页面恢复失败", False)
                    and getattr(self, "_宝石保护已触发", False)
                ):
                    self.页面恢复失败 = False
                    self._宝石保护已触发 = False
                    self.置脚本状态(
                        "已重新确认高置信主世界主页，清除上次宝石护栏残留状态；"
                        "不发送ESC，允许任务继续"
                    )
                return False
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("点击护栏截图", 异常)
            self.置脚本状态(f"点击护栏截图失败，阻止本次输入：{异常}")
            return True

        上次检查 = float(getattr(self, "_宝石保护上次检查时间", 0.0))
        if not 强制 and 当前时间 - 上次检查 < 0.75:
            return False
        self._宝石保护上次检查时间 = 当前时间

        try:
            高, 宽 = 屏幕图像.shape[:2]
            # 直接裁剪中央弹窗可能出现的区域；原实现先在 800×440
            # 大区域里找图再过滤坐标，既慢又让右上角常驻宝石参与匹配。
            区域左, 区域上 = 180, 130
            区域右, 区域下 = min(宽, 620), min(高, 450)
            危险区域 = 屏幕图像[区域上:区域下, 区域左:区域右]
            识图引擎 = self.获取模板识别器()
            中央命中列表 = []
            for 模板 in ("宝石.bmp", "宝石1.bmp"):
                命中, 坐标 = self._多尺度匹配宝石图标(
                    识图引擎,
                    危险区域,
                    模板,
                    比例列表=(0.80, 1.00),
                )
                绝对坐标 = (
                    int(坐标[0]) + 区域左,
                    int(坐标[1]) + 区域上,
                )
                if 命中:
                    中央命中列表.append((模板, 绝对坐标))
            # 备用外观只做一次等比匹配；常见危险弹窗已由前两张图
            # 覆盖，避免每次正常点击都执行全部模板的多尺度扫描。
            for 模板 in ("宝石2.bmp", "宝石3.bmp"):
                命中, 坐标 = self._多尺度匹配宝石图标(
                    识图引擎,
                    危险区域,
                    模板,
                    比例列表=(1.00,),
                )
                if 命中:
                    中央命中列表.append(
                        (
                            模板,
                            (int(坐标[0]) + 区域左, int(坐标[1]) + 区域上),
                        )
                    )

            # 这些资源图是很小的局部绿色图案，单张在地图、结算卡片
            # 或普通弹窗背景上也可能高相似。只有两张以上模板在同一
            # 个中央区域共同命中，才升级为危险页并发送 ESC。
            for 参考模板, 参考坐标 in 中央命中列表:
                同区域命中 = [
                    项 for 项 in 中央命中列表
                    if abs(项[1][0] - 参考坐标[0]) <= 28
                    and abs(项[1][1] - 参考坐标[1]) <= 28
                ]
                if len(同区域命中) >= 2:
                    命中模板 = "、".join(项[0] for 项 in 同区域命中)
                    命中坐标 = 参考坐标
                    break
            else:
                if (
                    页面名称 in {"多按钮弹窗", "活动弹窗"}
                    and not self._当前处于已确认任务面板豁免()
                ):
                    命中商店页, 商店原因 = self._检测无宝石商店危险页(屏幕图像)
                    if 命中商店页:
                        self._宝石保护已触发 = True
                        self.置脚本状态(
                            f"[安全拦截] 识别到无宝石图标商店/礼包危险页面（{商店原因}），"
                            "禁止点击页面内任何按钮，仅尝试安全退出"
                        )
                        已回主页面 = self._宝石保护发送ESC并确认主页面()
                        if 已回主页面:
                            self._宝石保护已触发 = False
                            self.页面恢复失败 = False
                            self.置脚本状态(
                                "[安全拦截] 已退出商店/礼包危险页面并确认回到主世界主页；"
                                "取消本次点击，继续后续任务"
                            )
                        else:
                            self.页面恢复失败 = True
                            self.置脚本状态(
                                "[安全拦截] ESC后未确认主世界主页，禁止后续点击，等待人工检查"
                            )
                        return True
                return False

            if not 命中模板 or 命中坐标 is None:
                return False

            # 全局过渡帧双帧防抖：弹窗关闭、重连切屏、选墙拉近等 1~2s 过渡帧
            # 可能单帧误匹配中央宝石模板。单帧命中期间绝不放行本次点击，先延时
            # 380ms 强制抓取新帧复核；只有连续 2 帧确认命中才触发 _宝石保护已触发
            # 并发送 ESC。真宝石弹窗/商店页稳定存在，连续 2 帧 100% 强拦截。
            在过渡窗, 过渡原因 = self._是否处于过渡保护窗口()
            复核延时毫秒 = int(getattr(self, "过渡帧宝石复核延时毫秒", 380) or 380)
            复核延时毫秒 = max(350, min(500, 复核延时毫秒))
            延时函数 = getattr(self, "脚本延时", None)
            if callable(延时函数):
                try:
                    延时函数(复核延时毫秒)
                except Exception:
                    记录当前异常()
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            try:
                复核图像 = self._获取点击识别截图(强制=True)
            except Exception as 异常:
                if self.是否内存异常(异常):
                    self.触发内存保护("宝石防抖复核截图", 异常)
                self.置脚本状态(f"[安全防抖] 宝石复核取帧失败，阻断本次点击：{异常}")
                return True

            复核命中, 复核详情 = self._存在中央宝石危险模板(复核图像)
            if not 复核命中:
                # 复核帧虽然无宝石模板，但若已切为哥布林提示或无宝石商店危险页，仍强拦截。
                try:
                    复核页面结果 = self.识别点击画面(强制=True)
                except Exception:
                    记录当前异常()
                    复核页面结果 = None
                复核页面名 = str(getattr(复核页面结果, "页面", "") or "")
                if 复核页面名 == "哥布林宝石提示" and self._关掉哥布林宝石提示():
                    return True
                if 复核页面名 == "哥布林宝石提示":
                    self.页面恢复失败 = True
                    self.置脚本状态(
                        "复核帧检测到哥布林10宝石提示，禁止点击宝石并停止任务"
                    )
                    try:
                        self.停止事件.set()
                    except (AttributeError, TypeError):
                        pass
                    return True
                if (
                    复核页面名 in {"多按钮弹窗", "活动弹窗"}
                    and not self._当前处于已确认任务面板豁免()
                ):
                    命中商店页, 商店原因 = self._检测无宝石商店危险页(复核图像)
                    if 命中商店页:
                        self._宝石保护已触发 = True
                        self.置脚本状态(
                            f"[安全拦截] 复核帧识别到无宝石图标商店/礼包危险页面（{商店原因}），"
                            "禁止点击页面内任何按钮，仅尝试安全退出"
                        )
                        已回主页面 = self._宝石保护发送ESC并确认主页面()
                        if 已回主页面:
                            self._宝石保护已触发 = False
                            self.页面恢复失败 = False
                        else:
                            self.页面恢复失败 = True
                        return True
                # 单帧过渡抖动：本次点击仍被阻断（0 点击泄漏），但不置保护锁也不发 ESC。
                self._宝石保护上次检查时间 = 0.0
                窗口说明 = f"（{过渡原因}）" if 在过渡窗 else ""
                self.置脚本状态(
                    f"[安全防抖] 中央宝石模板仅单帧命中（{命中模板}，位置{命中坐标[0]},{命中坐标[1]}）"
                    f"{窗口说明}，间隔{复核延时毫秒}ms强制复核新帧已消失；"
                    "仅暂缓本次点击，不触发宝石保护停机也不发送ESC"
                )
                return True

            self._宝石保护已触发 = True
            self.置脚本状态(
                f"[安全拦截] 连续2帧确认中央宝石/商店危险页面（{命中模板}，"
                f"位置{命中坐标[0]},{命中坐标[1]}；复核={复核详情}），"
                "禁止点击宝石、购买、补充或进入商店"
            )
            已回主页面 = self._宝石保护发送ESC并确认主页面()
            if 已回主页面:
                self._宝石保护已触发 = False
                self.页面恢复失败 = False
                self.置脚本状态(
                    "[安全拦截] 已退出危险页面并确认回到主世界主页；"
                    "取消本次点击，继续后续任务"
                )
            else:
                # 无法确认主页时保持保护锁，但不设置停止事件；上层会
                # 看到页面恢复失败并停止后续点击，不会卡死在 SystemExit。
                self.页面恢复失败 = True
                self.置脚本状态(
                    "[安全拦截] ESC后未确认主世界主页，禁止后续点击，等待人工检查"
                )
            return True
        except SystemExit:
            raise
        except Exception as 异常:
            # 单次截图/模板读取失败时不把正常操作误判成危险页面；下一次
            # 点击会按节流窗口再次检查。真正命中模板时仍然是强制拦截。
            self.置脚本状态(f"[安全拦截] 宝石页面识别暂时失败：{异常}")
            return False

    def _当前处于已确认任务面板豁免(self) -> bool:
        """处于已确认的部落竞赛/研究/战宠/军队编辑/建造菜单面板或流程时，豁免无宝石商店兜底。"""
        return bool(
            getattr(self, "_部落竞赛面板已确认", False)
            or getattr(self, "_部落竞赛流程中", False)
            or getattr(self, "_研究面板已确认", False)
            or getattr(self, "_研究流程中", False)
            or getattr(self, "_战宠流程中", False)
            or getattr(self, "_军队编辑中", False)
            or getattr(self, "_建造菜单内安全点击中", False)
        )

    @staticmethod
    def _计算画面轻量指纹(屏幕图像) -> bytes | None:
        try:
            if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.size == 0:
                return None
            return 屏幕图像[::40, ::40].tobytes()
        except Exception:
            记录当前异常()
            return None

    def _检测无宝石商店危险页(self, 屏幕图像, *, 强制: bool = False) -> tuple[bool, str]:
        """宝石模板未命中时的商店/礼包/通行证/兑换页 OCR 兜底识别。"""
        if (
            getattr(self, "_战斗中", False)
            or self._当前处于已确认任务面板豁免()
            or 屏幕图像 is None
            or not hasattr(屏幕图像, "shape")
            or getattr(屏幕图像, "size", 0) == 0
        ):
            return False, ""

        现在 = time.monotonic()
        指纹 = self._计算画面轻量指纹(屏幕图像)
        上次时间 = getattr(self, "_无宝石商店OCR上次时间", None)
        上次指纹 = getattr(self, "_无宝石商店OCR上次指纹", None)
        上次结果 = getattr(self, "_无宝石商店OCR上次结果", (False, ""))
        try:
            节流秒 = max(0.0, float(getattr(self, "无宝石商店OCR节流秒", 2.0)))
        except (TypeError, ValueError):
            节流秒 = 2.0
        if (
            not 强制
            and 上次时间 is not None
            and (现在 - float(上次时间)) < 节流秒
        ):
            if 指纹 is not None and 上次指纹 == 指纹 and isinstance(上次结果, tuple) and len(上次结果) == 2:
                return 上次结果
            return False, ""

        获取OCR = getattr(self, "获取OCR引擎", None)
        if not callable(获取OCR):
            return False, ""
        try:
            引擎 = 获取OCR()
            if 引擎 is None:
                return False, ""
            try:
                返回 = 引擎(屏幕图像, use_cls=False)
            except TypeError:
                返回 = 引擎(屏幕图像)
            结果 = 返回[0] if isinstance(返回, tuple) else 返回
        except Exception:
            记录当前异常()
            return False, ""

        有效项 = [
            项 for 项 in (结果 or [])
            if isinstance(项, (list, tuple)) and len(项) >= 2
            and not 是否右侧常驻商店HUD项(项)
        ]
        if any("重建部落城堡" in str(项[1]).replace(" ", "") for 项 in 有效项):
            # 新号重建城堡的窗写着「获取免费军队增援！」，不是礼包（12/26 一直被拦，城堡建不成）；别的字照查
            有效项 = [项 for 项 in 有效项 if "免费军队" not in str(项[1]).replace(" ", "")]
        购买页面 = 识别宝石购买页面([项[1] for 项 in 有效项])
        if 购买页面:
            判定结果 = (True, f"宝石购买页面:{购买页面}")
            self._无宝石商店OCR上次时间 = 现在
            self._无宝石商店OCR上次指纹 = 指纹
            self._无宝石商店OCR上次结果 = 判定结果
            return 判定结果

        关键词_规范 = tuple(
            dict.fromkeys(
                _规范商店危险文本(词)
                for 词 in (getattr(self, "商店危险页关键词", ()) or ())
                if _规范商店危险文本(词)
            )
        )
        词边界集 = getattr(self, "_商店词边界英文词", frozenset({"free", "offer", "pass", "ore"}))
        判定结果: tuple[bool, str] = (False, "")
        for 项 in 有效项:
            原始 = str(项[1] or "")
            if not 原始.strip():
                continue
            法币命中 = self._商店法币价格正则.search(原始)
            if 法币命中:
                判定结果 = (True, f"法币价格:{法币命中.group(0)}")
                break
            规范 = _规范商店危险文本(原始)
            命中关键词 = None
            for 词 in 关键词_规范:
                if 词 in 词边界集:
                    if re.search(rf"(?<![a-z]){re.escape(词)}(?![a-z])", 原始, re.IGNORECASE):
                        命中关键词 = 词
                        break
                elif 词 in 规范:
                    命中关键词 = 词
                    break
            if 命中关键词 is not None:
                判定结果 = (True, f"商店关键词:{命中关键词}")
                break
            付费命中 = 匹配商店付费危险词(原始)
            if 付费命中 is not None:
                判定结果 = (True, f"商店危险词:{付费命中}")
                break
        self._无宝石商店OCR上次时间 = 现在
        self._无宝石商店OCR上次指纹 = 指纹
        self._无宝石商店OCR上次结果 = 判定结果
        return 判定结果

    def _主世界商店入口禁点(self, x: int, y: int, *, 允许菜单内点击: bool = False) -> bool:
        """主世界主页下禁止点击右侧商店入口与 FREE 红点禁区。"""
        if (
            允许菜单内点击
            or getattr(self, "_战斗中", False)
            or getattr(self, "_建造菜单内安全点击中", False)
            or getattr(self, "_部落竞赛面板已确认", False)
            or getattr(self, "_军队编辑中", False)
        ):
            return False
        页面结果 = getattr(self, "_最近点击页面结果", None)
        if 页面结果 is None or getattr(页面结果, "页面", "") != "主世界主页":
            return False
        from 任务流程.世界跳转.新版界面坐标 import 计算主世界商店入口禁区

        x1, y1, x2, y2 = 计算主世界商店入口禁区()
        return x1 <= int(x) <= x2 and y1 <= int(y) <= y2

    @staticmethod
    def _多尺度匹配宝石图标(
        识图引擎,
        图像,
        模板路径,
        比例列表=(0.80, 1.00, 1.20),
    ):
        """兼容窗口缩放后的宝石图标，返回图标中心坐标。"""
        模板 = 识图引擎._安全加载模板(模板路径)
        if 模板 is None:
            return False, (0, 0)
        最佳分数 = -1.0
        最佳坐标 = (0, 0)
        for 比例 in 比例列表:
            if 比例 == 1.00:
                缩放模板 = 模板
            else:
                缩放模板 = cv2.resize(
                    模板,
                    None,
                    fx=比例,
                    fy=比例,
                    interpolation=cv2.INTER_AREA if 比例 < 1 else cv2.INTER_CUBIC,
                )
            if (
                缩放模板.size == 0
                or 缩放模板.shape[0] > 图像.shape[0]
                or 缩放模板.shape[1] > 图像.shape[1]
            ):
                continue
            _, 分数, _, 左上 = cv2.minMaxLoc(
                cv2.matchTemplate(图像, 缩放模板, cv2.TM_CCOEFF_NORMED)
            )
            if 分数 > 最佳分数:
                最佳分数 = 分数
                最佳坐标 = (
                    左上[0] + 缩放模板.shape[1] // 2,
                    左上[1] + 缩放模板.shape[0] // 2,
                )
        return 最佳分数 >= 0.86, 最佳坐标

    def _宝石保护发送ESC并确认主页面(self) -> bool:
        """只用 ESC 退出危险页，并用主城入口和资源栏确认恢复成功。"""
        def 只读确认主世界主页() -> bool:
            """确认已经在安全主页（主世界/夜世界）时只读放行，绝不追加 ESC。"""
            识别页面 = getattr(self, "识别点击画面", None)
            if not callable(识别页面):
                return False
            连续主世界 = 0
            上次安全世界 = ""
            截止时间 = time.monotonic() + 1.8
            while time.monotonic() < 截止时间:
                try:
                    try:
                        页面结果 = 识别页面(强制=True)
                    except TypeError:
                        页面结果 = 识别页面()
                    安全世界 = 是安全主页结果(页面结果, 允许空世界=True)
                except Exception:
                    记录当前异常()
                    安全世界 = ""

                if 安全世界:
                    连续主世界 = (
                        连续主世界 + 1 if 安全世界 == 上次安全世界 else 1
                    )
                    上次安全世界 = 安全世界
                    if 连续主世界 >= 2:
                        # 安全返回键因“已在主页”拒绝时会置 页面恢复失败；
                        # 这里已连续两帧确认安全主页，清掉该残留标志。
                        self.页面恢复失败 = False
                        return True
                else:
                    连续主世界 = 0
                    上次安全世界 = ""
                self.脚本延时(180)
            return False

        预设确认器 = getattr(self, "_宝石保护确认主页面", None)
        按字符按压 = getattr(getattr(self, "键盘", None), "按字符按压", None)
        if not callable(按字符按压):
            self.置脚本状态("[安全拦截] 缺少键盘控制器，未执行任何点击")
            return False

        if callable(预设确认器):
            # 测试和上层可注入确认器；生产环境走真实截图模板匹配。
            # 一次只关闭最上层危险面板；若仍未回到主页，保持锁定并
            # 交给上层下一次安全检查，绝不能连续多次 BACK 退出游戏。
            安全返回键 = getattr(self, "安全返回键", None)
            if not callable(安全返回键) or not 安全返回键(
                "宝石保护预设确认", 已确认可关闭面板=True
            ):
                if 只读确认主世界主页():
                    self.置脚本状态(
                        "[安全拦截] 安全返回键因已在安全主页而拒绝；"
                        "连续页面识别确认成功，不重复发送ESC"
                    )
                    return True
                return False
            self.置脚本状态("[安全拦截] 已发送1次ESC退出危险页面，不执行第二选择")
            if bool(预设确认器()):
                return True
            return 只读确认主世界主页()

        识图引擎 = self.获取模板识别器()
        # 危险页只允许一次 BACK。第一次通常足以关闭确认框；如果
        # 模板/截图暂时不稳定，保持保护锁并停止后续点击，避免第二次
        # BACK 在已经回到游戏根页面时把 CoC 退到启动器。
        序号 = 1
        安全返回键 = getattr(self, "安全返回键", None)
        if callable(安全返回键):
            if not 安全返回键(f"宝石保护第{序号}次", 已确认可关闭面板=True):
                if 只读确认主世界主页():
                    self.置脚本状态(
                        f"[安全拦截] 安全返回键因已在安全主页而拒绝；"
                        f"第{序号}次页面复核确认成功，不重复发送ESC"
                    )
                    return True
                return False
        else:
            self.置脚本状态("[安全拦截] 缺少安全返回键入口，未发送ESC")
            return False
        self.脚本延时(180)
        try:
            屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            有家乡进攻按钮, _, _ = 识图引擎.执行匹配(
                屏幕图像,
                "家乡进攻图标.bmp|家乡进攻图标1.bmp|家乡进攻图标2.bmp|家乡进攻图标3.bmp",
                相似度阈值=0.88,
            )
            有主世界资源栏, _, _ = 识图引擎.执行匹配(
                屏幕图像,
                "主世界圣水图标.bmp",
                相似度阈值=0.88,
            )
            if 有家乡进攻按钮 and 有主世界资源栏:
                self.置脚本状态(f"[安全拦截] 第{序号}次ESC后确认主世界主页")
                return True
        except Exception as 异常:
            self.置脚本状态(f"[安全拦截] 第{序号}次主页确认失败：{异常}")

        # 固定模板可能因 MuMu 显示层、窗口缩放或国际服主题变化而漏检，
        # 但同一帧的页面识别已经能够可靠确认“主世界主页”。如果这里
        # 直接判失败，入口任务会把已成功退出危险页的状态锁死，形成
        # “已回主页但无法继续”的假故障。使用页面识别做只读兜底，要求
        # 连续两帧高置信主世界；不再发送第二次 ESC，也不点击任何控件。
        if 只读确认主世界主页():
            self.置脚本状态(
                f"[安全拦截] 第{序号}次ESC后通过页面识别确认安全主页"
            )
            return True
        if self._保护锁下点红叉回主页(只读确认主世界主页):
            return True
        self.置脚本状态(
            "[安全拦截] ESC后页面识别未连续确认安全主页（主世界/夜世界），保持保护锁"
        )
        return False

    def _保护锁下点红叉回主页(self, 确认主页) -> bool:
        """rc296：宝石窗退掉后底下还露着升级窗、建造菜单时，只点它们右上角的红叉。

        12/18 23:40 圣水不够弹出宝石补足窗，返回键退掉后露出升级窗，保护锁连红叉也
        不让点，待命里每 10 秒重复一次直到人工关窗。红叉只会关窗，不会花任何东西；
        每一下都要两张新画面在同一位置看到红叉才点，最多点 3 下。
        """
        def 找红叉():
            图 = self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            点 = self._检测升级详情弹窗关闭点(图)
            if 点 is not None:
                return int(点[0]), int(点[1]), "升级窗"
            框 = self._获取点击页面识别器().定位建造菜单关闭按钮(图)
            if 框 is not None:
                return round((框[0] + 框[2]) / 2), round((框[1] + 框[3]) / 2), "建造菜单"
            return None

        点过 = 0
        try:
            while 点过 < 3:
                甲 = 找红叉()
                if 甲 is None:
                    break
                self.脚本延时(350)
                乙 = 找红叉()
                if 乙 is None or 甲[2] != 乙[2] or max(abs(甲[0] - 乙[0]), abs(甲[1] - 乙[1])) > 6:
                    break
                self.置脚本状态(f"[安全拦截] 宝石窗已退掉，底下露出{乙[2]}，只点右上角红叉{乙[0]},{乙[1]}关掉")
                原锁 = getattr(self, "_宝石保护已触发", False)
                self._宝石保护已触发 = False
                try:
                    成功 = self.点击已确认安全按钮(乙[0], 乙[1], 延时=700)
                finally:
                    self._宝石保护已触发 = 原锁
                if not 成功:
                    break
                点过 += 1
        except Exception:
            记录当前异常()
        return bool(点过) and 确认主页()

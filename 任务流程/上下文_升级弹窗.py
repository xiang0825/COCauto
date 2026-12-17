"""任务上下文的“升级完成弹窗 / 英雄升级详情”识别与自动确认（第 15 项从基础任务框架.py 拆出）。

方法原样搬移，由 ``任务上下文`` 继承；调用方式不变。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import time
from typing import Any

from 工具包.商店安全词 import (
    _规范文本 as _规范商店危险文本,
    匹配商店付费危险词,
    商店付费危险词_规范,
)


class 升级弹窗Mixin:
    @staticmethod
    def _规范升级弹窗OCR文本(文本: Any) -> str:
        """把升级弹窗 OCR 文本压缩成便于安全匹配的形式。"""
        return str(文本 or "").strip().lower().replace(" ", "").replace("\n", "")

    @classmethod
    def _OCR确认英雄升级详情(cls, OCR结果) -> bool:
        """确认当前详情卡属于英雄，而不是普通建筑升级卡。

        英雄详情页同样会露出“取消/立即完成”和右上角红色 X。若只看
        这些通用结构，主页点击护栏会把英雄详情当成普通建筑详情关闭，
        使英雄任务永远拿不到升级页。这里要求英雄名称（或英雄殿堂）
        与升级详情结构同时出现，才把页面交回英雄任务处理。
        """
        文本 = "".join(
            cls._规范升级弹窗OCR文本(项[1])
            for 项 in (OCR结果 or [])
            if isinstance(项, (list, tuple)) and len(项) > 1
        )
        if not 文本:
            return False
        # 国际服测试服可能返回繁体或少量简繁混合 OCR。
        for 原字, 新字 in {
            "蠻": "蛮", "靈": "灵", "飛": "飞", "戰": "战",
            "護": "护", "龍": "龙", "級": "级", "餘": "余",
            "將": "将", "傷": "伤", "類": "类", "擊": "击",
            "間": "间", "動": "动", "時": "时", "確": "确",
            "進": "进", "認": "认", "軍": "军", "隊": "队", "築": "筑",
        }.items():
            文本 = 文本.replace(原字, 新字)
        英雄别名 = ("野人之王", "野面人之王", "野离人之王", "野畜人之王", "写航女皇", "亡昊王子")
        有英雄名称 = any(名称 in 文本 for 名称 in (*cls.英雄详情英雄名称, *英雄别名))
        # 旧测试服把蛮王标题误读为「将巨人升至…」。仅兼容完整标题和完整属性，
        # 普通「巨人」名称、研究页或单独的属性组合都不能触发此分支。
        if 文本.startswith("将巨人升至") and "研究" not in 文本 and "军队升级" not in 文本:
            有英雄名称 |= all(词 in 文本 for 词 in (
                "生命值", "每秒伤害值", "所需空间", "移动速度", "升级时间", "确认",
            ))
        # “将英雄殿堂升至8级？”升级的是英雄殿堂这座普通建筑，而不是英雄本身；
        # 不能把它交给英雄任务，否则普通建筑升级关闭护栏会拒关并卡进安全待命。
        if "将英雄殿堂升至" in 文本 or ("英雄殿堂" in 文本 and "升至" in 文本 and not 有英雄名称):
            return False
        有英雄殿堂 = "英雄殿堂" in 文本
        有基础升级结构 = any(词 in 文本 for 词 in cls.英雄详情升级词) and any(
            词 in 文本 for 词 in cls.英雄详情升级结构词
        )
        有确认升级结构 = (
            "升至" in 文本
            and any(词 in 文本 for 词 in ("确认", "升级时间", "通行证"))
        )
        有升级结构 = 有基础升级结构 or 有确认升级结构
        return (有英雄名称 or 有英雄殿堂) and 有升级结构

    def _当前画面是英雄升级详情(self, 屏幕图像) -> bool:
        """用同一帧 OCR 判断是否应交给英雄任务继续处理。"""
        try:
            OCR返回 = self.获取OCR引擎()(屏幕图像)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            return self._OCR确认英雄升级详情(OCR结果)
        except Exception:
            # 护栏 OCR 失败时不能授权任何点击，交给原有普通护栏继续
            # 按“未知/不可确认”处理。
            记录当前异常()
            return False

    @staticmethod
    def _解析升级弹窗OCR框(识别项) -> tuple[float, float, float, float] | None:
        """兼容 RapidOCR 四点框和测试中常用的矩形框格式。"""
        if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
            return None
        框 = 识别项[0]
        try:
            if len(框) == 4 and all(
                isinstance(点, (list, tuple)) and len(点) >= 2 for 点 in 框
            ):
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                return min(xs), min(ys), max(xs), max(ys)
            if len(框) == 4 and all(isinstance(值, (int, float)) for 值 in 框):
                x1, y1, x2, y2 = (float(值) for 值 in 框)
                return min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)
        except (TypeError, ValueError, IndexError):
            return None
        return None

    def _同帧已确认干净主页(self, 屏幕图像) -> bool:
        if 屏幕图像 is None:
            return False
        try:
            结果 = self._获取点击页面识别器().识别(屏幕图像)
        except Exception:
            记录当前异常()
            return False
        try:
            可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            可信度 = 0.0
        return getattr(结果, "页面", "") in {"主世界主页", "夜世界主页"} and 可信度 >= 0.70

    def _识别升级完成弹窗(self, 屏幕图像) -> dict[str, Any] | None:
        """只返回经过文字和位置双重确认的升级完成弹窗候选。

        这里故意不使用“确定”按钮模板单独做触发条件。CoC 的胜利、
        登录、商店和购买页面都可能有相同按钮，必须先看到明确的升级/能力
        完成文字，才能把底部按钮交给自动确认流程。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None
        try:
            高, 宽 = 屏幕图像.shape[:2]
            左, 上 = 80, 45
            右, 下 = min(int(宽), 780), min(int(高), 590)
            if 右 <= 左 or 下 <= 上:
                return None
            区域 = 屏幕图像[上:下, 左:右]
            OCR返回 = self.获取OCR引擎()(区域)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            OCR结果 = OCR结果 or []
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("升级完成弹窗OCR", 异常)
            else:
                上次错误 = float(getattr(self, "_升级完成弹窗错误时间", 0.0))
                当前时间 = time.monotonic()
                if 当前时间 - 上次错误 >= 5.0:
                    self.置脚本状态(f"升级完成弹窗识别暂时失败：{异常}")
                    self._升级完成弹窗错误时间 = 当前时间
            return None

        规范项 = []
        for 识别项 in OCR结果:
            if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
                continue
            文本 = self._规范升级弹窗OCR文本(识别项[1])
            if not 文本:
                continue
            框 = self._解析升级弹窗OCR框(识别项)
            if 框 is None:
                continue
            x1, y1, x2, y2 = 框
            规范项.append((文本, (x1 + 左, y1 + 上, x2 + 左, y2 + 上)))

        if not 规范项:
            return None
        全部文本 = "".join(文本 for 文本, _ in 规范项)
        # “立即完成/使用宝石/商店”优先级最高，哪怕 OCR 同时误识别出
        # “升级完成”，也绝不能自动点击。
        危险词 = tuple(dict.fromkeys((
            "宝石", "商店", "购买", "补充", "使用宝石", "花费宝石",
            "立即完成", "立即升级", "gems", "shop", "buy", "finishnow",
        ) + 商店付费危险词_规范))
        规范全部文本 = _规范商店危险文本(全部文本)
        if any(词 in 规范全部文本 for 词 in 危险词) or 匹配商店付费危险词(全部文本) is not None:
            return None

        完成词 = (
            "升级完成", "升级完毕", "研究完成", "研究完毕", "建筑完成",
            "建筑升级完成", "英雄升级完成", "战宠升级完成", "能力已解锁",
            "解锁能力", "能力升级完成", "upgradecomplete", "upgradecompleted",
            "researchcomplete", "buildingcomplete", "abilityunlocked",
            "给予能力", "授予能力", "获得能力", "giveability",
        )
        命中完成词 = next((词 for 词 in 完成词 if 词 in 全部文本), None)
        if not 命中完成词:
            return None

        确认词 = ("确认", "确定", "继续", "confirm", "ok")
        候选按钮 = []
        for 文本, (x1, y1, x2, y2) in 规范项:
            if not any(词 in 文本 for 词 in 确认词):
                continue
            中心x = (x1 + x2) / 2
            中心y = (y1 + y2) / 2
            # 只接受中央弹窗下方的按钮，屏蔽资源栏、地图和右上角控件。
            if 250 <= 中心x <= 760 and 385 <= 中心y <= 570:
                候选按钮.append((中心y, 中心x, int(round(中心x)), int(round(中心y)), 文本))
        if not 候选按钮:
            return None

        _, _, 按钮x, 按钮y, 按钮文本 = max(候选按钮)
        return {
            "完成词": 命中完成词,
            "确认文本": 按钮文本,
            "确认点": (按钮x, 按钮y),
            "摘要": f"{命中完成词}+{按钮文本}",
        }

    def 自动确认升级完成弹窗(self) -> bool:
        """低频检查并安全确认升级完成弹窗，返回本次是否点击。

        默认关闭，用户在“任务计划 -> 升级完成弹窗确认”中开启后才运行。
        同一弹窗必须连续两次识别成功才会点击，避免过渡帧或 OCR 偶发误报。
        """
        if getattr(self, "_升级完成弹窗检查中", False):
            return False
        if (
            getattr(self, "_内存保护已触发", False)
            or bool(getattr(self, "_战斗中", False))
        ):
            return False
        # 2026-11-26 19:44 实机：部落竞赛点开活动列表后，这里的近整屏 OCR
        # 在文字最多的活动列表上同步跑了约 3 分钟，主循环无日志、步骤超时
        # 也轮不到判断。部落竞赛流程自己会关回主页，期间不做这项维护检查。
        if self._部落竞赛占用画面():
            return False

        当前时间 = time.monotonic()
        上次检查 = float(getattr(self, "_升级完成弹窗检查时间", 0.0))
        检查间隔 = self._升级完成弹窗检查间隔()
        if 当前时间 - 上次检查 < 检查间隔:
            return False
        # 把间隔闸门放在配置读取之前。脚本延时调度器会反复调用本方法，
        # 只在真正到期时查询玩家设置，避免待机期间每秒多次读取 SQLite。
        self._升级完成弹窗检查时间 = 当前时间

        try:
            if not bool(getattr(self.设置, "是否自动确认升级完成", False)):
                return False
        except Exception:
            记录当前异常()
            return False
        # 升级完成弹窗会持续显示，不需要高频 OCR。5 秒一帧可以明显
        # 降低 RapidOCR native session 和 ADB screencap 的长期提交内存，
        # 同时保留两帧确认，避免误点。
        # 任务计划进入小时级冷却时，页面已经在本轮末尾确认过，
        # 不需要每 5 秒启动一次 ADB screencap/OCR。仍保留低频检查，
        # 这样升级完成弹窗不会被永久漏掉，同时显著降低长期运行压力。
        self._升级完成弹窗检查中 = True
        try:
            # 先执行现有宝石/商店护栏。它只会在明确危险模板命中时发送
            # 一次安全 ESC；命中后本次升级确认检查立即结束，绝不抢点。
            if self.检查宝石商店危险页面():
                self._升级完成弹窗候选 = None
                return False
            页面结果 = getattr(self, "_最近点击页面结果", None)
            if 页面结果 is not None and 页面结果.页面 in {"战斗中", "战斗结算", "战斗过渡"}:
                return False
            # 已高置信识别为活动列表/竞赛面板时肯定不是升级完成弹窗，
            # 不对这些文字最多的页面做整屏 OCR。
            if 页面结果 is not None and getattr(页面结果, "页面", "") in self._非升级弹窗文字页:
                return False

            # 宝石护栏刚刚已经拿过一张画面；这里复用短缓存，避免一次
            # 检查连续启动两次 screencap，尤其避免长期运行时拖高模拟器。
            屏幕图像 = self._获取点击识别截图(强制=False)
            if self._同帧已确认干净主页(屏幕图像):
                # 升级完成弹窗会压暗背景，页面识别器不会判成主页；同帧已高置信
                # 确认主/夜世界主页时跳过这次近整屏 OCR（约 300ms）。
                self._升级完成弹窗候选 = None
                return False
            候选 = self._识别升级完成弹窗(屏幕图像)
            if not 候选:
                self._升级完成弹窗候选 = None
                return False

            确认点 = 候选["确认点"]
            指纹 = (候选["完成词"], 候选["确认文本"], round(确认点[0] / 8), round(确认点[1] / 8))
            上次候选 = getattr(self, "_升级完成弹窗候选", None)
            if not isinstance(上次候选, tuple) or len(上次候选) != 2:
                self._升级完成弹窗候选 = (指纹, 当前时间)
                self.置脚本状态(f"升级完成弹窗待二次确认：{候选['摘要']}")
                return False
            旧指纹, 旧时间 = 上次候选
            if 旧指纹 != 指纹 or 当前时间 - float(旧时间) > 4.0:
                self._升级完成弹窗候选 = (指纹, 当前时间)
                self.置脚本状态(f"升级完成弹窗识别已更新，等待稳定确认：{候选['摘要']}")
                return False

            self._升级完成弹窗点击中 = True
            try:
                点击成功 = self.点击已确认安全按钮(
                    确认点[0], 确认点[1], 延时=180
                )
            finally:
                self._升级完成弹窗点击中 = False
            if 点击成功:
                self._升级完成弹窗候选 = None
                self.置脚本状态(
                    f"升级完成弹窗已确认：{候选['摘要']}，点击{确认点[0]},{确认点[1]}"
                )
                return True
            self.置脚本状态("升级完成弹窗确认按钮输入被拒绝，保持当前画面不重复点击")
            self._升级完成弹窗候选 = None
            return False
        finally:
            self._升级完成弹窗检查中 = False

    _非升级弹窗文字页 = frozenset({"活动弹窗", "部落竞赛面板", "部落竞赛任务详情"})

    def _部落竞赛占用画面(self) -> bool:
        """部落竞赛流程进行中（含已打开活动列表/竞赛面板）时返回 True。"""
        return bool(
            getattr(self, "_部落竞赛流程中", False)
            or getattr(self, "_部落竞赛面板已确认", False)
        )

    def _升级完成弹窗检查间隔(self) -> float:
        """返回升级完成弹窗的维护检查间隔（秒）。"""
        return 30.0 if bool(getattr(self, "_任务计划长时间等待", False)) else 5.0

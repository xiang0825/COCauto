from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import re
import time

import cv2
import numpy as np

from 任务流程.基础任务框架 import 基础任务, 任务上下文
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 任务流程.主世界打鱼 import 匹配等待
from 任务流程.主世界打鱼.搜索页面识别 import 搜索页面识别器
from 任务流程.世界跳转.新版界面坐标 import 主世界战斗菜单, 锚定
from 模块.检测.页面识别器 import 页面识别器


class 打开进攻页面任务(基础任务):
    匹配等待最长秒 = 180.0
    """从主世界进入敌方搜索页。

    这里不能再依赖固定的第三次坐标点击。MuMu/其他模拟器的实际画布
    可能是 1280×720，而任务坐标是 800×600；固定点会落在军队页的空白
    区域，随后搜索任务就会一直等待“下一个”按钮。改为从归一化画面中
    找右下角绿色“攻击!”按钮，并在点击后确认搜索页已经出现。
    """

    _参考宽度 = 800
    _参考高度 = 600
    _军队容量检查间隔秒 = 2.0
    _最低可进攻容量百分比 = 90
    _入口战斗连续确认帧数 = 4
    # 测试服/网络切换可能在入口点击后超过45秒才给出稳定的战斗锚点；
    # 入口已经发送过攻击输入时，超时边界仍只读确认一小段时间，不能
    # 把正在进行的战斗误报成“入口失败”而跳过下兵。
    _进攻入口超时后确认秒 = 20.0

    @staticmethod
    def _已收到停止请求(上下文: 任务上下文) -> bool:
        """停止信号必须在任何入口点击前重新检查。"""
        事件 = getattr(上下文, "停止事件", None)
        return bool(事件 is not None and 事件.is_set())

    @staticmethod
    def _标记本场资源评分不可用(上下文: 任务上下文, 原因: str) -> None:
        """记录没有敌方搜索页时的真实状态，禁止沿用上一场评分。"""
        上下文.本场资源易窃取评分 = None
        上下文.本场资源评估 = {
            "状态": "不可用",
            "评分": None,
            "原因": 原因,
        }
        上下文.本场资源评分状态 = "不可用"
        上下文.本场资源评分说明 = 原因
        上下文.本场目标战利品 = {
            "金币": None,
            "圣水": None,
            "黑油": None,
            "战利品评分": None,
            "资源易窃取评分": None,
            "资源易窃取评分依据": dict(上下文.本场资源评估),
            "资源评分状态": "不可用",
            "资源评分原因": 原因,
        }
        上下文.置脚本状态(
            f"本场未经过敌方搜索页，资源战利品/易窃取评分不可用：{原因}；"
            "不沿用上一场评分，不伪造评分数据，继续交给战斗流程"
        )


    @staticmethod
    def _关闭军队配置页回主页(上下文) -> bool:
        """军队未满跳过进攻时安全关闭「我的军队」/战斗模式页回到主世界主页，避免阻塞后续任务。"""
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return False
        for _ in range(5):
            try:
                try:
                    页面结果 = 识别(强制=True)
                except TypeError:
                    页面结果 = 识别()
                页面名 = str(getattr(页面结果, "页面", "") or "")
            except Exception:
                记录当前异常()
                return False
            if 页面名 == "主世界主页":
                return True
            if 页面名 == "军队配置页":
                关闭点 = (772, 55)
                try:
                    op = getattr(上下文, "op", None)
                    取图 = getattr(op, "获取屏幕图像cv", None)
                    图 = 取图(0, 0, 800, 600, 强制刷新=True) if callable(取图) else None
                    if 图 is not None:
                        from 任务流程.日常 import 每日领取
                        import cv2 as _cv2

                        缩图 = _cv2.resize(图, (800, 600), interpolation=_cv2.INTER_AREA)
                        红叉 = 每日领取.找红叉(缩图)
                        if 红叉 is not None:
                            关闭点 = 红叉
                except Exception:
                    记录当前异常()
                安全点 = getattr(上下文, "点击已确认安全按钮", None)
                if callable(安全点):
                    安全点(int(关闭点[0]), int(关闭点[1]), 延时=900)
                else:
                    点击 = getattr(上下文, "点击", None)
                    if callable(点击):
                        点击(int(关闭点[0]), int(关闭点[1]), 延时=900, 是否精确点击=True)
                continue
            if 页面名 in {"主世界战斗模式选择", "未知"}:
                键盘 = getattr(上下文, "键盘", None)
                按键 = getattr(键盘, "按键按压", None) if 键盘 is not None else None
                if callable(按键):
                    try:
                        按键("esc")
                    except Exception:
                        记录当前异常()
                        break
                    延时 = getattr(上下文, "脚本延时", None)
                    if callable(延时):
                        延时(900)
                    continue
            break
        try:
            页面结果 = 识别(强制=True)
        except Exception:
            记录当前异常()
            return False
        return str(getattr(页面结果, "页面", "") or "") == "主世界主页"

    @staticmethod
    def _清除陈旧自动配兵签名(上下文) -> None:
        """军队长期处于未满（如 120/300）时清空配兵签名缓存，确保下轮自动配兵立即补满。"""
        设置 = getattr(上下文, "设置", None)
        if not getattr(设置, "是否自动配置军队", False):
            return
        上下文._本次运行已配兵签名 = None
        上下文._本次运行配兵尝试 = {}
        数据库 = getattr(上下文, "数据库", None)
        if 数据库 is not None and hasattr(数据库, "更新状态"):
            try:
                from 任务流程.军队配置.编辑军队 import 状态类型

                数据库.更新状态(状态类型, {})
            except Exception:
                记录当前异常()

    def 执行(self) -> bool:
        上下文 = self.上下文
        if self._已收到停止请求(上下文):
            上下文.置脚本状态("打开进攻页面收到停止请求，禁止发送入口点击")
            return False
        # 这个标志只代表“本轮入口已确认，但军队还在恢复”，由上层
        # 主世界任务消费；每次新建入口任务前先清除，避免把上一轮状态
        # 带入下一轮。
        上下文._军队未满待机 = False
        上下文._排位核验 = None
        上下文._本场为排位赛 = False
        上下文._排位要求满兵 = False
        # 入口状态只属于本次执行。若过渡帧恰好跨过45秒截止点，
        # ``_识别已存在的战斗页面`` 记录的本轮战斗证据仍应交给下兵流程，
        # 但不能把上一场战斗的证据带入下一轮。
        上下文._进攻入口最近确认战斗时间 = 0.0
        上下文.置脚本状态("开始进攻,打开进攻页面")
        # 机器人可能在上一场战斗中被关闭或因 ADB 短暂异常重新启动。
        # 这时画面已经不是主世界，不能继续点击固定入口，否则一次
        # 恢复就会把输入发到战场、结算页或其它遮罩层。先把已有战斗
        # 状态交给后面的进攻/回营状态机接管。
        既有页面 = self._识别已存在的战斗页面(上下文, 强制=True)
        if 既有页面 == "战斗中":
            上下文._入口已进入战斗 = True
            self._标记本场资源评分不可用(
                上下文, "启动时已在战斗页，当前画面没有可评分的敌方搜索页"
            )
            上下文.置脚本状态("启动时已确认仍在战斗页，跳过主世界入口和搜索页点击")
            return True
        if 既有页面 == "战斗结算":
            上下文._入口已进入结算 = True
            上下文.置脚本状态("启动时已确认仍在战斗结算页，跳过主世界入口和搜索页点击")
            return True
        if 既有页面 == "战斗奖励选择":
            选择 = getattr(上下文, "尝试选择战斗奖励", None)
            if callable(选择) and 选择():
                上下文._入口已进入战斗 = True
                self._标记本场资源评分不可用(
                    上下文, "启动时停在战斗奖励页，当前画面没有可评分的敌方搜索页"
                )
                上下文.置脚本状态("启动时在战斗奖励页，已选择奖励并交给战斗流程")
                return True
            上下文.页面恢复失败 = True
            上下文.停止事件.set()
            上下文.置脚本状态(
                "启动时检测到战斗奖励选择页，禁止自动选择奖励并停止输入"
            )
            return False
        if 既有页面 == "联赛概况弹窗":
            if not self._关闭已确认联赛概况弹窗(上下文):
                return False
            上下文.置脚本状态(
                "启动时关闭已确认的联赛概况弹窗，并重新确认主世界主页"
            )
        if 既有页面 == "宝箱领奖页":
            清理领奖 = getattr(上下文, "清理宝箱领奖页", None)
            if not callable(清理领奖) or not 清理领奖():
                上下文.置脚本状态(
                    "检测到宝箱领奖页但未能安全收起，禁止打开进攻页面"
                )
                return False
            上下文.置脚本状态(
                "已安全收起宝箱领奖页，重新确认主世界主页后继续进攻准备"
            )
        if 既有页面 is None:
            敲宝箱结果 = self._处理敲宝箱页(上下文)
            if 敲宝箱结果 is False:
                return False
        if getattr(上下文, "_主世界战斗模式选择页", False):
            普通战斗点 = self._定位已确认模式页普通按钮(上下文)
            if 普通战斗点 is None:
                上下文.置脚本状态(
                    "模式选择页未能连续复核普通/排位按钮；不点击并保留当前画面"
                )
                return False
            if self._已收到停止请求(上下文):
                上下文.置脚本状态("模式选择页按钮确认后收到停止请求，禁止点击")
                return False
            self._读取胜利之星状态(上下文)
            排位决策 = self._评估模式页排位动作(上下文)
            if 排位决策["动作"] == "报名":
                点击安全按钮 = getattr(上下文, "点击已确认安全按钮", None)
                报名点 = 排位决策["坐标"]
                if callable(点击安全按钮) and 报名点 and 点击安全按钮(
                    报名点[0], 报名点[1], 延时=900
                ):
                    上下文.置脚本状态(
                        f"已点击排位报名按钮{报名点[0]},{报名点[1]}，继续进入常规战"
                    )
            目标按钮点 = 普通战斗点
            if 排位决策["动作"] == "进攻" and 排位决策["坐标"]:
                目标按钮点 = 排位决策["坐标"]
                上下文._本场为排位赛 = True
                上下文._排位要求满兵 = True
            elif getattr(上下文, "_仅排位赛任务", False):
                上下文._本场为排位赛 = False
                上下文._排位要求满兵 = False
                上下文._排位本轮跳过 = True
                上下文.置脚本状态(
                    f"仅排位赛任务：当前不可开打排位（{排位决策['原因']}），安全关闭模式页回主页"
                )
                self._关闭军队配置页回主页(上下文)
                上下文._主世界战斗模式选择页 = False
                return True
            else:
                上下文._本场为排位赛 = False
                上下文._排位要求满兵 = False
            点击安全按钮 = getattr(上下文, "点击已确认安全按钮", None)
            if not callable(点击安全按钮) or not 点击安全按钮(
                目标按钮点[0], 目标按钮点[1], 延时=700
            ):
                上下文._本场为排位赛 = False
                上下文._排位要求满兵 = False
                上下文.置脚本状态(
                    "排位搜索对手按钮安全点击失败，保留模式选择页"
                    if 目标按钮点 != 普通战斗点
                    else "普通对战按钮安全点击失败，保留模式选择页"
                )
                return False
            上下文._主世界战斗模式选择页 = False
            if 上下文._本场为排位赛:
                上下文.置脚本状态(
                    f"两帧确认模式页并允许进入排位配置页，点击排位搜索对手{目标按钮点[0]},{目标按钮点[1]}（要求满兵 100%）"
                )
            else:
                上下文.置脚本状态(
                    f"两帧确认模式页，只选择左侧普通对战按钮{普通战斗点[0]},{普通战斗点[1]}；不点排位报名"
                )
            return self._等待并点击攻击按钮(
                上下文,
                主世界入口已点击=True,
                模式页普通对战已点击=True,
            )
        # 升级详情面板可能在战后或收集资源后自动弹出。先用安全关闭
        # 按钮处理它并确认主页，绝不让后面的两个入口点击落到遮罩层。
        关闭升级面板 = getattr(上下文, "关闭升级详情弹窗", None)
        if callable(关闭升级面板):
            关闭升级面板()
            if getattr(上下文, "页面恢复失败", False):
                上下文.置脚本状态(
                    "升级详情弹窗关闭后未确认主世界主页，禁止打开进攻页面"
                )
                return False
        关闭误开 = getattr(上下文, "关闭误开的窗口", None)
        if callable(关闭误开):
            关闭误开("打开进攻页面前")
        # 选中建筑详情面板不是升级弹窗：它会保留主页锚点和攻击按钮，
        # 但吞掉攻击点击。只有上下文识别到安全右上角 X 时才关闭，
        # 不发送 ESC，也不触碰“立即完成/宝石/商店”。
        清理活动 = getattr(上下文, "清理主世界活动弹窗", None)
        if callable(清理活动):
            if 清理活动():
                if getattr(上下文, "页面恢复失败", False):
                    上下文.置脚本状态(
                        "主世界建筑详情面板关闭后未确认页面，禁止打开进攻页面"
                    )
                    return False
                上下文.脚本延时(250)
        # rc182：进攻侦察视角沿用主页缩放；主页被拉近（人工捏合、游戏触控卡住）
        # 时搜敌会一直识别不到资源建筑。进攻前先自检并拉回最远视距；失败不阻断，
        # 下面仍要求两帧主页确认后才点入口。
        确保视距 = getattr(上下文, "确保主页最远视距", None)
        if callable(确保视距):
            try:
                确保视距()
            except Exception as 异常:
                上下文.置脚本状态(f"[视距自检] 异常已忽略：{异常}")
        if not self._确认主世界主页(上下文):
            上下文.置脚本状态(
                "打开进攻页面已阻断：未连续确认主世界主页，禁止误点夜世界或其它页面"
            )
            return False
        if self._已收到停止请求(上下文):
            上下文.置脚本状态("主世界主页确认后收到停止请求，禁止点击进攻入口")
            return False
        开箱数 = lambda: int(getattr(上下文, "_主世界胜利之星宝箱次数", 0) or 0)  # noqa: E731
        开箱前 = 开箱数()
        点到 = 上下文.点击(*锚定(主世界战斗菜单), 延时=1000)
        if 点到 is False and 开箱数() > 开箱前 and not self._已收到停止请求(上下文) and self._确认主世界主页(上下文):
            # rc377：点之前正好弹出宝箱页（12/23 16:41），护栏敲开它、回到主页，但这次点击不算；再点一次就行。
            上下文.置脚本状态("刚敲完宝箱回到主页，再点一次进攻")
            点到 = 上下文.点击(*锚定(主世界战斗菜单), 延时=1000)
        if not 点到:
            上下文.置脚本状态("打开进攻页面失败：主世界进攻入口未点击")
            return False
        # 主世界攻击入口会先打开“多人游戏/单人模式/教学模式”选择面板。
        # 旧版直接点击固定的 (156,426)，在自适应画布和繁体布局下可能
        # 落在面板空白处；现在交给下面的状态机动态识别“寻找战斗目标”，
        # 再进入军队配置页，不再发送第二个盲点。
        return self._等待并点击攻击按钮(上下文, 主世界入口已点击=True)

    @staticmethod
    def _读取胜利之星状态(上下文) -> None:
        """拿星模式下在模式页顺手 OCR 胜利之星倒计时（只读，不点击）。"""
        from 任务流程.主世界打鱼 import 排位状态

        排位状态.顺手读取(上下文)
        if not getattr(上下文, "_拿星模式", False):
            return
        OCR = getattr(上下文, "局部OCR", None)
        if not callable(OCR):
            return
        try:
            from 任务流程.日常 import 主世界星级奖励

            冷却秒 = 主世界星级奖励.记录模式页读数(
                上下文, OCR(主世界星级奖励.模式页星级OCR区域)
            )
        except Exception as 异常:
            上下文.置脚本状态(f"胜利之星倒计时读取失败，按未领取继续：{异常}")
            return
        if 冷却秒 and not getattr(上下文, "_空档拿星", False):
            # 今日已领：这一场按普通资源模式打，打完由任务判定完成。
            # rc290：空档打仗是为了三星给的符石，和当天奖励领没领无关，继续用拿星打法。
            上下文._拿星模式 = False

    @staticmethod
    def _评估模式页排位动作(上下文, 模式页图像=None) -> dict:
        """默认关闭；只有用户开启自动报名/自动打排位时才评估右侧排位卡。"""
        try:
            from 任务流程.主世界打鱼 import 排位状态

            return 排位状态.检查是否可打排位(上下文, 模式页图像)
        except Exception:
            记录当前异常()
            return {"动作": "无", "坐标": None, "原因": "排位评估异常", "状态信息": None}

    @classmethod
    def _读排位进攻弹窗(cls, 上下文, 屏幕图像: np.ndarray) -> dict | None:
        """只认「确认进攻…消耗一次进攻机会」这一个弹窗，返回两个按钮的位置；别的弹窗返回 None。"""
        获取OCR = getattr(上下文, "获取OCR引擎", None)
        if not callable(获取OCR) or not isinstance(屏幕图像, np.ndarray) or 屏幕图像.size == 0:
            return None
        图像 = 屏幕图像
        if 图像.shape[1] != cls._参考宽度 or 图像.shape[0] != cls._参考高度:
            图像 = cv2.resize(
                图像,
                (cls._参考宽度, cls._参考高度),
                interpolation=cv2.INTER_AREA,
            )
        左, 上, 右, 下 = 200, 120, 600, 450
        try:
            返回 = 获取OCR()(图像[上:下, 左:右])
        except Exception:
            记录当前异常()
            return None
        条目们 = 返回[0] if isinstance(返回, tuple) else 返回
        解析行: list[tuple[str, int, int]] = []
        for 项 in 条目们 or ():
            try:
                框, 文 = 项[0], str(项[1] or "").strip()
                cx = int((框[0][0] + 框[2][0]) / 2) + 左
                cy = int((框[0][1] + 框[2][1]) / 2) + 上
                解析行.append((文, cx, cy))
            except Exception:
                记录当前异常()
                continue
        全文 = "".join(文 for 文, _, _ in 解析行)
        if any(词 in 全文 for 词 in ("宝石", "商店", "购买", "立即完成", "￥", "$")):
            return None
        if "确认进攻" not in 全文 or not any(
            词 in 全文 for 词 in ("消耗一次进攻", "进攻机会", "做好准备")
        ):
            return None
        点 = {"进攻": None, "取消": None}
        for 文, cx, cy in 解析行:
            if not 355 <= cy <= 445:
                continue
            if "取消" in 文 and 240 <= cx <= 400:
                点["取消"] = 点["取消"] or (cx, cy)
            elif 410 <= cx <= 560 and "确认" not in 文 and "取消" not in 文 and (
                any(词 in 文 for 词 in ("进攻", "进政", "进功", "攻击", "Attack"))
                or ("进" in 文 and len(文) <= 4)
            ):
                点["进攻"] = 点["进攻"] or (cx, cy)
        return 点

    @classmethod
    def _取消排位进攻弹窗(cls, 上下文, 屏幕图像: np.ndarray, 弹窗: dict | None = None) -> bool:
        """点「取消」退回军队页，不消耗进攻次数。"""
        弹窗 = 弹窗 or cls._读排位进攻弹窗(上下文, 屏幕图像)
        点击安全按钮 = getattr(上下文, "点击已确认安全按钮", None)
        if not 弹窗 or not 弹窗["取消"] or not callable(点击安全按钮):
            return False
        return bool(点击安全按钮(弹窗["取消"][0], 弹窗["取消"][1], 延时=800))

    def _关掉残留排位弹窗(self, 上下文) -> bool:
        """入口超时了「确认进攻」还开着：取消、回主页，这一轮按没打成跳过，不当故障。"""
        try:
            图 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            if not self._取消排位进攻弹窗(上下文, 图):
                return False
        except Exception:
            记录当前异常()
            return False
        上下文._排位核验 = None
        上下文.置脚本状态("入口等太久，排位「确认进攻」还开着：已取消并回主页，不消耗进攻次数，下一轮再打")
        self._关闭军队配置页回主页(上下文)
        上下文._军队未满待机 = True   # 上层按“这一轮没打成”跳过
        return True

    @classmethod
    def _检测并确认排位进攻弹窗(cls, 上下文, 屏幕图像: np.ndarray) -> bool:
        """识别排位赛点击进攻后弹出的「确认进攻」二次确认弹窗并点击「进攻！」正式开打。

        严格核验弹窗标题、说明文案、无宝石/商店危险词以及右侧「进攻！」按钮坐标，
        仅通过专用安全通道点击一次，绝不盲点其他多按钮弹窗。
        """
        上下文._排位弹窗已取消 = False
        弹窗 = cls._读排位进攻弹窗(上下文, 屏幕图像)
        进攻点 = 弹窗 and 弹窗["进攻"]
        点击安全按钮 = getattr(上下文, "点击已确认安全按钮", None)
        if not 进攻点 or not callable(点击安全按钮):
            return False
        证据 = getattr(上下文, "_排位核验", None)
        if not 证据 or not 0 <= time.monotonic() - 证据 <= cls._排位弹窗有效秒:
            # rc341：12/22 15:27 弹窗慢了一秒，核对结果过期，只干等到超时；弹窗又没人关，
            # 后面认不出主页，整个挂机停在安全待命。退回军队页重新核对就行。
            上下文._排位核验 = None
            上下文._排位弹窗已取消 = cls._取消排位进攻弹窗(上下文, 屏幕图像, 弹窗)
            上下文.置脚本状态(
                "排位配置未确认或已过期，不消耗进攻次数；"
                + ("点「取消」回军队页重新核对" if 上下文._排位弹窗已取消 else "没找到「取消」，保留当前画面")
            )
            return False
        上下文._排位核验 = None  # 每次提交只能使用一次
        if not 点击安全按钮(进攻点[0], 进攻点[1], 延时=800):
            上下文.置脚本状态("排位赛确认进攻弹窗按钮点击失败，保留当前画面")
            return False
        上下文.置脚本状态(
            f"排位赛确认进攻弹窗已核验，点击「进攻！」{进攻点[0]},{进攻点[1]} 正式开打"
        )
        return True

    def _定位已确认模式页普通按钮(
        self, 上下文: 任务上下文
    ) -> tuple[int, int] | None:
        """复核两帧模式页后返回仅限左侧普通对战的识别坐标。"""
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return None
        for 序号 in range(2):
            try:
                try:
                    页面 = 识别(强制=True)
                except TypeError:
                    页面 = 识别()
            except Exception:
                记录当前异常()
                return None
            if not (
                getattr(页面, "页面", "") == "主世界战斗模式选择"
                and getattr(页面, "世界", "") == "主世界"
                and float(getattr(页面, "可信度", 0.0) or 0.0) >= 0.90
            ):
                return None
            if 序号 == 0:
                上下文.脚本延时(250)
        # 两次强制识别已通过，在第二次实际采集的同一帧上定位，防止再截图时页面发生变化。
        if (getattr(getattr(上下文, "设置", None), "快速衔接", False) is True
                and getattr(上下文, "_最近点击页面结果", None) is 页面
                and isinstance(getattr(上下文, "_点击识别截图", None), np.ndarray)):
            return 页面识别器.定位主世界战斗模式普通按钮(上下文._点击识别截图)
        try:
            图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            return None
        return 页面识别器.定位主世界战斗模式普通按钮(图像)

    @classmethod
    def _规范军队容量OCR文本(cls, 文本) -> str:
        """规范容量 OCR 的斜杠和常见误识别字符。"""
        文本 = str(文本 or "")
        return (
            文本.replace("／", "/")
            .replace("\\", "/")
            .replace("|", "/")
            .replace("I", "1")
            .replace("l", "1")
            .replace("O", "0")
            .replace("o", "0")
        )

    @classmethod
    def _从军队容量OCR提取(cls, OCR结果) -> tuple[int, int] | None:
        """从军队页顶部容量区域提取 ``当前/上限``。

        只接受同一条 OCR 文本中的斜杠分数，避免把军队页其它的
        ``11/11`` 法术或 ``3/3`` 攻城器状态当成主军队容量。
        """
        if isinstance(OCR结果, tuple):
            OCR结果 = OCR结果[0]
        候选文本 = []
        for 项 in OCR结果 or []:
            try:
                文本 = cls._规范军队容量OCR文本(项[1])
            except (IndexError, TypeError, ValueError):
                continue
            if "/" in 文本:
                候选文本.append(文本)
        for 文本 in 候选文本:
            匹配 = re.search(r"(?<!\d)(\d{1,4})\s*/\s*(\d{1,4})(?!\d)", 文本)
            if not 匹配:
                continue
            当前, 上限 = (int(匹配.group(1)), int(匹配.group(2)))
            if 上限 > 0 and 0 <= 当前 <= 上限:
                return 当前, 上限
        return None

    _排位证据有效秒 = 8.0
    # 军队页核对过才点得出确认弹窗，弹窗盖着时军队改不了；电脑忙时光弹出来加认字就要 9 秒。
    _排位弹窗有效秒 = 20.0

    @classmethod
    def _排位就绪检查(cls, 上下文, 图像, 采样):
        """按 800×600 军队配置页读取同帧三个独立计数，绝不混用法术和攻城器。"""
        from 模块.学习 import 守门
        上下文._排位核验 = None
        try:
            引擎 = 上下文.获取OCR引擎()
            def 容量(区):
                结果 = 引擎(cv2.resize(区, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
                行 = 结果[0] if isinstance(结果, tuple) else 结果
                候选 = []
                for 项 in 行 or ():
                    if len(项) < 3 or not 0.8 <= float(项[2]) <= 1:
                        continue
                    匹配 = re.fullmatch(r"([0-9]{1,3})/([0-9]{1,3})", re.sub(r"\s+", "", str(项[1])).replace("／", "/"))
                    if 匹配:
                        候选.append(tuple(map(int, 匹配.groups())))
                return 候选[0] if len(候选) == 1 else (0, 0)

            if 图像.shape[:2] != (600, 800):
                图像 = cv2.resize(图像, (800, 600))
            兵, 兵上限 = 容量(图像[113:154, 357:430])
            # 王不满 4 个时右边多一个红色「!」，以前裁到 82，「2/4」读成「2/40」，排位一直打不了
            # （12/18 20:37 实机）。「!」从 61 开始，裁到 60。
            王, 王上限 = 容量(图像[112:151, 31:60])
            援, 援上限 = 容量(图像[427:465, 366:412])
            # 4/4 表示已选英雄；灰掉的英雄卡、锁定槽位没有就绪证据。
            彩色槽 = sum(float(np.mean(cv2.cvtColor(图像[198:398, x:x+65],
                            cv2.COLOR_BGR2HSV)[:, :, 1] > 55)) > 0.25 for x in (20, 101, 182, 263))
            # rc289/rc331：有 2~3 个王能上场就打；排位不再默认死等部落援军（玩家设置.排位要求满援军 默认关，
            # 优先由排位补援军在开打前用突袭奖章补齐，奖章不够也照常打不白等）；显式开启强等时仍按旧守门核验。
            from 任务流程.主世界打鱼 import 排位状态
            要求王数, 快过期 = 排位状态.出战要求(上下文)
            设置 = getattr(上下文, "设置", None)
            要求满援军 = bool(getattr(设置, "排位要求满援军", True))
            核对 = 守门.排位开打前检查(
                要求王数=要求王数,
                军队满=兵 == 兵上限 and 100 <= 兵上限 <= 500,
                可用王数=min(王, 彩色槽) if 王上限 == 4 and 王 <= 王上限 else None,
                援军已到=(not 要求满援军) or 快过期 or (援 == 援上限 and 10 <= 援上限 <= 100),
                截图耗时秒=getattr(上下文.op, "最近截图耗时秒", None),
            )
            if not 0 <= time.monotonic() - 采样 <= cls._排位证据有效秒:
                return "排位军队页证据已过期"
            if not 核对["可开打"]:
                return "、".join(核对["原因"])
            上下文._排位核验 = 采样
            return ""
        except Exception as 错误:
            记录当前异常()
            return f"排位军队页无法核验（{type(错误).__name__}）"

    @staticmethod
    def _要求严格满编(上下文: 任务上下文) -> bool:
        """开启自动配兵/自适应探索/自动试打法时要求兵种与法术均接近满编，避免带残阵进战污染胜率。"""
        设置 = getattr(上下文, "设置", None)
        if 设置 is None:
            return False
        return bool(
            getattr(设置, "是否自适应调整配兵", False)
            or getattr(设置, "是否自动配置军队", False)
            or getattr(设置, "自动试打法", False)
        )

    def _检查军队容量(self, 上下文: 任务上下文, 屏幕图像: np.ndarray, *, 采样=None) -> bool:
        """常规模式沿用容量阈值，自动配兵/自主学习模式严查满编与法术，排位核验完整证据。

        训练中的军队不能进入下一场，否则会出现战斗页能打开但兵栏
        没有可部署兵种、随后一直识别和空点的问题。容量检查只在攻击
        按钮已被视觉识别后触发，并做 2 秒节流，避免增加 ADB/OCR 压力。
        """
        当前时间 = time.monotonic()
        if getattr(上下文, "_排位要求满兵", False) or getattr(上下文, "_本场为排位赛", False):
            原因 = self._排位就绪检查(上下文, 屏幕图像, 采样)
            上下文._最近排位未就绪原因 = 原因
            上下文._军队未满待机 = bool(原因)
            if 原因:
                上下文.置脚本状态(f"排位暂缓：{原因}")
                等待 = getattr(上下文, "请求任务计划等待", None)
                if callable(等待):
                    等待(60, "排位军队未就绪")
            return not 原因
        上次检查 = float(getattr(self, "_军队容量上次检查时间", 0.0) or 0.0)
        最近状态 = getattr(self, "_最近军队容量状态", None)
        if 当前时间 - 上次检查 < self._军队容量检查间隔秒:
            return not (
                isinstance(最近状态, tuple)
                and 最近状态[0] < 最近状态[1]
            )

        self._军队容量上次检查时间 = 当前时间
        严格满编 = self._要求严格满编(上下文)
        try:
            图像 = 屏幕图像
            if 图像.shape[1] != self._参考宽度 or 图像.shape[0] != self._参考高度:
                图像 = cv2.resize(
                    图像,
                    (self._参考宽度, self._参考高度),
                    interpolation=cv2.INTER_AREA,
                )
            # 实机中 320/352 的容量数字约在 x=360..430；右侧红色警告图标
            # 会被 OCR 粘到末尾，形成错误的 320/3520，因此裁剪止于 x=430。
            区域 = 图像[105:175, 285:430]
            获取OCR = getattr(上下文, "获取OCR引擎", None)
            if not callable(获取OCR):
                return True
            引擎 = 获取OCR()
            OCR返回 = 引擎(区域)
            状态 = self._从军队容量OCR提取(OCR返回)
        except Exception as 异常:
            # OCR 属于增强证据，不得因为 native OCR 短暂异常阻断正常
            # 战斗；训练未完成只有在明确读到 current/total 时才拦截。
            上下文.置脚本状态(f"军队容量 OCR 暂时失败，跳过本次容量拦截：{异常}")
            return True

        if 状态 is None:
            return True
        self._最近军队容量状态 = 状态
        当前, 上限 = 状态
        # 严格满编模式（自动配兵/自主学习）：允许最多 4 格不可整除尾数（如 350/352），
        # 其余任何少兵（如 270/300、320/352）一律拦截并回主页触发自动补满。
        兵种不足 = (
            (上限 - 当前 > 4)
            if 严格满编
            else (当前 * 100 < 上限 * self._最低可进攻容量百分比)
        )
        if 兵种不足:
            上下文._军队未满待机 = True
            请求等待 = getattr(上下文, "请求任务计划等待", None)
            if callable(请求等待):
                请求等待(60, "军队容量未满")
            else:
                上下文.任务计划等待秒 = max(
                    60.0, float(getattr(上下文, "任务计划等待秒", 0.0) or 0.0)
                )
                上下文._任务计划等待原因 = "军队容量未满"
            上次记录 = getattr(self, "_上次军队容量日志", None)
            if 上次记录 != 状态:
                上下文.置脚本状态(
                    f"排位赛要求满编军队，当前容量{当前}/{上限}未满，暂不点击攻击"
                    if getattr(上下文, "_排位要求满兵", False)
                    else (
                        f"自动战斗满编门禁：兵种未满（{当前}/{上限}），暂不点击攻击，等待回主页补满"
                        if 严格满编
                        else f"军队容量未恢复：{当前}/{上限}，暂不点击攻击，等待训练完成"
                    )
                )
                self._上次军队容量日志 = 状态
            return False

        if 严格满编:
            try:
                from 任务流程.军队配置.编辑军队 import 抹掉红色感叹号

                法术图 = 抹掉红色感叹号(图像, (362, 276, 432, 302))
                法术状态 = self._从军队容量OCR提取(引擎(法术图[272:306, 355:436]))
            except Exception:
                法术状态 = None
            if 法术状态 is not None and 法术状态[1] > 0 and 法术状态[0] < 法术状态[1]:
                self._最近军队容量状态 = 法术状态
                上下文._军队未满待机 = True
                请求等待 = getattr(上下文, "请求任务计划等待", None)
                if callable(请求等待):
                    请求等待(60, "军队容量未满")
                else:
                    上下文.任务计划等待秒 = max(
                        60.0, float(getattr(上下文, "任务计划等待秒", 0.0) or 0.0)
                    )
                    上下文._任务计划等待原因 = "军队容量未满"
                if getattr(self, "_上次军队容量日志", None) != ("法术", 法术状态):
                    上下文.置脚本状态(
                        f"自动战斗满编门禁：法术未满（{法术状态[0]}/{法术状态[1]}），暂不点击攻击，等待回主页补满"
                    )
                    self._上次军队容量日志 = ("法术", 法术状态)
                return False

        if 当前 < 上限:
            上下文.置脚本状态(
                f"军队容量{当前}/{上限}已达到最低可进攻线"
                f"{'（尾数≤4格）' if 严格满编 else f'{self._最低可进攻容量百分比}%'}，允许进入战斗"
            )
        if getattr(self, "_上次军队容量日志", None) is not None:
            上下文.置脚本状态(f"军队容量已恢复：{当前}/{上限}，允许进入战斗")
            self._上次军队容量日志 = None
        上下文._军队未满待机 = False
        return True

    @staticmethod
    def _确认主世界主页(上下文) -> bool:
        """进攻入口前要求两帧连续的主世界主页证据。

        资源任务只允许从主世界主页开始。单帧“夜世界红徽章”或未知页
        不能授权固定入口点击；若检测器暂不可用则保守停止，避免把点击
        发到夜世界、战斗页或模拟器其它画面。
        """
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            上下文.置脚本状态("主世界主页复核不可用，阻止打开进攻页面")
            return False
        连续确认 = 0
        for _ in range(2):
            try:
                try:
                    结果 = 识别(强制=True)
                except TypeError:
                    结果 = 识别()
            except Exception as 异常:
                上下文.置脚本状态(f"主世界主页复核失败，阻止入口点击：{异常}")
                return False
            if (
                getattr(结果, "页面", "") == "主世界主页"
                and getattr(结果, "世界", "") == "主世界"
                and float(getattr(结果, "可信度", 0.0) or 0.0) >= 0.70
            ):
                连续确认 += 1
                if 连续确认 >= 2:
                    return True
            else:
                连续确认 = 0
            延时 = getattr(上下文, "脚本延时", None)
            if callable(延时):
                延时(250)
        return False

    def _关闭已确认联赛概况弹窗(self, 上下文: 任务上下文) -> bool:
        """两帧确认联赛页后只关闭右上角 X，并确认返回主世界。"""
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            上下文.置脚本状态("联赛概况弹窗复核不可用；保留画面并阻止入口点击")
            return False
        for _ in range(2):
            try:
                try:
                    页面 = 识别(强制=True)
                except TypeError:
                    页面 = 识别()
            except Exception as 异常:
                上下文.置脚本状态(f"联赛概况弹窗复核失败：{异常}")
                return False
            if (
                getattr(页面, "页面", "") != "联赛概况弹窗"
                or float(getattr(页面, "可信度", 0.0) or 0.0) < 0.90
            ):
                上下文.置脚本状态("联赛概况弹窗未通过双帧复核；不点关闭按钮")
                return False

        if self._已收到停止请求(上下文):
            上下文.置脚本状态("联赛弹窗关闭前收到停止请求；不发送输入")
            return False
        获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
        获取图像 = getattr(getattr(上下文, "op", None), "获取屏幕图像cv", None)
        if not callable(获取识别器) or not callable(获取图像):
            上下文.置脚本状态("联赛概况弹窗关闭按钮定位不可用；保留画面")
            return False
        try:
            try:
                画面 = 获取图像(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                画面 = 获取图像(0, 0, 800, 600)
            关闭点 = 获取识别器().定位联赛概况关闭按钮(画面)
        except Exception as 异常:
            上下文.置脚本状态(f"联赛概况弹窗关闭点复核失败：{异常}")
            return False
        if not 关闭点:
            上下文.置脚本状态("最新画面未复核到联赛关闭 X；不发送输入")
            return False
        点击 = getattr(上下文, "点击已确认安全按钮", None)
        if not callable(点击) or not 点击(关闭点[0], 关闭点[1], 延时=250):
            上下文.页面恢复失败 = True
            上下文.置脚本状态("联赛概况弹窗关闭输入失败；停止后续入口操作")
            return False

        上下文._点击识别截图 = None
        上下文._点击识别截图时间 = 0.0
        if not self._确认主世界主页(上下文):
            上下文.页面恢复失败 = True
            上下文.置脚本状态("关闭联赛弹窗后未确认主世界主页；停止后续入口操作")
            return False
        上下文.页面恢复失败 = False
        上下文.置脚本状态(
            f"双帧确认联赛概况弹窗后只关闭右上角X{关闭点[0]},{关闭点[1]}；"
            "已连续确认返回主世界"
        )
        return True

    def _处理敲宝箱页(
        self,
        上下文: 任务上下文,
        屏幕图像: np.ndarray | None = None,
    ) -> bool | None:
        """若当前画面为敲宝箱页，先安全开箱（带重入锁、停止检查与次数上限）。"""
        if self._已收到停止请求(上下文):
            return False
        if getattr(上下文, "_正在开启奖励宝箱", False):
            return False
        if getattr(上下文, "_宝石保护已触发", False):
            return False

        from 任务流程.主世界打鱼 import 奖励宝箱

        当前图像 = 屏幕图像
        if 当前图像 is None:
            当前图像 = getattr(上下文, "_点击识别截图", None)
        if 当前图像 is None:
            获取图像 = getattr(getattr(上下文, "op", None), "获取屏幕图像cv", None)
            if not callable(获取图像):
                return None
            try:
                try:
                    当前图像 = 获取图像(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    当前图像 = 获取图像(0, 0, 800, 600)
            except Exception:
                记录当前异常()
                return None
        if 奖励宝箱.识别宝箱页(当前图像) is None:
            return None

        上限 = max(1, int(getattr(上下文, "敲宝箱最多尝试次数", 3) or 3))
        已尝试次数 = int(getattr(上下文, "_敲宝箱连续尝试次数", 0) or 0)
        if 已尝试次数 >= 上限:
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                f"进攻入口敲宝箱处理已达上限（{上限}次），禁止继续点击"
            )
            return False
        上下文._敲宝箱连续尝试次数 = 已尝试次数 + 1
        try:
            已开箱 = bool(奖励宝箱.开启奖励宝箱(上下文))
        except Exception as 异常:
            上下文.页面恢复失败 = True
            上下文.置脚本状态(f"进攻入口开启奖励宝箱失败，禁止盲点：{异常}")
            return False
        finally:
            上下文._点击识别截图 = None
            上下文._点击识别截图时间 = 0.0
            上下文._最近点击页面结果 = None

        if self._已收到停止请求(上下文):
            return False
        if 已开箱:
            上下文._敲宝箱连续尝试次数 = 0
            上下文.页面恢复失败 = False
            上下文.置脚本状态(
                "已安全开启奖励宝箱并回到主世界，继续确认主页后进行进攻准备"
            )
            return True
        上下文.页面恢复失败 = True
        上下文.置脚本状态("检测到敲宝箱页但未能完成安全开箱，禁止打开进攻页面")
        return False

    @staticmethod
    def _识别已存在的战斗页面(
            上下文,
            强制: bool = False,
            屏幕图像: np.ndarray | None = None,
    ) -> str | None:
        """读取一次轻量页面状态，避免把战斗/结算当成入口等待页。"""
        if isinstance(屏幕图像, np.ndarray) and 屏幕图像.size:
            try:
                获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
                if callable(获取识别器):
                    结果 = 获取识别器().识别(
                        屏幕图像,
                        战斗中=bool(getattr(上下文, "_战斗中", False)),
                    )
                    页面 = str(getattr(结果, "页面", "") or "")
                    if 页面 in {
                        "战斗中", "战斗结算", "战斗奖励选择", "战斗星级奖励",
                        "联赛概况弹窗", "宝箱领奖页", "搜索对手中",
                    }:
                        if 页面 == "战斗中":
                            try:
                                上下文._进攻入口最近确认战斗时间 = time.monotonic()
                            except Exception:
                                记录当前异常()
                        if 页面 in {"战斗结算", "战斗奖励选择", "战斗星级奖励"}:
                            # 这里使用的是进攻入口自己的轻量识别器，
                            # 不会经过基础任务框架的输入护栏。若结算
                            # 视觉只在这一帧被捕获，随后基础点击护栏会
                            # 直接扫描中央宝石模板，正式日志曾因此把
                            # 结算过渡层误判成商店并发送 ESC。把同一帧
                            # 交给跨帧保护，后续只阻断输入，不发送返回键。
                            try:
                                上下文._最近结算视觉时间 = time.monotonic()
                                上下文._结算视觉跨帧阻断日志 = False
                            except Exception:
                                记录当前异常()
                        return 页面
            except Exception as 异常:
                上下文.置脚本状态(f"进攻入口新帧战斗识别失败：{异常}")
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return None
        try:
            结果 = 识别(强制=强制)
        except TypeError:
            # 测试替身或旧上下文可能只接受无参调用。
            结果 = 识别()
        except Exception as 异常:
            上下文.置脚本状态(f"进攻入口页面复核失败，暂不发送入口点击：{异常}")
            return None
        页面 = str(getattr(结果, "页面", "") or "")
        if 页面 in {
            "战斗中", "战斗结算", "战斗奖励选择", "战斗星级奖励",
            "联赛概况弹窗", "宝箱领奖页", "搜索对手中",
        }:
            if 页面 == "战斗中":
                try:
                    上下文._进攻入口最近确认战斗时间 = time.monotonic()
                except Exception:
                    记录当前异常()
            if 页面 in {"战斗结算", "战斗奖励选择", "战斗星级奖励"}:
                try:
                    上下文._最近结算视觉时间 = time.monotonic()
                    上下文._结算视觉跨帧阻断日志 = False
                except Exception:
                    记录当前异常()
            return 页面
        return None

    def _超时后接管已进入战斗(
            self,
            上下文: 任务上下文,
            已点击攻击入口: bool,
            已点击寻找目标: bool,
    ) -> bool:
        """入口超时边界再确认战斗/结算，避免放弃已开始的本场。

        实机曾出现：点击军队页攻击后，CoC 已经进入战斗，但页面识别器
        在过渡帧持续返回未知/结算视觉，恰好越过入口任务的45秒截止点。
        原流程直接返回 False，外层便不会调用下兵任务，造成“进入战斗
        但一个兵都没下”。这里只读确认，不发送任何输入；检测到战斗就
        交给下兵流程。攻击后尚未见到本场战斗时，连续结算视觉也
        可能只是旧结果层或过渡帧，不能交给回营流程。
        """
        if not (已点击攻击入口 or 已点击寻找目标):
            return False

        def _取复核帧():
            op = getattr(上下文, "op", None)
            取图 = getattr(op, "获取屏幕图像cv", None)
            if not callable(取图):
                return None
            try:
                try:
                    return 取图(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    return 取图(0, 0, 800, 600)
            except Exception:
                记录当前异常()
                return None

        def _已确认侦察搜索页(图像) -> bool:
            if 图像 is None:
                return False
            if self._是否出现下一个(上下文, 图像):
                上下文._入口已进入战斗 = False
                上下文.本场资源评分状态 = "待评分"
                上下文.本场资源评分说明 = "超时边界确认敌方搜索页，继续资源 OCR/阵营识别"
                上下文.置脚本状态(
                    "进攻入口超时边界检测到敌方搜索页（存在下一个按钮），"
                    "交回搜索评估流程而不跳过筛选直接开战"
                )
                return True
            return False

        # 先检查当前画面是否已渲染侦察搜索页（带倒计时+红色结束按钮+下一个按钮）；
        # 若存在“下一个”，绝不能把它当成已开战的战斗页跳过搜索评估。
        首帧 = _取复核帧()
        if _已确认侦察搜索页(首帧):
            return True

        # 入口循环可能刚在截止时间附近确认过战斗页，但下一次截图又
        # 落在白屏/结算过渡帧。只要证据来自本次入口执行且当前非侦察搜索页，
        # 就不再把已开始的战斗当成入口失败；不使用跨轮数据，因为执行()开头会清零。
        最近确认战斗时间 = float(
            getattr(上下文, "_进攻入口最近确认战斗时间", 0.0) or 0.0
        )
        if 最近确认战斗时间 and time.monotonic() - 最近确认战斗时间 <= 30.0:
            上下文._入口已进入战斗 = True
            self._标记本场资源评分不可用(
                上下文, "本轮入口已确认战斗页，过渡帧后交给下兵流程"
            )
            上下文.置脚本状态(
                "入口超时边界沿用本轮已确认的战斗页，交给下兵流程"
            )
            return True
        try:
            截止时间 = time.monotonic() + max(
                0.0, float(self._进攻入口超时后确认秒)
            )
        except (TypeError, ValueError):
            截止时间 = time.monotonic() + 20.0
        while time.monotonic() < 截止时间:
            if self._已收到停止请求(上下文):
                上下文.置脚本状态(
                    "进攻入口超时确认期间收到停止请求，禁止继续接管输入"
                )
                return False
            复核帧 = _取复核帧()
            if _已确认侦察搜索页(复核帧):
                return True
            页面 = self._识别已存在的战斗页面(上下文, 屏幕图像=复核帧, 强制=True)
            if 页面 == "战斗中":
                # 再次排除侦察页：只有确认没有“下一个”按钮时才按已开战接管。
                if _已确认侦察搜索页(复核帧):
                    return True
                上下文._入口已进入战斗 = True
                self._标记本场资源评分不可用(
                    上下文, "攻击入口超时边界确认当前仍在战斗页，未渲染敌方搜索页"
                )
                上下文.置脚本状态(
                    "进攻入口超时边界确认仍在战斗页，交给下兵流程"
                )
                return True
            if 页面 == "战斗结算":
                上下文.置脚本状态(
                    "攻击后超时复核出现结算视觉，尚无本场战斗证据，继续等待"
                )
            上下文.脚本延时(350)
        return False

    @staticmethod
    def 关掉选援军面板(上下文, 屏幕图像) -> bool:
        """误开了「选援军」就按一次返回，回到军队页；不是它就什么都不做。"""
        if not 页面识别器.是选援军面板(屏幕图像):
            return False
        返回 = getattr(上下文, "安全返回键", None)
        上下文.置脚本状态("误开了选援军的面板，按返回关掉")
        if not callable(返回) or not 返回("关掉选援军面板", 已确认可关闭面板=True):
            return False
        上下文.脚本延时(900)
        return True

    def _攻击点稳了(self, 点: tuple[int, int]) -> bool:
        """「进攻」一直在 (707,535)。不在老位置多半是军队页还在弹出来，等下一帧也在同一处才点。

        12/23 23:47:02 点了 (565,474)，打开了选援军的面板（1229 次里就这一次）。
        """
        上次, self._上次攻击点 = getattr(self, "_上次攻击点", None), 点
        return max(abs(点[0] - 707), abs(点[1] - 535)) <= 20 or (
            上次 is not None and max(abs(点[0] - 上次[0]), abs(点[1] - 上次[1])) <= 5)

    def _检测攻击按钮(self, 屏幕图像: np.ndarray) -> tuple[int, int] | None:
        """在确认军队配置面板后找右下角绿色攻击按钮中心。"""
        return 页面识别器.定位军队配置页攻击按钮(屏幕图像)

    def _是否出现下一个(self, 上下文: 任务上下文, 屏幕图像: np.ndarray) -> bool:
        try:
            命中, _, 依据, 分数 = 搜索页面识别器.查找下一个按钮(
                屏幕图像, self.模板识别
            )
            # 颜色识别会把新“多人游戏”选择页后方的绿色装饰误报为
            # 搜索按钮候选。只有达到同一点击护栏的证据门槛，才能让
            # 两帧状态机确认搜索页并跳过普通对战入口。
            if 命中 and not 搜索页面识别器.按钮证据可信(依据, 分数):
                return False
            if 命中:
                self._最近搜索页识别依据 = 依据
                self._最近搜索页识别分数 = 分数
            return bool(命中)
        except Exception as 异常:
            上下文.置脚本状态(f"搜索页面识别失败：{异常}")
            return False

    def _检测寻找目标按钮(self, 屏幕图像: np.ndarray) -> tuple[int, int] | None:
        """识别主世界攻击选择面板中的橙色“寻找战斗目标”按钮。

        该按钮只在第一次点击主世界“攻击!”后出现，位于参考画布左下
        的多人游戏卡片内。这里只扫描左下卡片区域，并同时限制按钮的
        宽高比、尺寸和橙色饱和度，避免把主世界装饰、任务徽章或底部
        主入口当成继续按钮。
        """
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.size == 0:
            return None
        if len(屏幕图像.shape) != 3 or 屏幕图像.shape[2] < 3:
            return None
        try:
            if 屏幕图像.shape[1] != self._参考宽度 or 屏幕图像.shape[0] != self._参考高度:
                屏幕图像 = cv2.resize(
                    屏幕图像,
                    (self._参考宽度, self._参考高度),
                    interpolation=cv2.INTER_AREA,
                )
            高度, 宽度 = 屏幕图像.shape[:2]
            # 选择面板按钮在 x=40..250、y=390..500；预留少量主题布局
            # 变化空间，但不扩大到中央内容或右下商店区域。
            左, 上 = int(宽度 * 0.02), int(高度 * 0.58)
            右, 下 = int(宽度 * 0.38), int(高度 * 0.86)
            区域 = 屏幕图像[上:下, 左:右]
            hsv = cv2.cvtColor(区域, cv2.COLOR_BGR2HSV)
            橙色遮罩 = cv2.inRange(
                hsv,
                np.array([6, 110, 135], dtype=np.uint8),
                np.array([38, 255, 255], dtype=np.uint8),
            )
            核心 = np.ones((5, 5), dtype=np.uint8)
            橙色遮罩 = cv2.morphologyEx(
                橙色遮罩, cv2.MORPH_CLOSE, 核心, iterations=2
            )
            橙色遮罩 = cv2.morphologyEx(
                橙色遮罩, cv2.MORPH_OPEN, np.ones((3, 3), dtype=np.uint8), iterations=1
            )
            轮廓列表, _ = cv2.findContours(
                橙色遮罩, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            候选 = []
            for 轮廓 in 轮廓列表:
                x, y, 宽, 高 = cv2.boundingRect(轮廓)
                面积 = 宽 * 高
                if 宽 < 宽度 * 0.14 or 高 < 高度 * 0.045:
                    continue
                if 宽 > 宽度 * 0.34 or 高 > 高度 * 0.18:
                    continue
                if not 2.0 <= 宽 / max(1, 高) <= 5.5:
                    continue
                中心x = x + 左 + 宽 // 2
                中心y = y + 上 + 高 // 2
                if not (
                    宽度 * 0.04 <= 中心x <= 宽度 * 0.34
                    and 高度 * 0.63 <= 中心y <= 高度 * 0.84
                ):
                    continue
                饱和橙色比例 = float(
                    np.count_nonzero(橙色遮罩[y:y + 高, x:x + 宽])
                ) / max(1, 面积)
                if 饱和橙色比例 < 0.35:
                    continue
                候选.append((面积, 中心x, 中心y))
            if not 候选:
                return None
            _, 中心x, 中心y = max(候选, key=lambda 项: 项[0])
            return (
                round(中心x * self._参考宽度 / 宽度),
                round(中心y * self._参考高度 / 高度),
            )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None

    def _等待并点击攻击按钮(
            self,
            上下文: 任务上下文,
            主世界入口已点击: bool = False,
            模式页普通对战已点击: bool = False,
    ) -> bool:
        """点击动态攻击按钮，并确认已经切换到敌方搜索页面。"""
        # 测试服搜索/战斗过渡可能先显示白屏、放大镜或倒计时，超过
        # 20 秒才渲染战斗锚点。等待期间只读新截图，不发送额外输入；
        # 允许最多 45 秒，避免把已点击成功的本场战斗误判成入口失败。
        from 任务流程.主世界打鱼 import 排位状态

        排位没就绪 = 0
        已尝试奖章补援 = False
        入口开始 = time.perf_counter()
        截图秒 = 按钮秒 = 页面秒 = 0.0
        采样数 = 云层帧数 = 0
        截止时间 = time.monotonic() + 45.0
        # rc182：服务器匹配慢时云层“搜索对手…”可持续 45 秒以上；只要仍是
        # 匹配等待页就延长等待（总上限 180 秒），期间不点击任何按钮。
        匹配等待上限 = time.monotonic() + self.匹配等待最长秒
        匹配等待已记录 = False
        已点击 = False
        关面板次数 = 0
        进度 = getattr(上下文, "_本场主世界进度", None)
        # 新版模式选择页的“普通对战”CTA 与旧版“寻找目标”处在相同
        # 的入口阶段；一旦发送过该输入，等待期间不得把同一页面当成
        # 新按钮重复点击。
        已点击寻找目标 = bool(模式页普通对战已点击)
        已确认排位进攻弹窗 = False
        排位弹窗取消次数 = 0
        if 进度 is not None and 模式页普通对战已点击:
            进度.已发起匹配 = True
        断线恢复次数 = 0
        上次提示时间 = 0.0
        连续搜索页命中 = 0
        # 入口循环的普通截图有 0.5 秒缓存，点击护栏在过渡期间可能已经
        # 读到新战斗帧，但本循环仍拿到旧的未知帧。记录上次强制复核时间，
        # 只在已发送入口输入且当前页仍未知时低频取一张新帧，避免把
        # screencap 频率恢复到会拖垮 ADB/模拟器的每次循环一张。
        上次过渡强制复核时间 = 0.0
        过渡强制复核间隔秒 = 0.8
        # 攻击按钮点击后的过渡帧偶尔会短暂命中“战斗结算”视觉特征，
        # 但下一帧实际是战斗倒计时。结算页必须连续确认，单帧只等待
        # 并禁止任何输入，避免跳过下兵流程。
        连续结算页命中 = 0
        # 新版对手预览页同样带有红色放弃按钮和倒计时。入口刚点击后，
        # 单帧命中战斗特征不能绕过黑水/战利品筛选；给右下“下一场”按钮
        # 留出渲染时间，并要求多帧战斗证据后才允许交给下兵流程。
        连续战斗页命中 = 0
        上次主世界入口重试时间 = time.monotonic()
        主世界入口重试次数 = 0
        # 某些 MuMu/CoC 过渡帧会接受 ADB tap 但不弹出选择面板；
        # 只在新帧再次确认“主世界主页”后，最多补点两次入口。
        # 不能用 ESC 或盲点其它区域代替，避免误触夜世界/商店。
        最大主世界入口重试次数 = 2
        try:
            主世界入口重试间隔秒 = max(
                0.0, float(getattr(self, "主世界入口重试间隔秒", 4.0))
            )
        except (TypeError, ValueError):
            主世界入口重试间隔秒 = 4.0
        while time.monotonic() < 截止时间:
            if self._已收到停止请求(上下文):
                上下文.置脚本状态("进攻入口等待期间收到停止请求，禁止继续点击")
                return False
            # rc340：匹配最长允许等 180 秒，期间只记一行日志。12/22 14:52 排位等了 66 秒，
            # 被监控当成死机停掉，战斗开始后没人下兵。循环还在转就续心跳。
            保活 = getattr(上下文, "保活心跳", None)
            if callable(保活):
                保活("等待匹配对手")
            try:
                采样 = time.monotonic()
                取图开始 = time.perf_counter()
                if getattr(上下文, "_本场为排位赛", False):
                    屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                else:
                    屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            except Exception as 异常:
                上下文.置脚本状态(f"进入进攻页面截图失败：{异常}")
                上下文.脚本延时(500)
                continue

            # 敌方搜索页也会保留左下角“结束战斗/放弃”按钮，不能先用
            # 战斗页特征判断。先确认右侧“下一個”搜索按钮，连续两帧命中
            # 才交给资源 OCR/阵营评分；这样不会把搜索页误当成已在战斗，
            # 也不会丢失本场的战利品筛选。
            按钮开始 = time.perf_counter()
            截图秒 += 按钮开始 - 取图开始
            采样数 += 1
            命中下一个 = self._是否出现下一个(上下文, 屏幕图像)
            按钮秒 += time.perf_counter() - 按钮开始
            if 命中下一个:
                连续战斗页命中 = 0
                连续搜索页命中 += 1
                if 连续搜索页命中 >= 2:
                    依据 = getattr(self, "_最近搜索页识别依据", "按钮区域")
                    分数 = getattr(self, "_最近搜索页识别分数", 0.0)
                    上下文.本场资源评分状态 = "待评分"
                    上下文.本场资源评分说明 = "已确认敌方搜索页，等待资源 OCR/阵营识别"
                    上下文.置脚本状态(
                        f"已确认进入敌方搜索页面：{依据}，评分{分数:.2f}；"
                        f"入口等待 {time.perf_counter() - 入口开始:.2f} 秒，"
                        f"主循环采样 {采样数} 次（云层 {云层帧数} 次），"
                        f"取图 {截图秒:.3f} 秒，按钮识别 {按钮秒:.3f} 秒，"
                        f"页面识别 {页面秒:.3f} 秒"
                    )
                    return True
            else:
                连续搜索页命中 = 0

            # 第一帧搜索按钮只能作为候选证据。先等待一帧，避免同一
            # 过渡帧同时命中“结束战斗”特征后被错误交给下兵流程；如果
            # 下一帧按钮消失，下一轮仍会正常回退到战斗页识别。
            if 连续搜索页命中:
                上下文.脚本延时(180)
                continue

            # 点击军队页攻击按钮后，测试服/网络切换可能直接进入战斗，
            # 或搜索页已经被旧进程打开。此时“下一個”按钮不再存在，
            # 旧逻辑会在这里假装一直等待，最后把真正的战斗留在 0%。
            页面开始 = time.perf_counter()
            既有页面 = self._识别已存在的战斗页面(上下文, 屏幕图像=屏幕图像)
            页面秒 += time.perf_counter() - 页面开始
            if 既有页面 != "战斗结算":
                连续结算页命中 = 0
            if 既有页面 in (None, "搜索对手中"):
                状态 = 匹配等待.处理上场等待(上下文, 屏幕图像, 采样)
                if 状态 == "已回营":
                    return True
                if 状态 == "等待":
                    连续战斗页命中 = 0
                    匹配等待已记录 = False
                    截止时间 = max(截止时间, min(time.monotonic() + 20, 匹配等待上限))
                    continue
            if 既有页面 == "搜索对手中":
                云层帧数 += 1
                连续战斗页命中 = 0
                if not 匹配等待已记录:
                    上下文.置脚本状态(
                        "匹配等待页（云层/搜索对手…）：游戏仍在匹配，延长入口等待，不点击任何按钮"
                    )
                    匹配等待已记录 = True
                截止时间 = max(截止时间, min(time.monotonic() + 20.0, 匹配等待上限))
                上下文.脚本延时(1000)
                continue
            if 既有页面 == "战斗中":
                连续战斗页命中 += 1
                if 连续战斗页命中 < self._入口战斗连续确认帧数:
                    上下文.置脚本状态(
                        f"入口战斗特征仅确认{连续战斗页命中}/"
                        f"{self._入口战斗连续确认帧数}帧；"
                        "继续等待敌方搜索按钮渲染，不跳过资源评分"
                    )
                    上下文.脚本延时(350)
                    continue
                上下文._入口已进入战斗 = True
                self._标记本场资源评分不可用(
                    上下文, "当前测试服从军队配置页直接进入战斗，未渲染敌方搜索页"
                )
                上下文.置脚本状态(
                    "进攻入口已确认进入战斗页，跳过搜索按钮等待并交给下兵流程"
                )
                return True
            if 既有页面 == "战斗结算":
                # 测试服/部分网络切换会在点击攻击后先把上一场的结果层
                # 留在画面上几帧，随后才出现新的战斗倒计时。此时即使
                # 连续命中也不能当作本场已结算，否则会跳过下兵并把
                # 新战斗交给回营任务。只有入口尚未发送攻击输入时，
                # 结算页才允许走稳定确认分支（启动时已有结算由执行()
                # 的入口复核负责）。
                if 已点击寻找目标 or 已点击:
                    上下文.置脚本状态(
                        "攻击后出现战斗结算视觉过渡层，继续等待搜索/战斗页；禁止跳过下兵"
                    )
                    上下文.脚本延时(350)
                    continue
                连续结算页命中 += 1
                if 连续结算页命中 >= 2:
                    上下文._入口已进入结算 = True
                    上下文.置脚本状态(
                        "进攻入口连续确认战斗结算页，跳过搜索和下兵，交给回营流程"
                    )
                    return True
                上下文.置脚本状态(
                    "进攻入口单帧命中战斗结算特征，等待下一帧确认；禁止跳过下兵"
                )
                上下文.脚本延时(350)
                continue
            if 既有页面 == "战斗奖励选择":
                上下文.页面恢复失败 = True
                上下文.停止事件.set()
                上下文.置脚本状态(
                    "进攻入口检测到战斗奖励选择页，禁止选择奖励并停止输入"
                )
                return False
            if 既有页面 == "联赛概况弹窗":
                if not self._关闭已确认联赛概况弹窗(上下文):
                    return False
                if self._已收到停止请求(上下文):
                    上下文.置脚本状态("联赛弹窗关闭后收到停止请求；不重试进攻入口")
                    return False
                上下文.置脚本状态(
                    "检测到联赛概况弹窗，已安全关闭并复核主世界；"
                    "仅按入口重试上限重新识别"
                )
                已点击 = False
                已点击寻找目标 = False
                continue
            if 既有页面 is None and not 已点击寻找目标 and not 已点击:
                敲宝箱结果 = self._处理敲宝箱页(上下文, 屏幕图像=屏幕图像)
                if 敲宝箱结果 is False:
                    return False
                if 敲宝箱结果 is True:
                    截止时间 = max(截止时间, time.monotonic() + 30.0)
                    continue

            if 既有页面 is None and 关面板次数 < 2 and self.关掉选援军面板(上下文, 屏幕图像):
                关面板次数 += 1
                已点击 = False
                截止时间 = max(截止时间, time.monotonic() + 30.0)
                continue

            if 既有页面 is None and 已点击:
                if (
                    getattr(上下文, "_本场为排位赛", False)
                    and not 已确认排位进攻弹窗
                    and self._检测并确认排位进攻弹窗(上下文, 屏幕图像)
                ):
                    已确认排位进攻弹窗 = True
                    截止时间 = max(截止时间, time.monotonic() + 35.0)
                    上下文.脚本延时(600)
                    continue
                if getattr(上下文, "_排位弹窗已取消", False) is True:
                    上下文._排位弹窗已取消 = False
                    排位弹窗取消次数 += 1
                    if 排位弹窗取消次数 >= 3:
                        上下文._排位没就绪到 = time.monotonic() + 排位状态.没就绪歇多久秒
                        上下文.置脚本状态("排位连续 3 次核对过期，先回主页；15 分钟内改打普通战")
                        self._关闭军队配置页回主页(上下文)
                        上下文._军队未满待机 = True   # 上层按“这一轮没打成”跳过，不当故障
                        return True
                    已点击 = False
                    截止时间 = max(截止时间, time.monotonic() + 30.0)
                    continue
                当前时间 = time.monotonic()
                if 当前时间 - 上次过渡强制复核时间 >= 过渡强制复核间隔秒:
                    上次过渡强制复核时间 = 当前时间
                    上下文.置脚本状态(
                        "进攻过渡帧未确认页面，低频读取一张强制新帧；不重复点击"
                    )
                    复核页面 = self._识别已存在的战斗页面(
                        上下文,
                        强制=True,
                    )
                    if 复核页面 is not None:
                        既有页面 = 复核页面
                        if 既有页面 == "战斗中":
                            连续战斗页命中 += 1
                            if 连续战斗页命中 < self._入口战斗连续确认帧数:
                                上下文.置脚本状态(
                                    f"强制新帧战斗特征仅确认{连续战斗页命中}/"
                                    f"{self._入口战斗连续确认帧数}帧；"
                                    "继续等待搜索按钮，不跳过黑水评分"
                                )
                                上下文.脚本延时(350)
                                continue
                            上下文._入口已进入战斗 = True
                            self._标记本场资源评分不可用(
                                上下文,
                                "强制新帧确认已进入战斗，未渲染敌方搜索页",
                            )
                            上下文.置脚本状态(
                                "强制新帧确认进入战斗页，交给下兵流程"
                            )
                            return True
                        if 既有页面 == "战斗结算":
                            上下文.置脚本状态(
                                "攻击后强制新帧出现结算视觉，继续等待搜索/战斗页；禁止跳过下兵"
                            )
                            上下文.脚本延时(350)
                            continue
                        if 既有页面 in {"战斗奖励选择", "战斗星级奖励"}:
                            上下文.页面恢复失败 = True
                            上下文.停止事件.set()
                            上下文.置脚本状态(
                                "强制新帧检测到战斗奖励页，禁止选择奖励并停止输入"
                            )
                            return False

            # 断线弹窗会遮住军队页，但底层绿色按钮仍然可见；必须先
            # 处理弹窗，否则视觉检测会误把弹窗后的按钮当成可点击目标。
            断线弹窗, 断线按钮点 = 检测游戏登录状态任务._检测断线弹窗(屏幕图像)
            if 断线弹窗:
                断线恢复次数 += 1
                if 断线恢复次数 > 2:
                    上下文.置脚本状态(
                        "进攻入口连续两次检测到连接中断，停止点击并保留CoC前台"
                    )
                    return False
                上下文.置脚本状态(
                    f"进攻入口检测到连接中断，第{断线恢复次数}次尝试游戏内重新登入"
                )
                if not 上下文.点击已确认安全按钮(
                    断线按钮点[0], 断线按钮点[1], 延时=180
                ):
                    上下文.置脚本状态("连接中断恢复按钮点击失败，停止进攻入口")
                    return False
                上下文._重连复核截止 = time.monotonic() + 210
                已点击 = False
                上下文.脚本延时(5000)
                continue

            # 进入军队页或等待攻击按钮期间也可能出现升级详情面板；
            # 但一旦已经点击“寻找目标”或军队页“攻击”，就不能再调用
            # 主页弹窗关闭器。真实过渡帧可能同时露出结算底图、主世界
            # HUD 和宝石样式纹理，关闭器会把这张过渡图误当成升级/商店
            # 页面，继而发送 ESC 或留下 ``页面恢复失败``，表现为：
            # 已经进入攻击流程却不下兵、随后45秒超时。攻击输入已经发出
            # 后，此处只允许只读状态机继续确认搜索/战斗/结算，不再发送
            # 与当前攻击流程无关的恢复输入。
            if not 已点击寻找目标 and not 已点击:
                关闭升级面板 = getattr(上下文, "关闭升级详情弹窗", None)
                if callable(关闭升级面板) and 关闭升级面板(屏幕图像):
                    上下文.脚本延时(250)
                    已点击 = False
                    连续搜索页命中 = 0
                    continue
                if getattr(上下文, "页面恢复失败", False):
                    上下文.置脚本状态(
                        "升级详情弹窗处理后未确认主世界主页，停止进攻入口"
                    )
                    return False

            # CoC 新版可能在主页入口后先显示“普通对战/排位报名”模式页。
            # 旧流程只找橙色目标按钮，颜色边缘或缩放变化时会一直等到45秒
            # 超时。先用本帧的橙蓝双按钮几何关系筛选，再双帧复核并只点
            # 左侧普通对战 CTA；识别不一致或安全护栏拒绝时不补点其它位置。
            if 主世界入口已点击 and not 已点击寻找目标 and not 已点击:
                模式页候选 = 页面识别器.定位主世界战斗模式普通按钮(屏幕图像)
                if 模式页候选 is not None:
                    普通战斗点 = self._定位已确认模式页普通按钮(上下文)
                    if 普通战斗点 is None:
                        上下文.置脚本状态(
                            "新版模式页候选未通过双帧复核；继续只读等待，不发送输入"
                        )
                        上下文.脚本延时(350)
                        continue
                    if self._已收到停止请求(上下文):
                        上下文.置脚本状态(
                            "新版模式页双帧确认后收到停止请求，禁止点击普通对战"
                        )
                        return False
                    self._读取胜利之星状态(上下文)
                    排位决策 = self._评估模式页排位动作(上下文, 屏幕图像)
                    if 排位决策["动作"] == "报名":
                        点击安全按钮 = getattr(上下文, "点击已确认安全按钮", None)
                        报名点 = 排位决策["坐标"]
                        if callable(点击安全按钮) and 报名点 and 点击安全按钮(
                            报名点[0], 报名点[1], 延时=900
                        ):
                            上下文.置脚本状态(
                                f"主世界模式页已自动点击排位报名{报名点[0]},{报名点[1]}，随后继续常规战"
                            )
                    目标按钮点 = 普通战斗点
                    if 排位决策["动作"] == "进攻" and 排位决策["坐标"]:
                        目标按钮点 = 排位决策["坐标"]
                        上下文._本场为排位赛 = True
                        上下文._排位要求满兵 = True
                    elif getattr(上下文, "_仅排位赛任务", False):
                        上下文._本场为排位赛 = False
                        上下文._排位要求满兵 = False
                        上下文._排位本轮跳过 = True
                        上下文.置脚本状态(
                            f"仅排位赛任务：当前不可开打排位（{排位决策['原因']}），安全关闭模式页回主页"
                        )
                        self._关闭军队配置页回主页(上下文)
                        上下文._主世界战斗模式选择页 = False
                        return True
                    else:
                        上下文._本场为排位赛 = False
                        上下文._排位要求满兵 = False
                    点击安全按钮 = getattr(上下文, "点击已确认安全按钮", None)
                    if not callable(点击安全按钮) or not 点击安全按钮(
                        目标按钮点[0], 目标按钮点[1], 延时=700
                    ):
                        上下文._本场为排位赛 = False
                        上下文._排位要求满兵 = False
                        上下文.置脚本状态(
                            "新版排位搜索对手按钮安全点击失败，停止入口并保留当前页面"
                            if 目标按钮点 != 普通战斗点
                            else "新版普通对战按钮安全点击失败，停止入口并保留当前页面"
                        )
                        return False
                    上下文._主世界战斗模式选择页 = False
                    已点击寻找目标 = True
                    if 进度 is not None:
                        进度.已发起匹配 = True
                    # 模式页可能在慢机/高负载时就耗掉大半个窗口；推进到下一步后
                    # 给军队配置页/搜索页一个完整的等待窗口。
                    截止时间 = max(截止时间, time.monotonic() + 30.0)
                    if 上下文._本场为排位赛:
                        上下文.置脚本状态(
                            f"主世界入口后双帧确认模式页并允许进入排位配置页，点击排位搜索对手"
                            f"{目标按钮点[0]},{目标按钮点[1]}（要求满兵 100%）"
                        )
                    else:
                        上下文.置脚本状态(
                            f"主世界入口后双帧确认新版模式页，只点击普通对战"
                            f"{普通战斗点[0]},{普通战斗点[1]}；不点排位报名"
                        )
                    continue

            if not 已点击寻找目标 and not 已点击:
                寻找目标点 = self._检测寻找目标按钮(屏幕图像)
                if 寻找目标点 is not None:
                    if self._已收到停止请求(上下文):
                        上下文.置脚本状态(
                            "识别到寻找战斗目标按钮后收到停止请求，禁止点击"
                        )
                        return False
                    上下文.置脚本状态(
                        f"识别到寻找战斗目标按钮，动态点击{寻找目标点[0]},{寻找目标点[1]}"
                    )
                    if not 上下文.点击(
                        寻找目标点[0], 寻找目标点[1], 延时=700, 是否精确点击=True
                    ):
                        上下文.置脚本状态("寻找战斗目标按钮点击被安全护栏拒绝")
                        return False
                    已点击寻找目标 = True
                    if 进度 is not None:
                        进度.已发起匹配 = True
                    截止时间 = max(截止时间, time.monotonic() + 30.0)
                    continue

            if not 已点击:
                攻击点 = self._检测攻击按钮(屏幕图像)
                if 攻击点 is not None and not self._攻击点稳了(攻击点):
                    上下文.脚本延时(300)
                    continue
                if 攻击点 is not None:
                    if self._已收到停止请求(上下文):
                        上下文.置脚本状态(
                            "识别到军队配置攻击按钮后收到停止请求，禁止点击"
                        )
                        return False
                    参数 = {"采样": 采样} if getattr(上下文, "_本场为排位赛", False) else {}
                    if not self._检查军队容量(上下文, 屏幕图像, **参数):
                        # 若仅因「部落援军还没到齐」（用户手动开了排位要求满援军），先试一次突袭奖章补援再复核
                        if (
                            getattr(上下文, "_本场为排位赛", False)
                            and not 已尝试奖章补援
                            and getattr(上下文, "_最近排位未就绪原因", "") == "部落援军还没到齐"
                        ):
                            已尝试奖章补援 = True
                            try:
                                from 任务流程.主世界打鱼 import 排位补援军

                                if 排位补援军.尝试排位奖章补援军(上下文, 屏幕图像).get("已补援"):
                                    截止时间 = max(截止时间, time.monotonic() + 30.0)
                                    上下文.脚本延时(400)
                                    continue
                            except Exception:
                                记录当前异常()
                        if getattr(上下文, "_本场为排位赛", False):
                            排位没就绪 += 1
                            if 排位没就绪 >= 3:
                                # rc290：少王、少援军看 42 秒也不会变，还会把空档打仗一起拖住。
                                # 15 分钟内先不进排位，照常打普通战。
                                上下文._排位没就绪到 = time.monotonic() + 排位状态.没就绪歇多久秒
                                上下文.置脚本状态("排位还没准备好，先回主页；15 分钟内改打普通战")
                                break
                        上下文.脚本延时(350)
                        continue
                    # 只有确认满兵 + 够王即将开打排位时才花少量突袭奖章补齐缺口援军（绝不乱花）
                    if getattr(上下文, "_本场为排位赛", False) and not 已尝试奖章补援:
                        已尝试奖章补援 = True
                        try:
                            from 任务流程.主世界打鱼 import 排位补援军

                            if 排位补援军.尝试排位奖章补援军(上下文, 屏幕图像).get("已补援"):
                                截止时间 = max(截止时间, time.monotonic() + 30.0)
                                上下文.脚本延时(400)
                                continue
                        except Exception:
                            记录当前异常()
                    上下文.置脚本状态(
                        f"识别到军队配置页攻击按钮，动态点击{攻击点[0]},{攻击点[1]}"
                    )
                    攻击点击成功 = 上下文.点击(
                        攻击点[0], 攻击点[1], 延时=700, 是否精确点击=True
                    )
                    if not 攻击点击成功:
                        # 点击入口后，安全护栏会在延时结束时再取一帧。
                        # 测试服有时已经切入战斗，但这一帧仍短暂命中上一场
                        # 结算视觉，导致点击()返回 False；如果立即终止，游戏
                        # 会留在真实战斗页而机器人线程退出，表现为“没有下兵”。
                        # 这里仅在攻击按钮已经确认存在的前提下做一次新帧复核：
                        # 明确仍在主世界/军队页才算真正拒绝，其余过渡页交给
                        # 后续状态机确认，绝不发送额外点击或 ESC。
                        try:
                            try:
                                复核页面 = 上下文.识别点击画面(强制=True)
                            except TypeError:
                                复核页面 = 上下文.识别点击画面()
                        except Exception:
                            记录当前异常()
                            复核页面 = None
                        页面名称 = str(getattr(复核页面, "页面", "") or "")
                        if 页面名称 not in {"主世界主页", "夜世界主页", "军队配置页"}:
                            已点击 = True
                            截止时间 = max(截止时间, time.monotonic() + 30.0)
                            if 进度 is not None:
                                进度.已发起匹配 = True
                            上下文.置脚本状态(
                                f"攻击点击后安全护栏返回False，但当前页面为{页面名称 or '过渡未知'}；"
                                "按已进入攻击流程继续复核，禁止重复点击"
                            )
                            continue
                        上下文.置脚本状态("攻击按钮点击被安全护栏拒绝")
                        return False
                    已点击 = True
                    # rc342：12/22 15:59 补援军用掉大半个窗口，点完攻击刚好到点，循环直接退出，
                    # 「确认进攻」弹窗没人处理，这场白等。推进到下一步就重新给足时间。
                    截止时间 = max(截止时间, time.monotonic() + 30.0)
                    if 进度 is not None:
                        进度.已发起匹配 = True
                    continue

            # 首次主世界入口点击没有产生任何选择面板时，读取一帧新的
            # 页面证据再补点；军队配置页、搜索页、战斗页均不会进入该
            # 分支。重试次数很小，避免在异常页面持续发送输入。
            当前时间 = time.monotonic()
            if (
                主世界入口已点击
                and not 已点击寻找目标
                and not 已点击
                and 主世界入口重试次数 < 最大主世界入口重试次数
                and 当前时间 - 上次主世界入口重试时间 >= 主世界入口重试间隔秒
            ):
                if self._已收到停止请求(上下文):
                    上下文.置脚本状态(
                        "主世界进攻入口重试前收到停止请求，禁止点击"
                    )
                    return False
                try:
                    主页证据 = 上下文.识别点击画面(强制=True)
                except TypeError:
                    主页证据 = 上下文.识别点击画面()
                except Exception as 异常:
                    上下文.置脚本状态(f"主世界进攻入口重试前页面识别失败：{异常}")
                    主页证据 = None
                if (
                    getattr(主页证据, "页面", "") == "主世界主页"
                    and getattr(主页证据, "世界", "") == "主世界"
                    and float(getattr(主页证据, "可信度", 0.0) or 0.0) >= 0.70
                ):
                    主世界入口重试次数 += 1
                    上次主世界入口重试时间 = 当前时间
                    上下文.置脚本状态(
                        f"主世界进攻入口未弹出选择面板，第{主世界入口重试次数}次安全重试"
                    )
                    if not 上下文.点击(
                        *锚定(主世界战斗菜单), 700, 是否精确点击=True
                    ):
                        上下文.置脚本状态("主世界进攻入口重试被安全护栏拒绝")
                        return False
                    continue

            if 当前时间 - 上次提示时间 >= 3.0:
                上下文.置脚本状态(
                    "等待军队配置页攻击按钮或敌方搜索页面，避免误点击其他页面"
                )
                上次提示时间 = 当前时间
            上下文.脚本延时(350)

        # 不能因为最后一帧恰好越过截止时间就丢掉已经开始的战斗。入口
        # 一旦发送过攻击输入，追加的确认只读、不点击、不返回键。
        if self._超时后接管已进入战斗(
            上下文,
            已点击攻击入口=已点击,
            已点击寻找目标=已点击寻找目标,
        ):
            return True
        if 已点击 and getattr(上下文, "_本场为排位赛", False) and self._关掉残留排位弹窗(上下文):
            return True
        if getattr(上下文, "_军队未满待机", False):
            if 排位没就绪:
                # 缺的是王或援军，不是兵：不用清配兵缓存重新配一遍。
                self._关闭军队配置页回主页(上下文)
                return True
            self._清除陈旧自动配兵签名(上下文)
            self._关闭军队配置页回主页(上下文)
            上下文.置脚本状态(
                "军队容量在等待窗口内仍未恢复，已关闭配置页并清除配兵缓存，本轮跳过进攻；下一轮自动补齐并继续"
            )
            return True
        if 匹配等待已记录 and not getattr(上下文, "_本场为排位赛", False):
            卡了秒 = time.monotonic() - (匹配等待上限 - self.匹配等待最长秒)
            if 匹配等待.从匹配等待页回营(上下文, 卡了秒):
                上下文._搜索阶段自然回营 = True
                return True
        上下文.置脚本状态("进入进攻页面失败：45秒内未确认军队配置、搜索页或战斗页")
        return False


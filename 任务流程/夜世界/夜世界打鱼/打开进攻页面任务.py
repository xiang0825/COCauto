import time

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.夜世界打鱼.夜世界基础任务类 import 夜世界基础任务


class 打开进攻页面(夜世界基础任务):
    进攻等待超时秒 = 60.0
    进攻等待轮询毫秒 = 500
    _已进入匹配或战斗页面 = frozenset({"战斗中", "战斗过渡", "搜索对手中"})

    def __init__(self ,上下文: '任务上下文'):
        super().__init__(上下文)


    def _读取当前页面名称(self) -> str:
        识别 = getattr(self.上下文, "识别点击画面", None)
        if not callable(识别):
            return ""
        try:
            结果 = 识别(强制=True)
            return str(getattr(结果, "页面", "") or "")
        except Exception:
            return ""

    def _读取最近护栏页面名称(self) -> str:
        结果 = getattr(self.上下文, "_最近点击页面结果", None)
        return str(getattr(结果, "页面", "") or "")

    def _点击立即寻找后已进入战斗链路(self, 场景: str) -> tuple[bool, str]:
        """点击“立即寻找”被护栏返回 False 时，优先复核护栏当时看到的状态。

        实机点击“立即寻找”生效后，点击后护栏常已识别到“战斗过渡”
        （夜世界VS匹配过场）并阻断返回 False；若直接新截一帧，过场可能已
        切入无特征载入帧，导致误判点击失败并触发安全待命。
        """
        if (
            getattr(self.上下文, "页面恢复失败", False)
            or getattr(self.上下文, "_宝石保护已触发", False)
            or getattr(self.上下文, "_内存保护已触发", False)
        ):
            return False, self._读取最近护栏页面名称()

        护栏页面 = self._读取最近护栏页面名称()
        if 护栏页面 in self._已进入匹配或战斗页面:
            self.上下文.置脚本状态(
                f"夜世界{场景}护栏已确认进入{护栏页面}，判定点击已生效并继续等待进入战斗"
            )
            return True, 护栏页面

        拒绝后页面 = self._读取当前页面名称()
        if 拒绝后页面 in self._已进入匹配或战斗页面:
            self.上下文.置脚本状态(
                f"夜世界{场景}已进入{拒绝后页面}，继续等待进入战斗"
            )
            return True, 拒绝后页面

        if 拒绝后页面 in {"", "未知"}:
            for _ in range(2):
                停止事件 = getattr(self.上下文, "停止事件", None)
                if 停止事件 is not None and 停止事件.is_set():
                    break
                self.上下文.脚本延时(350)
                复核页面 = self._读取当前页面名称()
                if 复核页面 in self._已进入匹配或战斗页面:
                    self.上下文.置脚本状态(
                        f"夜世界{场景}短时复核已进入{复核页面}，判定点击已生效并继续等待进入战斗"
                    )
                    return True, 复核页面
                if 复核页面 and 复核页面 != "未知":
                    拒绝后页面 = 复核页面
                    break

        return False, 拒绝后页面

    def _尝试关闭星级奖励弹窗(self, 场景: str) -> bool:
        处理 = getattr(self.上下文, "处理战斗星级奖励弹窗", None)
        if not callable(处理):
            return False
        self.上下文.置脚本状态(f"夜世界{场景}检测到战斗星级奖励弹窗，尝试安全确认后继续")
        if not 处理(强制=True):
            return False
        self.上下文.脚本延时(500)
        当前页面 = self._读取当前页面名称()
        if 当前页面 != "夜世界主页":
            self.上下文.置脚本状态(
                f"夜世界{场景}战斗星级奖励弹窗确认后未回到夜世界主页"
                f"（当前：{当前页面 or '空'}），停止继续点击"
            )
            return False
        return True

    def 执行(self) -> bool:

        try:
            入口页面 = self._读取当前页面名称()
            if 入口页面 == "战斗星级奖励":
                if not self._尝试关闭星级奖励弹窗("打开进攻页面前"):
                    return False
                入口页面 = self._读取当前页面名称()
            if 入口页面 in {"断线弹窗", "系统维护"}:
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(f"夜世界打开进攻页面前检测到{入口页面}，停止继续点击")
                return False
            if 入口页面 == "主世界主页":
                self.上下文.置脚本状态(
                    "夜世界打开进攻页面前检测到当前处于主世界主页（非夜世界），禁止点击进攻入口"
                )
                return False
            if 入口页面 in {"战斗中", "战斗过渡"}:
                self.上下文.置脚本状态(f"夜世界打开进攻页面前已处于{入口页面}，直接进入后续战斗流程")
                return True

            if self.上下文.点击(58, 536, 700) is False:  # 点击进攻
                if self._读取当前页面名称() == "战斗星级奖励" and self._尝试关闭星级奖励弹窗("点击进攻入口时"):
                    if self.上下文.点击(58, 536, 700) is False:
                        self.上下文.置脚本状态("夜世界进攻入口重试点击未被接受，停止后续页面操作")
                        return False
                else:
                    self.上下文.置脚本状态("夜世界进攻入口点击未被接受，停止后续页面操作")
                    return False
            if not self.是否出现开始进攻():
                点击后页面 = self._读取当前页面名称()
                if 点击后页面 == "战斗星级奖励" and self._尝试关闭星级奖励弹窗("进攻入口点击后"):
                    if self.上下文.点击(58, 536, 700) is False:
                        self.上下文.置脚本状态("夜世界进攻入口重试点击未被接受，停止后续页面操作")
                        return False
                    点击后页面 = self._读取当前页面名称()
                if 点击后页面 in {"断线弹窗", "系统维护"}:
                    self.上下文.页面恢复失败 = True
                    self.上下文.置脚本状态(f"夜世界进攻入口点击后检测到{点击后页面}，停止继续点击")
                    return False
                if 点击后页面 in {"战斗中", "战斗过渡"}:
                    self.上下文.置脚本状态(f"夜世界进攻入口点击后已直接进入{点击后页面}")
                    return True
                # 若选中了城墙/建筑或动画有短暂延迟，等待并最多补点一次进攻按钮。
                self.上下文.脚本延时(400)
                if not self.是否出现开始进攻():
                    if 点击后页面 in {"", "夜世界主页"}:
                        if self.上下文.点击(58, 536, 700) is False:
                            self.上下文.置脚本状态("夜世界进攻入口重试点击未被接受，停止后续页面操作")
                            return False
                    if not self.是否出现开始进攻():
                        重试后页面 = self._读取当前页面名称()
                        if 重试后页面 in {"战斗中", "战斗过渡"}:
                            self.上下文.置脚本状态(f"夜世界进攻入口重试后已进入{重试后页面}")
                            return True
                        raise RuntimeError("打开进攻页面失败")

            等待开始时间 = time.monotonic()
            while self.是否出现进攻需要等待():
                停止事件 = getattr(self.上下文, "停止事件", None)
                if 停止事件 is not None and 停止事件.is_set():
                    self.上下文.置脚本状态("收到停止信号，终止夜世界进攻等待")
                    return False
                if time.monotonic() - 等待开始时间 >= float(self.进攻等待超时秒):
                    self.上下文.置脚本状态(
                        f"夜世界进攻需要等待超过{int(self.进攻等待超时秒)}秒仍未结束，安全返回失败"
                    )
                    return False
                self.上下文.置脚本状态("出现进攻需要等待页面,等待倒计时结束中……")
                self.上下文.脚本延时(self.进攻等待轮询毫秒)

            # 夜世界按钮在不同语言包/缩放下文字和中心都会变化。先从
            # OCR 找按钮中心，找不到时才使用经过实机确认的参考坐标。
            # 这里不能直接复用旧的固定 y=380：繁体客户端的按钮中心约
            # 为 (600,397)，点击偏上会落在按钮外沿，后续就会一直等战斗。
            立即寻找点 = self._查找立即寻找按钮中心()
            if 立即寻找点 is None:
                立即寻找点 = (600, 397)
                self.上下文.置脚本状态(
                    "未从OCR定位立即寻找按钮，使用安全参考坐标600,397"
                )
            else:
                self.上下文.置脚本状态(
                    f"OCR定位立即寻找按钮：{立即寻找点[0]},{立即寻找点[1]}"
                )
            if self.上下文.点击(*立即寻找点, 延时=700, 是否精确点击=True) is False:
                已进战斗, 拒绝后页面 = self._点击立即寻找后已进入战斗链路("点击立即寻找时")
                if 已进战斗:
                    return True
                if 拒绝后页面 == "战斗星级奖励" and self._尝试关闭星级奖励弹窗("点击立即寻找前"):
                    if self.上下文.点击(58, 536, 700) is False:
                        self.上下文.置脚本状态("夜世界星级奖励关闭后重开进攻入口未被接受，停止本场任务")
                        return False
                    if not self.是否出现开始进攻():
                        self.上下文.置脚本状态("夜世界星级奖励关闭后未重新确认开始进攻面板，停止本场任务")
                        return False
                    重试寻找点 = self._查找立即寻找按钮中心() or 立即寻找点
                    if self.上下文.点击(*重试寻找点, 延时=700, 是否精确点击=True) is False:
                        重试已进战斗, _ = self._点击立即寻找后已进入战斗链路("重试点击立即寻找时")
                        if 重试已进战斗:
                            return True
                        self.上下文.置脚本状态("夜世界立即寻找按钮重试点击未被接受，停止本场任务")
                        return False
                else:
                    self.上下文.置脚本状态("夜世界立即寻找按钮点击未被接受，停止本场任务")
                    return False

            return True

        except RuntimeError as e:
            self.异常处理(e)
            return False
    def 是否出现开始进攻(self):
        """确认夜世界的开始进攻面板。

        官方客户端的中文资源可能返回简体“开始进攻”，也可能返回
        繁体“開始進攻”。原先只依赖简体模板，在繁体 MuMu 实机上模板
        分数不足，导致刚打开页面就被误判失败。
        """
        是否匹配, (x, y)= self.是否出现图片( "夜世界_开始进攻.bmp")
        if 是否匹配:
            return True

        # 模板对字体、语言、缩放比较敏感；标题 OCR 只取面板上方区域，
        # 不会把主世界资源栏的文字当成开始进攻标题。
        OCR结果 = self.执行OCR识别((180, 25, 620, 190))
        if self._OCR包含文本(OCR结果, ("开始进攻", "開始進攻")):
            self.上下文.置脚本状态("OCR确认开始进攻面板（兼容简体/繁体）")
            return True
        # 800x600 缩放下 RapidOCR 偶发把“攻”误识为“政”（如“开始进政”），
        # 需与“立即寻找/立即尋找”按钮坐标联合确认，避免误判其它弹窗。
        if self._OCR包含文本(OCR结果, ("开始进", "開始進")) and self._查找立即寻找按钮中心() is not None:
            self.上下文.置脚本状态("OCR联合确认开始进攻面板（标题前缀+立即寻找按钮）")
            return True
        return False

    def _查找立即寻找按钮中心(self):
        """返回“立即寻找/立即尋找”按钮的 800x600 逻辑坐标。"""
        区域 = (430, 320, 760, 520)
        OCR结果 = self.执行OCR识别(区域)
        for 项 in OCR结果 or []:
            if len(项) < 2:
                continue
            文本 = str(项[1]).replace(" ", "").replace("\n", "")
            # “立即”是按钮的稳定部分；允许 RapidOCR 把“找/尋”读错，
            # 但必须在按钮区域内并且具备可解析文本框。
            if "立即" not in 文本:
                continue
            try:
                框 = 项[0]
                点列表 = [(float(点[0]), float(点[1])) for 点 in 框]
                if len(点列表) < 2:
                    continue
                x = int(round(sum(点[0] for 点 in 点列表) / len(点列表)))
                y = int(round(sum(点[1] for 点 in 点列表) / len(点列表)))
                # OCR 返回的是裁剪区域内坐标，必须补回区域左上角。
                x += 区域[0]
                y += 区域[1]
                if y < 350 or not (480 <= x <= 700):
                    continue
                return x, y
            except (TypeError, ValueError, IndexError):
                continue
        return None

    @staticmethod
    def _OCR包含文本(识别结果, 目标文本) -> bool:
        for 项 in 识别结果 or []:
            if len(项) < 2:
                continue
            文本 = str(项[1]).replace(" ", "").replace("\n", "")
            if any(str(目标).replace(" ", "") in 文本 for 目标 in 目标文本):
                return True
        return False


    def 是否出现进攻需要等待(self):
        """验证是否已开始战斗"""
        是否匹配, (x, y)= self.是否出现图片( "夜世界_进攻需要等待.bmp|夜世界_进攻需要等待[1].bmp")
        return bool(是否匹配)


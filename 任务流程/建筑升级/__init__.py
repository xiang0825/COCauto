from 工具包.异常记录 import 记录当前异常
from datetime import datetime, timedelta
from 任务流程.夜世界.夜世界打鱼.夜世界基础任务类 import 夜世界基础任务
from 任务流程.建筑升级.升级普通建筑 import 升级普通建筑任务
from 任务流程.建筑升级.升级英雄 import 升级英雄任务

from 任务流程.建筑升级.寻找建筑 import 寻找建筑, 建筑查找模式
from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
from 任务流程.兵种或法术升级.打开研究面板 import 打开研究面板任务


def 刷墙工人短活上限(只做短活=True) -> int:
    """``只做短活`` 可以直接写几分钟以内；只写 True 就是一个半小时。"""
    from 模块.刷墙工人 import 短活最长分钟

    return 短活最长分钟 if 只做短活 is True else int(只做短活)


class 建筑升级任务(夜世界基础任务):
    """循环执行建筑升级，直到没有空闲工人为止；失败记录并一天内不重试"""

    def __init__(self, 上下文, 指定建筑覆盖=None, 启用建议覆盖=None, 只做短活=False, 先找="", 不留刷墙=False,
                 从推荐挑=None, 推荐不要=()):
        super().__init__(上下文)
        self.空闲工人: bool = False
        self.当前建筑: str | None = None
        # keep_busy（实验室和工人不闲）用自己的优先级列表调用本任务，
        # 不改写用户在 building/hero 里的配置；None 表示沿用设置。
        self._指定建筑覆盖 = None if 指定建筑覆盖 is None else list(指定建筑覆盖)
        self._启用建议覆盖 = 启用建议覆盖
        # rc303：这一趟是给留着刷墙的最后一个工人找短活
        self._只做短活 = 只做短活
        # R176：黑油满着花不完，最后一个工人这趟去升王，不留着刷墙
        self._不留刷墙 = 不留刷墙
        # rc378：大脑（没开 AI 就是规则）挑好的那一个，翻完整张菜单找它，找不到再照列表来
        self._先找 = 先找 or ""                  # 名字；或者一个函数，真有工人可派时才叫它定
        # rc397：先从菜单第一屏的「建议升级」里挑，挑不出再照列表往下翻
        self._从推荐挑, self._推荐不要 = 从推荐挑, tuple(推荐不要)
        self.本轮已升级建筑: list[str] = []
        self.本轮资源不足建筑: list[str] = []
        self.本轮跳过建筑: list[dict[str, str]] = []
        self.最新工人状态: dict[str, int] = {}

    def _写入建筑执行摘要(self, 状态: str, 原因: str) -> None:
        try:
            # rc298：菜单里看到红价就没点开的，也算「资源不足」，刷墙才会给它们留资源。
            for 名 in sorted(getattr(self.上下文, "_菜单红价建筑", None) or ()):
                if 名 not in self.本轮资源不足建筑:
                    self.本轮资源不足建筑.append(名)
            if 状态 == "跳过" and self.本轮资源不足建筑:
                状态 = "资源不足"
            self.上下文._最近建筑升级结果 = {
                "状态": 状态,
                "原因": 原因,
                "工人状态": dict(self.最新工人状态),
                "已升级": list(self.本轮已升级建筑),
                "资源不足": list(self.本轮资源不足建筑),
                "跳过明细": list(self.本轮跳过建筑),
            }
        except Exception:
            记录当前异常()

    def _工人全空着(self) -> bool:
        空闲, 总数 = self.最新工人状态.get("空闲"), self.最新工人状态.get("总数")
        return isinstance(空闲, int) and isinstance(总数, int) and 空闲 == 总数 > 0

    def _刷新最新工人快照(self) -> None:
        try:
            状态数据 = self.数据库.获取最新完整状态().状态数据
            工人 = 状态数据.get("工人状态") if isinstance(状态数据, dict) else None
            if isinstance(工人, dict) and "空闲工人" in 工人 and "工人总数" in 工人:
                self.最新工人状态 = {
                    "空闲": int(工人["空闲工人"]),
                    "总数": int(工人["工人总数"]),
                }
        except Exception:
            记录当前异常()

    def 执行(self) -> bool:
        try:
            # 部分测试通过 __new__ 构造实例而不调用 __init__，这里懒初始化统计字段。
            if not hasattr(self, "本轮已升级建筑"):
                self.本轮已升级建筑 = []
            if not hasattr(self, "本轮资源不足建筑"):
                self.本轮资源不足建筑 = []
            if not hasattr(self, "本轮跳过建筑"):
                self.本轮跳过建筑 = []
            if not hasattr(self, "最新工人状态"):
                self.最新工人状态 = {}
            # building/hero 共用同一实现；一轮计划只执行一次并统一处理两类目标。
            if not getattr(self, "_仅建议升级阶段", False):
                if self._本轮任务已执行():
                    self.上下文.置脚本状态(
                        "建筑/英雄共用升级任务已在本轮处理，跳过重复入口"
                    )
                    return True
                self.上下文._建筑英雄升级本轮已执行 = True
                self.上下文._菜单红价建筑 = set()

            指定覆盖 = getattr(self, "_指定建筑覆盖", None)
            建议覆盖 = getattr(self, "_启用建议覆盖", None)
            指定建筑 = (
                self.上下文.设置.欲升级的英雄或建筑
                if 指定覆盖 is None else list(指定覆盖)
            )
            启用建议建筑 = (
                self.上下文.设置.是否升级建议升级的建筑
                if 建议覆盖 is None else bool(建议覆盖)
            )
            if getattr(self, "_仅建议升级阶段", False):
                指定建筑 = []
            from 模块 import 本级进度

            指定建筑 = 本级进度.去掉大本营(指定建筑, self.上下文.置脚本状态)

            if not 指定建筑 and not 启用建议建筑:
                self.上下文.置脚本状态("建筑升级任务,要升级的建筑列表为空,并且没有启用升级建议建筑,跳过升级建筑任务")
                # building 和 hero 共用这个任务入口；未配置目标时是正常
                # 跳过，不能被调度器当成页面恢复失败，从而阻断后面的
                # 刷资源、战宠和研究任务。
                self._请求建筑任务退避("未配置固定或建议升级目标")
                return True

            # 研究流程被外部停止时，CoC 会把“请选择要升级的目标”留在
            # 画面上；该页仍露出主世界资源栏，通用主页识别可能误报为
            # 主世界。建筑任务必须先用研究页自己的 OCR/红色 X 收尾，
            # 否则后面的工人 OCR 和建筑入口点击都会落到错误页面。
            if not self._清理残留研究目标页():
                self.上下文.置脚本状态(
                    "建筑升级开始前未能清理残留研究目标页，禁止继续输入"
                )
                return False

            # 先检查上次失败时间
            完整状态 = self.数据库.获取最新完整状态().状态数据
            上次失败 = 完整状态.get("建筑升级失败记录")
            if 上次失败:
                失败时间 = datetime.fromtimestamp(上次失败.get("时间", 0))
                if datetime.now() - 失败时间 < timedelta(hours=self.上下文.设置.建筑升级检查间隔):
                    self.上下文.置脚本状态( F"建筑升级任务：上次失败距离现在不到 {self.上下文.设置.建筑升级检查间隔} 小时，暂不重试，等间隔过去后将再次尝试")
                    # 冷却期是正常的本轮跳过，不应触发任务计划的页面
                    # 故障保护。
                    self._请求建筑任务退避("建筑升级失败冷却期")
                    return True


            self.上下文.置脚本状态("开始执行循环建筑升级任务")

            if 指定建筑:
                self.上下文.置脚本状态(f"设置了要升级的固定建筑，将优先升级: {指定建筑}")
                # 使用本轮副本；每个成功提交的固定目标都要从副本中移除，
                # 否则英雄/建筑升级不消耗同一类工人时，下一轮会再次
                # 打开同一个“正在升级”目标，形成死循环。
                from 模块 import 账号模式
                升级列表 = list(指定建筑)
                if 账号模式.可以升王(getattr(self.上下文, "账号模式", None)):
                    升级列表.sort(key=lambda 名: 名 not in 寻找建筑.英雄名称集合)
                查找模式 = 建筑查找模式.指定建筑
            elif 启用建议建筑:
                self.上下文.置脚本状态("没有指定固定建筑，将升级建议列表中的第一个可用建筑")
                升级列表 = None  # 在寻找任务里动态确定，将会设置为升级建议列表中的建筑
                查找模式 = 建筑查找模式.建议升级中的第一个可用建筑

            本轮已提交建筑: set[str] = set()
            # 建议升级列表是在每次打开面板时动态 OCR 的。记录本轮已经
            # 看到过的候选，避免所有候选都被安全跳过后又回到循环顶部做
            # 一次转场首帧工人 OCR；该首帧偶尔没有 1/2 文本，会被误报为
            # “更新工人状态任务失败”。
            本轮建议候选: set[str] = set()
            # 指定模式最多处理本轮配置中的每个目标一次；建议模式也设
            # 有保护上限，防止 OCR 名称或提交状态异常时外层无限循环。
            最大升级轮数 = max(1, len(升级列表)) if 查找模式 == 建筑查找模式.指定建筑 else 80
            只做短活 = getattr(self, "_只做短活", False)
            if 只做短活:
                最大升级轮数 = 3
            先找 = getattr(self, "_先找", "") if 升级列表 else ""
            最大升级轮数 += bool(先找)
            从推荐挑 = None if 只做短活 else getattr(self, "_从推荐挑", None)
            if 从推荐挑:
                最大升级轮数 = max(8, 最大升级轮数)      # 推荐里的不一定在列表上，别因为列表短就提前收工
            for 升级轮次 in range(1, 最大升级轮数 + 1):
                # 1. 更新工人状态
                工人任务 = 更新工人状态任务(self.上下文)
                成功 = 工人任务.执行()
                if not 成功:
                    self.记录失败("更新工人状态任务失败")
                    return False

                self.空闲工人 = 工人任务.是否有空闲工人()
                self._刷新最新工人快照()
                if not self.空闲工人:
                    空闲数 = self.最新工人状态.get("空闲", 0)
                    总数 = self.最新工人状态.get("总数", "?")
                    状态说明 = f"无空闲工人（{空闲数}/{总数}）"
                    self.上下文.置脚本状态("无空闲工人，建筑升级结束")
                    self._写入建筑执行摘要(
                        "成功" if self.本轮已升级建筑 else "进行中等待",
                        (
                            f"本轮已升级 {'、'.join(self.本轮已升级建筑)}，{状态说明}"
                            if self.本轮已升级建筑
                            else 状态说明
                        ),
                    )
                    self._请求建筑任务退避("无空闲工人")
                    return True

                if getattr(self, "_指定建筑覆盖", None) is not None and not 只做短活 and not getattr(self, "_不留刷墙", False):
                    from 模块 import 刷墙工人

                    if 刷墙工人.该留(self.上下文):
                        原因 = "钱多到花不完，最后一个工人留着刷墙，不派几小时的活"
                        self.上下文.置脚本状态(f"建筑升级：{原因}")
                        self._写入建筑执行摘要(
                            "成功" if self.本轮已升级建筑 else "跳过",
                            (f"已升级 {'、'.join(self.本轮已升级建筑)}；" if self.本轮已升级建筑 else "") + 原因,
                        )
                        self._请求建筑任务退避("留一个工人刷墙")
                        return True

                # 2. 寻找可升级建筑（排位/部落战期间可上场英雄不够时本轮只升建筑）
                英雄限制 = self._英雄保留限制(本轮已提交建筑)
                这次只找, 成功 = "", False
                if 从推荐挑:
                    寻找任务 = 寻找建筑(self.上下文, list(升级列表 or []), 建筑查找模式.指定建筑,
                                  排除建筑名称=本轮已提交建筑, 禁止英雄=bool(英雄限制))
                    成功 = 寻找任务.从推荐里选(从推荐挑, getattr(self, "_推荐不要", ()))
                    if getattr(self.上下文, "页面恢复失败", False):
                        self._写入建筑执行摘要("失败", "看推荐升级时页面不可信")
                        self.记录失败("看推荐升级时页面不可信")
                        return False
                if not 成功 and 从推荐挑 and 查找模式 == 建筑查找模式.指定建筑 and not 升级列表:
                    self._写入建筑执行摘要("成功" if self.本轮已升级建筑 else "跳过",
                                   f"已升级 {'、'.join(self.本轮已升级建筑)}" if self.本轮已升级建筑 else "名单和推荐里都没有现在能升的")
                    self._请求建筑任务退避("名单和推荐里都没有现在能升的")
                    return True
                if not 成功:
                    if callable(先找):
                        先找 = 先找() or ""
                    if 先找 and (先找 not in 升级列表 or (英雄限制 and 先找 in 寻找建筑.英雄名称集合)):
                        先找 = ""
                    这次只找, 先找 = 先找, ""
                    寻找任务 = 寻找建筑(
                        self.上下文,
                        [这次只找] if 这次只找 else 升级列表,
                        查找模式,
                        排除建筑名称=本轮已提交建筑,
                        禁止英雄=bool(英雄限制 or 只做短活),
                        **({"工期上限分钟": 刷墙工人短活上限(只做短活)} if 只做短活 else {}),
                    )

                    成功 = 寻找任务.执行()
                if (这次只找 and not (成功 and 寻找任务.当前建筑) and getattr(寻找任务, "安全跳过", False)
                        and not getattr(self.上下文, "页面恢复失败", False)):
                    self._关掉误开的升级窗()
                    self.上下文.置脚本状态(f"菜单里现在升不了{这次只找}，照列表找别的")
                    continue
                if 查找模式 == 建筑查找模式.建议升级中的第一个可用建筑:
                    本轮建议候选.update(
                        str(名称).strip()
                        for 名称 in (getattr(寻找任务, "建筑列表", None) or [])
                        if str(名称).strip()
                    )
                if not 成功:
                    if getattr(寻找任务, "安全跳过", False):
                        self._关掉误开的升级窗()
                        self.上下文.置脚本状态(
                            "当前建筑/英雄未确认可升级，已安全跳过，不阻断后续任务"
                        )
                        if 查找模式 == 建筑查找模式.建议升级中的第一个可用建筑:
                            # 建议列表无可安全提交目标时，必须沿用建筑
                            # 任务的退避机制；否则调度器会把正常跳过当作
                            # 5 秒常规轮询，反复打开同一列表并 OCR。
                            self._写入建筑执行摘要(
                                "成功" if self.本轮已升级建筑 else ("资源不足" if self.本轮资源不足建筑 else "跳过"),
                                "建议列表无可安全提交目标（可能资源不足或均在升级）",
                            )
                            self._请求建筑任务退避("建议列表无可安全提交目标")
                        else:
                            建议阶段结果 = self._切换到建议升级阶段(
                                查找模式, 启用建议建筑
                            )
                            if 建议阶段结果 is not None:
                                return 建议阶段结果
                            self._写入建筑执行摘要(
                                "成功" if self.本轮已升级建筑 else ("资源不足" if self.本轮资源不足建筑 else "跳过"),
                                "固定建筑目标本轮不可见或资源不足",
                            )
                            self._请求建筑任务退避("固定目标本轮不可见")
                        return True
                    self._写入建筑执行摘要("失败", "寻找建筑任务执行失败")
                    self.记录失败("寻找建筑任务执行失败")
                    return False

                self.当前建筑 = 寻找任务.当前建筑
                if not self.当前建筑:
                    self.上下文.置脚本状态("未找到可升级建筑")
                    建议阶段结果 = self._切换到建议升级阶段(
                        查找模式, 启用建议建筑
                    )
                    if 建议阶段结果 is not None:
                        return 建议阶段结果
                    self._请求建筑任务退避("没有可安全升级的建筑")
                    return True

                from 模块.升级验收 import 暂缓, 登记
                # 工人全空着，就是刚才那个已经升完了（低本一两分钟一个），不用再等
                if 暂缓(self.上下文, "建筑", self.当前建筑) and not self._工人全空着():
                    # 只跳过这一个名字，还有别的工人空着就接着派别的。
                    self.上下文.置脚本状态(f"{self.当前建筑}：10 分钟内刚提交过同名的，先派别的")
                    if not self._升级提交后确认主世界():
                        return False
                    本轮已提交建筑.add(self.当前建筑)
                    if 查找模式 == 建筑查找模式.指定建筑:
                        升级列表 = [名称 for 名称 in 升级列表 if 名称 != self.当前建筑]
                        if not 升级列表 and not 从推荐挑:
                            建议阶段结果 = self._切换到建议升级阶段(查找模式, 启用建议建筑)
                            if 建议阶段结果 is not None:
                                return 建议阶段结果
                            self._写入建筑执行摘要("跳过", "固定目标都刚提交过")
                            self._请求建筑任务退避("固定目标都刚提交过")
                            return True
                    continue
                # 3. 升级找到的建筑
                if self.当前建筑 in ["野蛮人之王", "弓箭女皇", "亡灵王子", "飞盾战神", "大守护者","飞龙公爵"]:
                   升级任务 = 升级英雄任务(self.上下文, self.当前建筑)
                else:
                    升级任务 = 升级普通建筑任务(self.上下文, self.当前建筑)


                成功 = 升级任务.执行()
                if not 成功:
                    if getattr(self.上下文, "页面恢复失败", False):
                        self._写入建筑执行摘要("失败", f"{self.当前建筑} 升级收尾页面恢复失败，已停止继续迭代")
                        self.记录失败(f"{self.当前建筑} 升级收尾页面恢复失败")
                        return False
                    if getattr(升级任务, "安全跳过", False):
                        跳过原因 = str(getattr(升级任务, "跳过原因", "") or "资源不足或不可安全提交")
                        self.本轮跳过建筑.append({"目标": str(self.当前建筑), "原因": 跳过原因})
                        if "资源不足" in 跳过原因:
                            if self.当前建筑 not in self.本轮资源不足建筑:
                                self.本轮资源不足建筑.append(str(self.当前建筑))
                        self.上下文.置脚本状态(
                            f"{self.当前建筑}当前不可安全提交升级（{跳过原因}），已跳过，不阻断后续任务"
                        )
                        本轮已提交建筑.add(self.当前建筑)
                        if 查找模式 == 建筑查找模式.指定建筑:
                            升级列表 = [
                                名称 for 名称 in 升级列表
                                if 名称 != self.当前建筑
                            ]
                            if not 升级列表 and not 从推荐挑:
                                建议阶段结果 = self._切换到建议升级阶段(
                                    查找模式, 启用建议建筑
                                )
                                if 建议阶段结果 is not None:
                                    return 建议阶段结果
                                self.上下文.置脚本状态(
                                    "本轮固定建筑/英雄均已处理，结束建筑升级任务"
                                )
                                self._写入建筑执行摘要(
                                    "成功" if self.本轮已升级建筑 else ("资源不足" if self.本轮资源不足建筑 else "跳过"),
                                    (
                                        f"已升级 {'、'.join(self.本轮已升级建筑)}"
                                        if self.本轮已升级建筑
                                        else (
                                            f"资源不足待攒资源：{'、'.join(self.本轮资源不足建筑)}"
                                            if self.本轮资源不足建筑
                                            else "固定目标暂不可安全提交"
                                        )
                                    ),
                                )
                                self._请求建筑任务退避("固定目标暂不可安全提交")
                                return True
                        elif (
                            查找模式 == 建筑查找模式.建议升级中的第一个可用建筑
                            and 本轮建议候选
                            and 本轮建议候选.issubset(本轮已提交建筑)
                        ):
                            # 当前建议列表的候选已经全部安全处理完毕。不要
                            # 再回到 while 顶部读取工人 OCR，直接交给调度器
                            # 按检查间隔退避，避免转场空帧造成假失败。
                            self.上下文.置脚本状态(
                                "本轮建议候选均已安全处理，结束扫描并等待下次检查"
                            )
                            self._写入建筑执行摘要(
                                "成功" if self.本轮已升级建筑 else ("资源不足" if self.本轮资源不足建筑 else "跳过"),
                                (
                                    f"已升级 {'、'.join(self.本轮已升级建筑)}"
                                    if self.本轮已升级建筑
                                    else (
                                        f"资源不足待攒资源：{'、'.join(self.本轮资源不足建筑)}"
                                        if self.本轮资源不足建筑
                                        else "建议列表候选均已安全处理"
                                    )
                                ),
                            )
                            self._请求建筑任务退避("建议列表候选均已安全处理")
                            return True
                        continue
                    self._写入建筑执行摘要("失败", f"升级建筑 {self.当前建筑} 失败")
                    self.记录失败(f"升级建筑 {self.当前建筑} 失败")
                    return False

                self.上下文._最近存在合法消耗 = True
                from 模块.资源分配 import 清除已提交价格
                清除已提交价格(self.上下文, self.当前建筑)
                self.本轮已升级建筑.append(str(self.当前建筑))
                登记(self.上下文, "建筑", self.当前建筑)
                self._记进行中(self.当前建筑, getattr(寻找任务, "当前工期秒", None))
                self.上下文.置脚本状态(f"建筑升级已提交：{self.当前建筑}，待档案复核")
                本轮已提交建筑.add(self.当前建筑)
                if self.当前建筑 in 寻找建筑.英雄名称集合:
                    from 模块.英雄保留 import 记录英雄提交
                    记录英雄提交(self.数据库, self.当前建筑)
                # 无论固定目标列表是否已经处理完，都必须先关闭升级详情
                # 并连续确认回到主世界；不能在列表为空时提前 return，
                # 否则下一项任务可能把“立即完成/宝石”面板当作主页继续点。
                if not self._升级提交后确认主世界():
                    self._写入建筑执行摘要("失败", "升级提交后未确认回到主世界")
                    self.记录失败("升级提交后未确认回到主世界，阻止下一轮点击")
                    return False
                if 查找模式 == 建筑查找模式.指定建筑:
                    升级列表 = [
                        名称 for 名称 in 升级列表
                        if 名称 != self.当前建筑
                    ]
                    if not 升级列表 and not 从推荐挑:
                        建议阶段结果 = self._切换到建议升级阶段(
                            查找模式, 启用建议建筑
                        )
                        if 建议阶段结果 is not None:
                            return 建议阶段结果
                        self.上下文.置脚本状态("本轮固定建筑/英雄均已提交，结束建筑升级任务")
                        self._写入建筑执行摘要(
                            "成功",
                            f"本轮已提交升级：{'、'.join(self.本轮已升级建筑)}",
                        )
                        self._请求建筑任务退避("固定升级目标已处理")
                        return True

            建议阶段结果 = self._切换到建议升级阶段(
                查找模式, 启用建议建筑
            )
            if 建议阶段结果 is not None:
                return 建议阶段结果
            self.上下文.置脚本状态(
                f"建筑升级达到本轮上限{最大升级轮数}轮，停止继续扫描"
            )
            self._请求建筑任务退避("达到本轮升级轮数上限")
            return True

        except Exception as e:
            self.异常处理(e, 是否重启机器人=False)
            self.记录失败(f"任务异常: {str(e)}")
            return False

    def _记进行中(self, 名称: str, 秒) -> None:
        """刚派出去的马上写进「正在升级」。以前要等下次看菜单，界面上工人全忙、列表却少一个。"""
        if not 秒:
            return
        try:
            from 模块 import 托管决策脑

            托管决策脑.记录进行中项目(
                世界="主世界", 类别="建筑", 名称=str(名称), 剩余秒=秒, 新派=True,
                根目录=getattr(self.上下文, "_托管巡检根目录", None))
        except Exception:
            记录当前异常()

    def _本轮任务已执行(self) -> bool:
        """识别同一计划轮次中重复调度的 building/hero 共用入口。"""
        if not getattr(self.上下文, "_建筑英雄升级本轮已执行", False):
            return False
        try:
            当前等待秒 = max(
                0.0, float(getattr(self.上下文, "任务计划等待秒", 0.0) or 0.0)
            )
        except (TypeError, ValueError):
            当前等待秒 = 0.0
        # 调度器每轮开始时把等待重置为5秒；本任务正常结束时至少请求
        # 60秒退避。因此等待回到短轮询值表示新一轮开始。
        if 当前等待秒 <= 5.0:
            self.上下文._建筑英雄升级本轮已执行 = False
            return False
        return True

    def _英雄保留限制(self, 本轮已提交: set[str]) -> str:
        """rc279：排位赛/部落战期间至少留 N 个英雄能上场（用户 12/18）；不够就返回原因，本轮不升英雄。"""
        try:
            from 模块 import 托管决策脑, 英雄保留, 账号档案

            保留数 = int(getattr(self.上下文.设置, "排位部落战保留英雄数", 2) or 0)
            if 保留数 <= 0:
                return ""
            可以, 原因 = 英雄保留.可以再升英雄(
                self.数据库,
                账号档案.读取最新(),
                托管决策脑.读取档案(getattr(self.上下文, "_托管巡检根目录", None)),
                保留数,
                本轮已提交=本轮已提交,
            )
        except Exception:
            记录当前异常()
            return ""
        if 原因 and 原因 != getattr(self, "_上次英雄保留说明", ""):
            self._上次英雄保留说明 = 原因
            self.上下文.置脚本状态(f"英雄保留：{原因}")
        return "" if 可以 else 原因

    def _切换到建议升级阶段(
        self, 查找模式: 建筑查找模式, 启用建议建筑: bool
    ) -> bool | None:
        """固定目标处理完成后，再用同一安全流程扫描建议升级列表。"""
        if (
            查找模式 != 建筑查找模式.指定建筑
            or not 启用建议建筑
            or getattr(self, "_仅建议升级阶段", False)
        ):
            return None
        if getattr(self.上下文, "页面恢复失败", False):
            return False
        # 进入建议升级阶段前先确保右侧建造菜单已收起，否则会遮挡右下角工人计数 OCR（如 2/5）导致假失败。
        try:
            当前页 = str(
                getattr(getattr(self.上下文, "_最近点击页面结果", None), "页面", "") or ""
            )
            if 当前页 == "建造菜单展开":
                from 任务流程.建造菜单公共 import 建造菜单助手

                建造菜单助手(self)._公共_关闭建造菜单(self.上下文, ESC说明="切换建议升级前关闭建造菜单")
        except Exception:
            记录当前异常()
        self._仅建议升级阶段 = True
        self.上下文.置脚本状态(
            "固定建筑/英雄目标已处理，继续扫描建议升级列表"
        )
        return self.执行()

    def 记录失败(self, 原因: str):
        """将失败状态记录到数据库"""
        失败记录 = {
            "时间": datetime.now().timestamp(),
            "原因": 原因
        }
        self.数据库.更新状态("建筑升级失败记录", 失败记录)
        self.上下文.置脚本状态(f"建筑升级失败记录已写入数据库: {原因}")

    def _关掉误开的升级窗(self) -> None:
        """没升成时把留在屏幕上的升级窗点红叉关掉。

        rc376：12/23 17:07 翻建造菜单时把滑动当成了点击，误开了大守护者的升级窗；通用护栏把英雄窗
        留给英雄任务，可这时没有英雄任务在跑，后面确认主页三次都不成，整轮停下。
        """
        关 = getattr(self.上下文, "关闭误开的窗口", None)
        if not callable(关):
            return
        try:
            关("这次没升成，收起留着的升级窗", 允许关英雄详情=True)
        except Exception:
            记录当前异常()

    def _请求建筑任务退避(self, 原因: str) -> None:
        """建筑暂时没有可安全处理目标时，降低下一轮扫描频率。"""
        try:
            配置间隔小时 = max(
                0.0, float(getattr(self.上下文.设置, "建筑升级检查间隔", 0.0) or 0.0)
            )
        except (TypeError, ValueError):
            配置间隔小时 = 0.0
        等待秒 = min(3600.0, max(60.0, 配置间隔小时 * 3600.0))
        请求等待 = getattr(self.上下文, "请求任务计划等待", None)
        if callable(请求等待):
            请求等待(等待秒, f"建筑升级：{原因}")
        else:
            # 兼容旧版上下文和轻量单元测试对象。
            try:
                当前等待 = max(
                    0.0, float(getattr(self.上下文, "任务计划等待秒", 0.0) or 0.0)
                )
            except (TypeError, ValueError):
                当前等待 = 0.0
            self.上下文.任务计划等待秒 = max(当前等待, 等待秒)
            self.上下文._任务计划等待原因 = f"建筑升级：{原因}"
        self.上下文.置脚本状态(
            f"建筑升级暂时退避：{原因}，约{int(等待秒 // 60)}分钟后再检查"
        )

    def _升级提交后确认主世界(self) -> bool:
        """升级提交后关闭详情面板，并用两帧识别确认主世界。

        这是建筑/英雄共用的收尾护栏。关闭器返回 False 只代表没有检测到
        升级详情面板；仍需继续做主页识别，不能把“没有检测到”当成主页。
        """
        关闭器 = getattr(self.上下文, "关闭升级详情弹窗", None)
        if callable(关闭器):
            try:
                关闭器()
            except Exception as 异常:
                self.上下文.置脚本状态(f"升级详情面板收尾失败：{异常}")
                return False
            if getattr(self.上下文, "页面恢复失败", False):
                self.上下文.置脚本状态(
                    "升级详情面板已处理但未确认主世界，禁止开始下一轮建筑操作"
                )
                return False

        识别 = getattr(self.上下文, "识别点击画面", None)
        if not callable(识别):
            self.上下文.置脚本状态("升级收尾无法执行主页复核，禁止继续点击")
            return False

        连续确认 = 0
        已尝试关菜单 = False
        剩余复核 = 2
        while 剩余复核 > 0:
            剩余复核 -= 1
            try:
                try:
                    结果 = 识别(强制=True)
                except TypeError:
                    结果 = 识别()
            except Exception as 异常:
                self.上下文.置脚本状态(f"升级收尾主页复核失败：{异常}")
                return False
            页 = str(getattr(结果, "页面", "") or "")
            依据 = str(getattr(结果, "依据", "") or "")
            if (页 == "建造菜单展开" or "建造菜单展开" in 依据) and not 已尝试关菜单:
                # 提交建筑升级后底层常保留右侧“建造菜单展开”抽屉；自动点右上角红X收起再重新做 2 帧主页复核，
                # 防止连续升级第 3/4 个建筑中途误判“未回到主世界”进入安全待命。
                已尝试关菜单 = True
                连续确认 = 0
                剩余复核 = 2
                self.上下文.置脚本状态("升级收尾检测到残留建造菜单，自动收起后继续复核主世界主页")
                try:
                    from 任务流程.建造菜单公共 import 建造菜单助手

                    建造菜单助手(self)._公共_关闭建造菜单(
                        self.上下文, ESC说明="升级收尾关闭残留建造菜单"
                    )
                except Exception:
                    记录当前异常()
                延时 = getattr(self.上下文, "脚本延时", None)
                if callable(延时):
                    延时(350)
                continue
            if (
                页 == "主世界主页"
                and getattr(结果, "世界", "") == "主世界"
                and float(getattr(结果, "可信度", 0.0) or 0.0) >= 0.70
            ):
                连续确认 += 1
                if 连续确认 >= 2:
                    self.上下文.置脚本状态("升级详情已关闭，连续确认回到主世界主页")
                    return True
            else:
                连续确认 = 0
            延时 = getattr(self.上下文, "脚本延时", None)
            if callable(延时):
                延时(250)

        self.上下文.置脚本状态("升级收尾未连续确认主世界，保留画面并停止后续操作")
        return False

    def _清理残留研究目标页(self) -> bool:
        """只清理 OCR 已确认的研究目标页，不发送盲目 ESC/BACK。"""
        if not callable(getattr(self.上下文, "点击", None)):
            return True
        try:
            清理任务 = 打开研究面板任务(self.上下文)
            结果 = 清理任务._清理残留研究面板()
            if 结果:
                return True
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态(
                "残留研究目标页清理失败，保留当前页面并停止建筑任务"
            )
            return False
        except Exception as 异常:
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态(f"残留研究目标页检查失败，停止建筑任务：{异常}")
            return False

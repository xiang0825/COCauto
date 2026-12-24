"""主世界实验室：通过新版建造菜单「军队升级」页直接研究。

2026-12-17 实机：新版界面点「军队升级」页里的条目会直接弹出研究确认窗，旧流程还在等
「请选择升级目标」页，等不到就放弃；而且它点的是列表第一项，不是计划要研究的目标。
16 本号的研究从 12/15 起一次都没提交成功，实验室空了 9 个多小时。

这里沿用夜世界星空实验室那套已经实机跑通的做法（rc219~rc220）：
打开「军队升级」页 → 读底部实验室计数 → 按研究计划找目标（会往下翻）→ 点它 →
在确认窗上只点亮绿色资源按钮（宝石、真钱、资源不足的红字一律不点）→ 收起回主页。
"""
from __future__ import annotations

import time
from 模块.名称识别 import 同名, 可研究, 研究禁用, 统计
from 模块 import 外观记忆
from 工具包.异常记录 import 记录当前异常
from 任务流程.夜世界.夜世界发育 import 夜世界发育任务, 解析建造菜单优先目标
from 任务流程.世界跳转.新版界面坐标 import 建造菜单军队升级计数区域, 锚定
from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务


class 主世界建造菜单研究任务(夜世界发育任务):
    """只做研究这一件事；工人、钟楼那些夜世界的步骤不调用。"""

    复用研究页文字 = True

    def _公共_识别建造菜单(self, 上下文, **参数):
        结果 = super()._公共_识别建造菜单(上下文, **参数)
        self._研究页 = 结果
        return 结果

    def 执行(self) -> bool:  # 不走夜世界发育的整套流程
        return self.研究(list(getattr(self.上下文.设置, "不闲研究优先级", []) or []))[0] == "已提交"

    def _查询实验室状态(self) -> tuple[int, int] | None:
        """建造菜单展开时读底部「军队升级」页签上的计数（如 0/1、1/1）；读不出返回 None。"""
        try:
            区域 = 锚定(建造菜单军队升级计数区域)
            结果 = self.执行OCR识别(区域)
            空闲, 总数 = 更新工人状态任务.解析工人计数(结果, 区域[0], None, 取最左=True)
            if 0 <= 空闲 <= 总数 <= 2 and 总数 > 0:
                return int(空闲), int(总数)
        except Exception:
            记录当前异常()
        return None

    def _收尾关闭残留面板(self, 说明: str) -> None:
        """关掉确认窗和建造菜单，直到确认回到主世界主页（夜世界版本只认夜世界主页）。"""
        from 任务流程.日常.面板工具 import 关到主页

        识别 = getattr(self.上下文, "识别点击画面", None)
        for _ in range(5):
            if not callable(识别):
                break
            try:
                结果 = 识别(强制=True)
            except Exception:
                记录当前异常()
                break
            页 = str(getattr(结果, "页面", "") or "")
            依据 = str(getattr(结果, "依据", "") or "")
            if 页 == "主世界主页":
                return
            if 页 == "建造菜单展开" or "建造菜单展开" in 依据:
                try:
                    self._公共_关闭建造菜单(self.上下文, 关闭延时=550, ESC说明=说明)
                except Exception:
                    记录当前异常()
                continue
            try:
                关到主页(self.上下文, 最多=2)
            except Exception:
                记录当前异常()
            try:
                self.上下文.脚本延时(350)
            except Exception:
                记录当前异常()
        try:
            self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明=f"{说明}(兜底)")
        except Exception:
            记录当前异常()

    def _余额不够(self, 目标名: str) -> str:
        """菜单上读得到价格和币种、且最近一次资源读数不够时返回说明；读不到就不拦。"""
        from 模块.资源分配 import 升级币种, 菜单价格

        币 = 升级币种.get(目标名)
        价格 = None
        选中页 = self._研究页
        self._复核页 = None
        try:
            当前页 = self._公共_识别建造菜单(self.上下文)
            self._复核页 = 当前页
            价格 = 菜单价格(当前页, lambda 文: 同名(目标名, 文))
        except Exception:
            价格 = None
        if not 价格:
            价格 = 菜单价格(选中页, lambda 文: 同名(目标名, 文))
        if not 价格 or not 币:
            return ""
        try:
            状态 = self.上下文.数据库.获取最新完整状态()
            资源 = (getattr(状态, "状态数据", None) or {}).get("家乡资源") or {}
            余额 = 资源.get(币)
        except Exception:
            return ""
        if not isinstance(余额, (int, float)) or 余额 >= 价格:
            return ""
        return f"{目标名}要{币}{价格:,}，现在只有{int(余额):,}，不点（点了会弹宝石补足）"

    def _这一行多久(self, 目标名: str) -> int | None:
        """研究页上这一项写着要多久（秒）；读不到返回 None。"""
        try:
            from 模块.刷墙工人 import 这一行秒数

            框 = next((项[0] for 项 in self._研究页 or () if 同名(目标名, str(项[1] or ""))), None)
            return 这一行秒数(self._研究页, 框) if 框 is not None else None
        except Exception:
            记录当前异常()
            return None

    def _专门找(self, 目标名: str, ocr: list, 排除: set[str]):
        """翻完整张「军队升级」页只找这一个；没找到就翻回最上面。返回（命中, 现在的菜单文字）。"""
        命中 = self._在当前菜单标签查找目标(
            [目标名], 初始ocr=ocr, 排除集合=排除, 允许兜底=False, 跳过城墙=True, 最大滑动次数=4, 保活说明="主世界实验室菜单扫描")
        if 命中 is not None:
            return 命中, ocr
        self.上下文.置脚本状态(f"实验室研究：菜单里现在研究不了{目标名}，照列表找别的")
        for _ in range(4):
            self._公共_快速滑动建造菜单(self.上下文, (692, 140), (692, 500), 时长毫秒=420, 保活说明="主世界实验室菜单翻回最上面")
        return None, self._公共_识别建造菜单(self.上下文) or []

    def 研究(self, 目标列表: list[str], *, 允许兜底: bool = False, 先找="") -> tuple[str, str, str]:
        """返回 (状态, 目标, 说明)。``先找``：大脑（没开 AI 就是规则）挑好的那一个，找不到再照列表来；
        给函数的话，确认实验室空着才叫它定。

        状态：已提交 / 忙碌 / 资源不足 / 无目标 / 回退（建造菜单没打开或不是新版，交给旧流程）。
        """
        打开成功, ocr = self._公共_打开建造菜单并切换标签(
            self.上下文,
            "军队升级",
            夜世界=False,
            识别函数=lambda: self._公共_识别建造菜单(self.上下文),
        )
        if not 打开成功:
            return "回退", "", "建造菜单「军队升级」页没打开"
        self.最近研究剩余秒, self.看到空着, 在研 = None, False, []
        try:
            from 模块 import 托管决策脑

            顶部研究 = 托管决策脑.解析建造菜单顶部升级中项目(ocr)
            在研 = [名 for 名, 秒 in 顶部研究 or () if 秒 and int(秒) > 0 and 可研究(名, "主世界")]
            剩余们 = [int(秒) for _名, 秒 in 顶部研究 or () if 秒 and int(秒) > 0]
            # rc252：记下最快完成的那项，托管到点前不必每轮打开菜单查实验室。
            self.最近研究剩余秒 = min(剩余们) if 剩余们 else None
            if 顶部研究:
                托管决策脑.批量同步建造菜单升级中项目(
                    "主世界", "实验室", 顶部研究,
                    根目录=getattr(self.上下文, "_托管巡检根目录", None),
                )
        except Exception:
            记录当前异常()
        状态 = self._查询实验室状态()
        if 状态 is not None and 状态[0] <= 0:
            self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="关闭建造菜单(实验室忙碌)")
            return "忙碌", "", f"实验室正在研究（{状态[0]}/{状态[1]}）"
        全空 = 状态 is not None and 状态[0] == 状态[1]          # 1/1，或哥布林研究员在时的 2/2
        if 在研 and not 全空:
            # rc383：计数没读到，或哥布林研究员在（1/2），菜单顶上又写着正在研究：再点只会弹出要宝石的窗
            self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="关闭建造菜单(实验室忙碌)")
            return "忙碌", "", f"实验室正在研究{在研[0]}"
        self.看到空着 = 全空
        self._外观库 = 外观记忆.加载(self.上下文)
        self._研究页 = ocr
        from 模块.资源分配 import 记录菜单价格, 清除已提交价格
        档案排除 = 研究禁用(getattr(self.上下文,"_本次名称档案",None),time.time())
        from 模块.升级验收 import 暂缓, 登记
        档案排除.update(名 for 名 in 目标列表 if 暂缓(self.上下文, "研究", 名))
        买不起: list[str] = []
        当前ocr = ocr
        if callable(先找):
            先找 = 先找() or ""
        for _次 in range(4):
            命中 = None
            if 先找 and 先找 not in 档案排除:
                命中, 当前ocr = self._专门找(先找, 当前ocr, 档案排除)
            先找 = ""
            命中 = 命中 or self._在当前菜单标签查找目标(
                list(目标列表 or []),
                初始ocr=当前ocr,
                排除集合=档案排除.union(买不起),
                允许兜底=允许兜底,
                跳过城墙=True,
                最大滑动次数=4,
                保活说明="主世界实验室菜单扫描",
            )
            if 命中 is None:
                统计(self.上下文,"研究","无可用目标")
                self._收尾关闭残留面板("关闭建造菜单(无研究目标)")
                if 买不起:
                    return "资源不足", 买不起[0], f"{'、'.join(买不起)} 资源不够，其他没有可研究的"
                return "无目标", "", "「军队升级」页里没有可研究的目标"
            目标名, 坐标 = 命中
            if 目标名 in 档案排除 or not 可研究(目标名, "主世界"):
                统计(self.上下文,"研究","档案或类别拒绝",目标名)
                self._收尾关闭残留面板("研究名称不在主世界名录")
                return "无目标", "", "无法核对研究类别，已跳过"
            self._研究页 = getattr(self, "_命中菜单页", self._研究页)
            图标 = 外观记忆.图标(getattr(self,"_最近建造菜单帧ROI",None),坐标[1])
            记录菜单价格(self.上下文, "研究", [目标名], self._研究页, 同名)
            研究秒 = self._这一行多久(目标名)
            # rc248：先比价再点。点了买不起的研究会弹「用宝石补足」，宝石保护
            # 锁住后整个托管停在待命（12/18 00:14 研究飞龙要 525 万圣水，只有 50 万）。
            不够 = self._余额不够(目标名)
            if not 不够:
                from 模块.菜单重读 import 局部重读
                复核 = 局部重读(self, self._复核页 or [], [目标名])
                if 解析建造菜单优先目标(复核,[目标名]) != 命中:
                    self._收尾关闭残留面板("研究行变化")
                    统计(self.上下文,"研究","坐标变化",目标名)
                    return "无目标", "", "比价后研究行已变化或未确认，不点旧坐标"
                break
            self.上下文.置脚本状态(f"实验室研究：{不够}，换下一项")
            买不起.append(目标名)
            当前ocr = self._公共_识别建造菜单(self.上下文) or []
        else:
            self._收尾关闭残留面板("关闭建造菜单(研究资源不足)")
            return "资源不足", 买不起[0], f"{'、'.join(买不起)} 资源都不够"
        self.上下文.置脚本状态(
            f"实验室研究：选中【{目标名}】" + ("" if 目标名 in (目标列表 or []) else "（计划里的都不在列表上，选第一项不闲着）")
        )
        if not self._公共_点击建造菜单安全点(self.上下文, 坐标[0], 坐标[1], 延时=900):
            self._收尾关闭残留面板("研究入口被拒")
            return "无目标", "", "研究入口点击被拒，未提交"
        成功, 说明 = self._尝试提交目标升级(
            目标名,
            前缀="实验室研究",
            入口标签=self.研究按钮标签,
            确认标签=self.确认按钮标签,
        )
        if 成功:
            登记(self.上下文, "研究", 目标名)
            统计(self.上下文,"研究","已提交",目标名)
            外观记忆.已确认(self.上下文,目标名,图标)
            清除已提交价格(self.上下文, 目标名)
            self.上下文._最近存在合法消耗 = True
            if 研究秒:
                self.上下文._最近研究提交耗时秒 = 研究秒
                try:
                    from 模块 import 托管决策脑

                    托管决策脑.记录进行中项目(世界="主世界", 类别="实验室", 名称=目标名, 剩余秒=研究秒, 新派=True,
                                       根目录=getattr(self.上下文, "_托管巡检根目录", None))
                except Exception:
                    记录当前异常()
            return "已提交", 目标名, 说明
        统计(self.上下文,"研究","确认未通过",目标名)
        return "资源不足", 目标名, 说明

"""切换账号后，把跟着账号走的缓存清掉。由 模块/__init__.py 登记成端口，多账号隔离 不直接 import 下游。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from 工具包.异常记录 import 记录当前异常


def 刷新下游模块缓存(*, 上下文: Any = None, 基础根: str | Path | None = None) -> None:
    try:
        from 模块 import AI经验库, 大脑, 本地模型助手
        大脑.忘掉()
        AI经验库.重置预灌注缓存()
        本地模型助手.重置运行状态()
        # 仅在正常目录（非传入临时基础根的纯单测）自动确保新槽预灌注
        if 基础根 is None:
            AI经验库.确保已预灌注基础经验()
    except Exception:
        记录当前异常()
    if 上下文 is not None:
        try:
            from 模块 import 账号模式

            if hasattr(上下文, "_锁定账号模式"):
                上下文._锁定账号模式 = 账号模式.当前模式(getattr(上下文, "设置", None))
        except Exception:
            记录当前异常()
        for 属性 in ("_上次资源栏直读时间", "_最近存在合法消耗", "_本次名称档案", "最近接管计划", "_托管巡检根目录",
                   # rc383：原地切槽时这几样没清，上一个号的升级价格、「刚提交过先别点」、「刚查过实验室」会算到新号头上
                   "升级预算档案", "_待验收升级", "_上次查研究段", "_最近研究提交耗时秒", "_黑油升王没成", "_为空工人回去过", "_排位下次读取", "_排位没就绪到",
                   "_竞赛打满说过", "_夜世界当前配兵阵容"):
            try:
                if hasattr(上下文, 属性):
                    setattr(上下文, 属性, {"_最近存在合法消耗": False, "_上次资源栏直读时间": 0.0}.get(属性))
            except Exception:
                pass

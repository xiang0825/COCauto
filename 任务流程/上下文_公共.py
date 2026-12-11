"""任务上下文各拆分模块共用的小工具（第 15 项从 基础任务框架.py 拆出，原模块仍重新导出）。"""
from __future__ import annotations

import importlib


class _延迟模块:
    """只在首次访问 OpenCV/Numpy 时载入 native 模块。"""

    def __init__(self, 模块名: str):
        self.模块名 = 模块名
        self._模块 = None

    def _解析(self):
        if self._模块 is None:
            self._模块 = importlib.import_module(self.模块名)
        return self._模块

    def __getattr__(self, 名称):
        return getattr(self._解析(), 名称)


class _延迟导入对象:
    def __init__(self, 模块名: str, 对象名: str):
        self.模块名 = 模块名
        self.对象名 = 对象名
        self._对象 = None

    def _解析(self):
        if self._对象 is None:
            模块 = importlib.import_module(self.模块名)
            self._对象 = getattr(模块, self.对象名)
        return self._对象

    def __call__(self, *参数, **关键字):
        return self._解析()(*参数, **关键字)


cv2 = _延迟模块("cv2")
np = _延迟模块("numpy")

_部落竞赛安全输入页面 = frozenset({
    "活动弹窗", "部落竞赛面板", "部落竞赛任务详情", "主世界主页",
})
_部落竞赛关闭X不可绕过页面 = frozenset({
    "选择卡片弹窗", "宝箱领奖页", "零食提示弹窗", "多按钮弹窗",
    "断线弹窗", "系统维护", "登录页", "模拟器桌面",
    "战斗中", "战斗过渡", "战斗结算", "战斗奖励选择",
})



def 是安全主页结果(
    页面结果,
    主世界最低可信度: float = 0.70,
    夜世界最低可信度: float = 0.70,
    允许空世界: bool = False,
) -> str:
    """页面识别结果是否为“安全主页”（主世界主页 / 夜世界主页）。

    世界与页面必须一致（允许空世界时空世界也算一致）。返回命中的世界名，
    未命中返回空字符串。夜世界玩家重连/关闭卡片后游戏回到的是夜世界主页，
    只认主世界主页会把成功恢复误判为失败（rc169 02:24 现场）。
    """
    页面 = str(getattr(页面结果, "页面", "") or "")
    世界 = str(getattr(页面结果, "世界", "") or "")
    try:
        可信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
    except (TypeError, ValueError):
        return ""
    if 页面 == "主世界主页":
        期望世界, 门槛 = "主世界", 主世界最低可信度
    elif 页面 == "夜世界主页":
        期望世界, 门槛 = "夜世界", 夜世界最低可信度
    else:
        return ""
    if 世界 != 期望世界 and not (允许空世界 and not 世界):
        return ""
    return 期望世界 if 可信度 >= 门槛 else ""

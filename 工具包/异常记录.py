"""被捕获错误的诊断出口。避免异常消息泄露账号、路径或 OCR 内容。"""
import logging
import sys
from threading import Lock
from time import monotonic as _时钟

_锁 = Lock()
_上次 = {}
_日志 = logging.getLogger("COCauto.异常")


def 记录当前异常():
    """只在 except 内调用。去重键仅含调用点和错误类型，不持有堆栈或异常实例。"""
    try:
        错误 = sys.exc_info()[1]
        if 错误 is None:
            return
        帧 = sys._getframe(1)
        模块 = 帧.f_globals.get("__name__", "")
        函数 = 帧.f_code.co_name
        行号 = 帧.f_lineno
        del 帧
        类型 = type(错误).__name__
        编号 = getattr(错误, "errno", None) if isinstance(错误, OSError) else None
        原因 = f"{类型} errno={编号}" if type(编号) is int else 类型
        键 = (模块, 函数, 行号, 原因)
        with _锁:
            现在 = _时钟()
            if 现在 - _上次.get(键, float("-inf")) < 600:
                return
            _上次[键] = 现在
        _日志.warning("异常留痕 %s.%s 第%d行遇到 %s", 模块, 函数, 行号, 原因)
    except Exception:
        # 诊断出口本身不可递归记录或干扰调用方的原始回退。
        pass

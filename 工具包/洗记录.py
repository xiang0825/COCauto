"""读回来的记录里有几项坏了（文字当数字、空值、写坏的串）：只丢掉那几项，当成没记过，别的照用。

坏的那一项不丢，每次用到都会报错，下兵、挑阵容、早报就一直用不了，而且自己好不了（rc366 破坏性测试）。
"""
import math


def 是数(值) -> bool:
    return isinstance(值, (int, float)) and math.isfinite(值)


def 洗(项, 数字=(), 串=(), 可空串=()) -> dict:
    """``数字`` 点名的键必须是能算的数，``串`` 必须全是数，``可空串`` 里可以有空的；没点名的键不动。"""
    项 = dict(项) if isinstance(项, dict) else {}
    for 键 in 数字:
        if 键 in 项 and not 是数(项[键]):
            del 项[键]
    for 键 in (*串, *可空串):
        if 键 in 项 and not (isinstance(项[键], list) and all(
                是数(值) or 值 is None and 键 in 可空串 for 值 in 项[键])):
            del 项[键]
    return 项


def 洗表(表, 数字=(), 串=(), 可空串=()) -> dict:
    """{名字: 一项记录}：不是一项记录的丢掉，剩下的逐项洗。"""
    return {名: 洗(项, 数字, 串, 可空串) for 名, 项 in 表.items() if isinstance(项, dict)} if isinstance(表, dict) else {}

"""电脑太忙时先别开打（rc382）。

12/18～12/24 核对一千多场：正常一场平均 1.4 星；电脑很忙、每秒截不到 0.8 张图的 10 场平均只有 0.3 星，
光下兵就要一分多钟，王和法术跟上时前面的兵早死光了。等它缓过来再打，比白送一场划算。
"""
from __future__ import annotations

import statistics
import time

多慢算忙 = 1.1            # 截一张图要几秒；平时 0.3～0.5 秒
最多等秒, 隔几秒看 = 180.0, 10.0
等不来多久不再等 = 3600.0      # 等满了还是忙：这台电脑就是慢，照打，一小时内不再等
_不等到 = 0.0


def _截图秒(上下文, 几张: int) -> float:
    用 = []
    for _ in range(几张):
        起 = time.perf_counter()
        上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        用.append(time.perf_counter() - 起)
    return statistics.median(用)


def 等一等(上下文) -> float:
    """电脑忙就等它缓过来再开打，返回等了几秒；量不出来就当不忙。"""
    global _不等到
    try:
        if time.monotonic() < _不等到 or _截图秒(上下文, 1) < 多慢算忙 or (慢 := _截图秒(上下文, 3)) < 多慢算忙:
            return 0.0
    except Exception:
        return 0.0                 # 截不了图由后面的步骤处理
    起 = time.monotonic()
    上下文.置脚本状态(f"电脑现在很忙（截一张图要 {慢:.1f} 秒），这时开打王和法术都跟不上，等它缓过来再打", 最多等秒 + 60)
    while time.monotonic() - 起 < 最多等秒:
        if 上下文.停止事件.wait(隔几秒看):
            return time.monotonic() - 起
        try:
            慢 = _截图秒(上下文, 3)
        except Exception:
            break
        if 慢 < 多慢算忙:
            上下文.置脚本状态(f"电脑缓过来了（截一张图 {慢:.1f} 秒），等了 {time.monotonic() - 起:.0f} 秒，开打")
            return time.monotonic() - 起
    _不等到 = time.monotonic() + 等不来多久不再等
    上下文.置脚本状态(f"等了 {time.monotonic() - 起:.0f} 秒还是忙，照打；一小时内不再等")
    return time.monotonic() - 起


__all__ = ["等一等"]

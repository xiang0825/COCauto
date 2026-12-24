"""BlueStacks Air 的可选双指手势。组帧、编码和传输分别可离线测试。"""
from __future__ import annotations

import re
import struct
import time
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class 捏合参数:
    起点比例: float = 0.22
    终点比例: float = 0.06
    步数: int = 12
    间隔毫秒: int = 20
    位数: int = 64

    def __post_init__(self):
        if not 0.03 <= self.终点比例 < self.起点比例 <= 0.22:
            raise ValueError("捏合起止点超出地图内区")
        if not isinstance(self.步数, int) or not 4 <= self.步数 <= 20:
            raise ValueError("步数应在 4～20 之间")
        if not 8 <= self.间隔毫秒 <= 60 or self.位数 not in (32, 64):
            raise ValueError("事件间隔或 ABI 位数无效")


_同步 = (0, 0, 0)
_释放 = ((3, 47, 1), (3, 57, -1), _同步, (3, 47, 0), (3, 57, -1), (1, 330, 0), _同步)


def 生成事件帧(宽, 高, 参数, 追踪基数, 方向):
    """每个 SYN_REPORT 同时提交两指的新位置，落指/抬指分开提交。"""
    if not (宽 > 0 and 高 > 0 and 0 <= 追踪基数 <= 65533):
        raise ValueError("触控坐标范围或追踪编号无效")

    def 坐标(指, 偏移):
        dy = 偏移 if 指 else -偏移
        dx = -dy if 方向 % 2 else dy
        return (3, 53, round(宽 * (0.5 + dx))), (3, 54, round(高 * (0.5 + dy)))

    帧 = [
        (0, _释放),
        (20, ((3, 47, 0), (3, 57, 追踪基数), *坐标(0, 参数.起点比例), (1, 330, 1), _同步)),
        (30, ((3, 47, 1), (3, 57, 追踪基数 + 1), *坐标(1, 参数.起点比例), _同步)),
    ]
    for 步 in range(1, 参数.步数 + 1):
        偏移 = 参数.起点比例 + (参数.终点比例 - 参数.起点比例) * 步 / 参数.步数
        帧.append((参数.间隔毫秒, ((3, 47, 0), *坐标(0, 偏移), (3, 47, 1), *坐标(1, 偏移), _同步)))
    帧.extend([(15, _释放[:3]), (0, _释放[3:])])
    return 帧


def 编码(事件, 位数):
    格式 = struct.Struct({32: "<iiHHi", 64: "<qqHHi"}[位数])
    return b"".join(格式.pack(0, 0, *项) for 项 in 事件)


def 生成手势命令(路径, 帧, 位数):
    """一条 shell 命令，按帧写 input_event。

    rc337 实机：安卓 13 的 printf 是逐字节 write 的，触摸设备只收整个 input_event（64 位 24 字节），
    直接写会报 Invalid argument。所以先把全部事件写进临时文件，再用 dd 按整包写进去。
    """
    if not re.fullmatch(r"/dev/input/event[0-9]+", 路径):
        raise ValueError("必须是已核实的触摸事件设备")
    单包 = {32: 16, 64: 24}[位数]
    帧们 = [(0, _释放), *帧]                      # 开头那份专门给收尾抬指用
    数据 = "".join(f"\\0{字节:03o}" for _, 事件 in 帧们 for 字节 in 编码(事件, 位数))

    def 写入(起, 个):
        return f"dd if=$f of={路径} bs={单包} skip={起} count={个} conv=notrunc 2>/dev/null"

    指令 = ["set -e", "f=/data/local/tmp/coc_zoom_$$.bin", f"printf '%b' '{数据}' >$f",
          "release() { " + 写入(0, len(_释放)) + "; rm -f $f; }",
          "trap release EXIT", "trap 'exit 1' HUP INT TERM"]
    起 = len(_释放)
    for 延时, 事件 in 帧:
        指令.append(写入(起, len(事件)))
        起 += len(事件)
        if 延时:
            指令.append(f"sleep {延时 / 1000:.3f}")
    return "; ".join(指令)


def 执行捏合(设备, 触摸设备, 参数, 追踪基数, 方向):
    路径, 宽, 高 = 触摸设备
    帧 = 生成事件帧(宽, 高, 参数, 追踪基数, 方向)
    命令 = 生成手势命令(路径, 帧, 参数.位数)
    停止 = getattr(设备, "停止事件", None)
    if 停止 is not None and 停止.is_set():
        return False
    设备._验证输入前台()
    if 停止 is not None and 停止.is_set():
        return False
    try:
        设备.执行(设备._设备shell脚本参数(命令), timeout=8, 允许重试=False)
    except BaseException as 原异常:
        # 传输失败时设备端 trap 可能未执行，只补释放，不重放落指。
        释放 = 生成手势命令(路径, [], 参数.位数)
        try:
            设备.执行(设备._设备shell脚本参数(释放), timeout=5, 允许重试=False)
        except BaseException as 补释放异常:
            原异常.add_note(f"补发双指释放也失败：{补释放异常}")
        raise
    return 停止 is None or not 停止.is_set()


def 比较手势(设备, 取图, 确认主页, 正在运行, 目录, 参数们, 等待=time.sleep, 准备=None):
    """人工先把镜头恢复到相同起点。每次输入前再次检查进程和干净主页。"""
    import cv2
    from 模块.公共 import 任务端口

    任务上下文 = 任务端口.取("任务上下文")

    结果 = []
    for 编号, 参数 in enumerate(参数们, 1):
        for 次 in range(1, 6):
            if 正在运行():
                raise RuntimeError("请先退出 COCauto")
            if 准备:
                准备(编号, 次)
            if 正在运行():
                raise RuntimeError("COCauto 已启动，停止测试")
            前 = 取图()
            if not 确认主页(前) or 正在运行():
                raise RuntimeError("未连续确认安全主页或 COCauto 正在运行，停止测试")
            前 = 取图()
            if not 确认主页(前) or 正在运行():
                raise RuntimeError("未连续确认安全主页或 COCauto 正在运行，停止测试")
            开始 = time.monotonic()
            if not 设备.游戏内拉远视距(次数=1, 连续参数=参数):
                raise RuntimeError("手势未完成")
            等待(0.6)
            if 正在运行():
                raise RuntimeError("COCauto 已启动，停止测试")
            后 = 取图()
            用时 = time.monotonic() - 开始
            成功, 原因 = 任务上下文.评估拉远视距视觉效果(前, 后)
            比例 = re.search(r"缩放比=([\d.]+)", 原因)
            for 标记, 图 in (("前", 前), ("后", 后)):
                副本 = 图.copy()
                副本[:副本.shape[0] // 4, :副本.shape[1] // 2] = 0
                if not cv2.imwrite(str(目录 / f"{编号}-{次}-{标记}.png"), 副本):
                    raise OSError("写入对比画面失败")
            结果.append({"组": 编号, "次": 次, "参数": asdict(参数), "秒": round(用时, 3),
                       "确认缩小": 成功, "缩放比": float(比例[1]) if 比例 else None, "证据": 原因})
    return 结果

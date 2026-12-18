"""游戏内已保存配置。未校准默认禁用。识别、点击和验收均不依赖固定点击坐标。"""

from 任务流程.日常 import 日常公共
from 任务流程.军队配置 import 兵种资料

分区 = ("兵种", "法术", "攻城")
默认参数 = {"calibrated": False, "启用": False, "映射": {}}


def 读取文字(任务, 图):
    if getattr(图, "shape", None) != (600, 800, 3):
        return []
    返回 = 任务.上下文.获取OCR引擎()(图)
    return 返回[0] if isinstance(返回, tuple) else 返回


def _匹配(行, 名):
    点们 = []
    for 框, 文, 分 in 行 or ():
        if "".join(文.split()) != 名:
            continue
        if not 0.9 <= float(分) <= 1 or len(框) != 4:
            return []
        点们.append(tuple(round(sum(轴) / 4) for 轴 in zip(*框)))
    return 点们


def 找入口(行):
    点 = _匹配(行, "已保存的配置")
    if len(点) == 1 and 300 <= 点[0][0] <= 510 and 38 <= 点[0][1] <= 85:
        return 点[0]


def _同行使用(行, 名):
    同名 = _匹配(行, 名)
    if not 找入口(行) or len(同名) != 1:
        return None
    x, y = 同名[0]
    if not 35 <= x < 550 or not 100 <= y <= 510:
        return None
    按钮 = [
        (a, b) for a, b in _匹配(行, "使用") if x + 60 <= a <= 735 and abs(y - b) <= 12
    ]
    if len(按钮) == 1:
        return 按钮[0]


def _复核后点击(任务, 定位, *, 改变阵容=False):
    上次 = None
    for _ in range(2):
        if 任务._已请求停止():
            return False
        图 = 任务._截图()
        行 = 读取文字(任务, 图)
        if not 行 or any(日常公共.含危险词(项[1]) for 项 in 行):
            return False
        点 = 定位(行)
        if not 点 or (上次 and 点 != 上次):
            return False
        x, y = 点
        if 日常公共.区域含宝石图标(图, (x - 70, y - 36, x + 70, y + 36)):
            return False
        if 上次 is None:
            任务.上下文.脚本延时(200)
        上次 = 点
    if 任务._已请求停止():
        return False
    if 改变阵容:
        # 只有将要发出可能改变阵容的输入才设待核标记。异常或回读失败时不能沿用旧签名。
        任务.上下文._保存配置待核实 = True
    return 任务.上下文.点击(*点, 延时=900, 是否精确点击=True) is True


def 尝试套用(任务, 配置, 参数=None):
    """未进入返回 None 走常规配兵。进入后不确定返回空字典，中止本次改配。"""
    from 任务流程.军队配置.编辑军队 import 配置签名

    if 参数 is None:
        参数 = 日常公共.加载日常参数("已保存军队", 默认参数)
    if (
        参数.get("启用") is not True
        or not 日常公共.已校准(参数)
        or set(配置) != set(分区)
    ):
        return None
    映射 = 参数.get("映射")
    名 = 映射.get(配置签名(配置)) if isinstance(映射, dict) else None
    if not isinstance(名, str) or not 名.strip() or 日常公共.含危险词(名):
        return None
    if not _复核后点击(任务, 找入口):
        return {}
    if not _复核后点击(任务, lambda 行: _同行使用(行, 名), 改变阵容=True):
        return {}
    return 验收阵容(任务, 配置)


def 验收阵容(任务, 配置):
    from 任务流程.军队配置.编辑军队 import 可复用配置

    for _ in range(2):
        if 任务._已请求停止():
            return {}
        标题 = _匹配(读取文字(任务, 任务._截图()), "我的军队")
        if len(标题) != 1 or not (90 <= 标题[0][0] <= 280 and 35 <= 标题[0][1] <= 85):
            return {}
        任务.上下文.脚本延时(250)
    总计划, 容量表 = {}, {}
    for 区 in 分区:
        快照, _ = 任务._读取分区阵容(区)
        if not 快照 or 任务._已请求停止():
            return {}
        容量 = 快照["容量"]
        单位 = 配置[区]
        人口 = {k: 兵种资料.人口(k) for k in 单位}
        if not 单位 or min(人口.values()) <= 0:
            return {}
        目标 = 兵种资料.按权重分配(单位, 容量[1], 人口) if 区 == "兵种" else 单位
        if not 可复用配置(快照, 目标, 容量):
            return {}
        总计划.update(目标)
        容量表[区] = 容量
    任务.上下文._保存配置待核实 = False
    return {"配置": 总计划, "人口": 容量表["兵种"], "分区容量": 容量表}

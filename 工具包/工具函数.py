from 工具包.异常记录 import 记录当前异常
import functools
import time
import unicodedata

import cv2


_夜世界大厅资源上限 = {
    # 建筑大师大厅自带金币/圣水容量 + 当前大厅可建造的两个储存罐容量。
    1: 50_000,
    2: 75_000,
    3: 350_000,
    4: 500_000,
    5: 2_100_000,
    6: 2_500_000,
    7: 3_500_000,
    8: 4_500_000,
    9: 5_500_000,
    10: 6_500_000,
}

# 夜世界最高 10 本储存上限为 6,500,000；预留少量活动/溢出余量，
# 拦截 8 位数串行 OCR 误读（如实机 17,159,383）。
夜世界单项资源合理上限 = 7_500_000

def 打印运行耗时(函数):
    @functools.wraps(函数)
    def 包装器(*参数, **关键字参数):
        开始时间 = time.time()
        结果 = 函数(*参数, **关键字参数)
        结束时间 = time.time()
        耗时 = 结束时间 - 开始时间
        try:
            print(f"函数「{函数.__name__}」运行耗时：{耗时:.4f} 秒")
        except (UnicodeEncodeError, OSError):
            # Windows 以 cp1252 启动源码/调试进程时，中文耗时日志不能
            # 反过来让已经成功完成的 OCR 任务失败；换成 ASCII 备用日志。
            try:
                安全函数名 = str(函数.__name__).encode(
                    "ascii", "backslashreplace"
                ).decode("ascii")
                print(f"elapsed {安全函数名}: {耗时:.4f}s")
            except (UnicodeEncodeError, OSError):
                # 日志输出永远不能改变业务函数的返回结果。
                pass
        return 结果
    return 包装器


def 生成贝塞尔轨迹(起点, 控制点1, 控制点2, 终点, 步数=30):
    """生成三阶贝塞尔曲线路径"""
    轨迹 = []
    for i in range(步数 + 1):
        t = i / 步数
        x = (1 - t) ** 3 * 起点[0] + 3 * (1 - t) ** 2 * t * 控制点1[0] + 3 * (1 - t) * t ** 2 * 控制点2[
            0] + t ** 3 * 终点[0]
        y = (1 - t) ** 3 * 起点[1] + 3 * (1 - t) ** 2 * t * 控制点1[1] + 3 * (1 - t) * t ** 2 * 控制点2[
            1] + t ** 3 * 终点[1]
        轨迹.append((int(x), int(y)))
    return 轨迹

def 显示图像(屏幕图像):
    cv2.imshow("test",屏幕图像)
    cv2.waitKey(0)
    cv2.destroyAllWindows()

def _资源识别容差(储存上限: int, 资源类型: str) -> int:
    # 低容量黑油仓也要按比例接近上限才算满；固定 3000 的误差会让
    # 100,000 容量在 97,000 就停刷，浪费剩余空间。OCR 容差下限设为500。
    最小绝对误差 = 15_000 if 资源类型 in {"金币", "圣水"} else 500
    return max(最小绝对误差, int(round(储存上限 * 0.005)))


def _资源接近已知上限(
    数值, 资源类型: str, 黑油储存上限=None, 候选上限=None, 最低绝对容差=None
) -> bool:
    """判断 OCR 数字是否落在常见容量附近；黑油必须使用账号的明确容量。

    资源栏 OCR 经常把容量末尾的数字读偏几百到几千，例如实机把
    20,000,000 读成 20,000,634。只检查字符串末尾 ``000`` 会漏掉这种
    正常情况，也会把任意中间值误当成已满。金币和圣水使用已确认档位；
    黑油按账号设置的储存上限判断，避免把碰巧接近整万的余额当作满仓。
    黑油比容量高出一成以内也算满；0、负数、未知黑油容量或无法转换的 OCR 结果都会返回 False。
    """
    try:
        数值 = int(float(str(数值).replace(",", "").strip()))
    except (TypeError, ValueError, OverflowError):
        return False
    if 数值 <= 0:
        return False

    if 资源类型 == "黑油":
        try:
            已知容量 = int(黑油储存上限)
        except (TypeError, ValueError, OverflowError):
            return False
        if 已知容量 <= 0:
            return False
        # 存不了比容量更多的油：读数略高就是末几位认错。12/22 02～08 点满仓的 320,000
        # 一直读成 326,000，差值超过容差被当成「没满」，白打了 77 场。高太多才是读串位，不信。
        return 已知容量 - _资源识别容差(已知容量, 资源类型) <= 数值 <= 已知容量 * 1.1

    if 资源类型 in {"金币", "圣水"}:
        if 候选上限 is None:
            # 只使用确认过的储存容量档位，而不是每 10 万都当成一个容量，
            # 否则 19,000,000 这种中间值也会被错误当成“已满”。新版实机
            # 资源栏已确认 31,000,000 容量；未观测到的中间档位不做猜测。
            候选上限 = (
                100_000, 200_000, 300_000, 500_000,
                1_000_000, 2_000_000, 4_000_000, 6_000_000,
                8_000_000, 10_000_000, 12_000_000, 14_000_000,
                16_000_000, 18_000_000, 20_000_000, 22_000_000,
                22_500_000, 31_000_000,
            )
    最近上限 = min(候选上限, key=lambda 上限: abs(数值 - 上限))
    容差 = (
        max(最低绝对容差, int(round(最近上限 * 0.005)))
        if 最低绝对容差 is not None
        else _资源识别容差(最近上限, 资源类型)
    )
    return abs(数值 - 最近上限) <= 容差


def _单资源按实测或档位已满(
    资源字典: dict,
    字典键: str,
    容量类型: str,
    历史峰值: dict | None = None,
    黑油储存上限=None,
) -> bool:
    """优先依据本账号实测的 ``储罐参考上限`` 与进度条占比判定是否满仓，避免把 1404万/2250万 误判成 1400万档已满。"""
    当前值 = 资源字典.get(字典键, 0)
    try:
        当前数 = int(float(str(当前值).replace(",", "").strip()))
    except (TypeError, ValueError, OverflowError):
        return False
    if 当前数 <= 0:
        return False

    # 1) 若已知视觉进度条占比且明显未满（< 92%），绝不被低档位表误判为满仓
    占比键 = f"{字典键}进度条占比"
    if 占比键 in 资源字典 and 资源字典.get(占比键) is not None:
        try:
            占比 = float(资源字典.get(占比键))
            if 0.0 < 占比 < 0.92:
                return False
        except (TypeError, ValueError):
            pass

    # 2) 若已有本账号实测/校准后的储罐参考上限，严格按该上限判定（不退回固定多档位表）
    参考上限表 = 资源字典.get("储罐参考上限")
    if isinstance(参考上限表, dict) and 参考上限表.get(字典键):
        try:
            实测上限 = int(float(参考上限表.get(字典键)))
        except (TypeError, ValueError, OverflowError):
            实测上限 = 0
        if 实测上限 > 0:
            容差 = max(_资源识别容差(实测上限, 容量类型), int(round(实测上限 * 0.01)))
            return 当前数 >= 实测上限 - 容差

    # 3) 兼容无参考上限时的历史峰值 + 固定档位表逻辑
    if isinstance(历史峰值, dict):
        try:
            历史值 = int(历史峰值.get(字典键, 0))
            if 容量类型 == "黑油" and int(黑油储存上限 or 0) > 0:
                # 领奖励能超出仓库一点、数字也会读高：峰值最多按容量算。12/25 主号三样全满（黑油正好 500,000），
                # 被以前的 506,500 比成「没满」，满仓该做的一样没做，一早上专挑难打的（rc392）
                历史值 = min(历史值, int(黑油储存上限))
            if (
                _资源接近已知上限(历史值, 容量类型, 黑油储存上限)
                and 当前数 < 历史值 - _资源识别容差(历史值, 容量类型)
            ):
                return False
        except (TypeError, ValueError, OverflowError):
            return False
    return _资源接近已知上限(当前数, 容量类型, 黑油储存上限)


def 是否家乡资源打满(
    资源字典: dict,
    历史峰值: dict | None = None,
    黑油储存上限=None,
) -> bool:
    """根据已确认资源判断主世界是否已达到容量。

    低本没有黑油储存时，黑油为 0 不应阻塞“已满”判断；但金币和圣水
    仍必须同时接近各自容量。识别失败的 0 不会被当成资源已满。
    """
    if not isinstance(资源字典, dict) or 资源字典.get("识别成功") is False:
        return False
    黑油 = 资源字典.get("黑油", 0)
    黑油已确认无储存 = str(黑油).strip() in {"0", "0.0", "0.00", ""}
    return (
        _单资源按实测或档位已满(资源字典, "金币", "金币", 历史峰值, 黑油储存上限)
        and _单资源按实测或档位已满(资源字典, "圣水", "圣水", 历史峰值, 黑油储存上限)
        and (
            黑油已确认无储存
            or _单资源按实测或档位已满(资源字典, "黑油", "黑油", 历史峰值, 黑油储存上限)
        )
    )



def 是否目标资源打满(
    资源字典: dict,
    战利品优先级: str,
    历史峰值: dict | None = None,
    黑油储存上限=None,
) -> bool:
    """按当前战利品优先级和账号容量设置判断目标资源是否已满。

    定向刷金币、圣水或黑水时，只需目标资源达到可确认容量即可待机；
    均衡或未知优先级继续采用原有的全资源判断，避免改变旧配置语义。
    """
    目标资源 = {
        "金币": ("金币", "金币"),
        "圣水": ("圣水", "圣水"),
        "黑水": ("黑油", "黑油"),
    }.get(str(战利品优先级 or "").strip())
    if 目标资源 is None:
        return 是否家乡资源打满(资源字典, 历史峰值, 黑油储存上限)
    if not isinstance(资源字典, dict) or 资源字典.get("识别成功") is False:
        return False

    字典键, 容量类型 = 目标资源
    return _单资源按实测或档位已满(资源字典, 字典键, 容量类型, 历史峰值, 黑油储存上限)


def _安全解析正整数(值) -> int:
    try:
        数值 = int(float(str(值).replace(",", "").strip()))
    except (TypeError, ValueError, OverflowError):
        return 0
    return 数值 if 数值 > 0 else 0


def _解析夜世界大厅容量(等级) -> int | None:
    if 等级 is None:
        return None
    try:
        等级文本 = str(等级).strip().upper()
        if 等级文本.startswith("BH"):
            等级文本 = 等级文本[2:].strip()
        建筑大师大厅等级 = int(等级文本)
    except (TypeError, ValueError, OverflowError):
        return None
    return _夜世界大厅资源上限.get(建筑大师大厅等级)


def _有效夜世界历史峰值(历史峰值: dict | None) -> tuple[int, int]:
    if not isinstance(历史峰值, dict):
        return 0, 0
    历史金币 = _安全解析正整数(历史峰值.get("金币", 0))
    历史圣水 = _安全解析正整数(历史峰值.get("圣水", 0))
    if 历史金币 > 夜世界单项资源合理上限:
        历史金币 = 0
    if 历史圣水 > 夜世界单项资源合理上限:
        历史圣水 = 0
    return 历史金币, 历史圣水


def 推断夜世界储存参考上限(
    资源字典: dict,
    历史峰值: dict | None = None,
    等级=None,
) -> dict[str, int]:
    """推断夜世界金币/圣水参考储存上限，避免高本账号路过低档位被误判满仓。"""
    if not isinstance(资源字典, dict) or 资源字典.get("识别成功") is False:
        return {}
    当前金币 = _安全解析正整数(资源字典.get("金币", 0))
    当前圣水 = _安全解析正整数(资源字典.get("圣水", 0))
    if (
        当前金币 <= 0
        or 当前圣水 <= 0
        or 当前金币 > 夜世界单项资源合理上限
        or 当前圣水 > 夜世界单项资源合理上限
    ):
        return {}

    if 等级 is not None:
        明确容量 = _解析夜世界大厅容量(等级)
        if 明确容量 is None:
            return {}
        return {"金币": 明确容量, "圣水": 明确容量}

    已知档位 = tuple(sorted(_夜世界大厅资源上限.values()))
    历史金币, 历史圣水 = _有效夜世界历史峰值(历史峰值)
    全局峰值 = max(历史金币, 历史圣水, 当前金币, 当前圣水)

    参考容量 = 0
    for 候选值, 类型 in ((历史金币, "金币"), (历史圣水, "圣水")):
        if 候选值 > 0 and _资源接近已知上限(
            候选值, 类型, 候选上限=已知档位, 最低绝对容差=500
        ):
            档位 = min(已知档位, key=lambda d: abs(候选值 - d))
            参考容量 = max(参考容量, 档位)
    if 参考容量 > 0 and 全局峰值 > int(参考容量 * 1.05):
        for 档位 in 已知档位:
            if 档位 >= 全局峰值:
                参考容量 = max(参考容量, 档位)
                break

    if 参考容量 == 0:
        for 容量 in reversed(已知档位):
            容差 = max(500, int(round(容量 * 0.005)))
            if 历史金币 > 容量 + 容差 or 历史圣水 > 容量 + 容差:
                continue
            if _资源接近已知上限(
                当前金币, "金币", 候选上限=(容量,), 最低绝对容差=500
            ) and _资源接近已知上限(
                当前圣水, "圣水", 候选上限=(容量,), 最低绝对容差=500
            ):
                参考容量 = 容量
                break

    if 参考容量 == 0:
        最高档 = 已知档位[-1]
        if _资源接近已知上限(
            当前金币, "金币", 候选上限=(最高档,), 最低绝对容差=500
        ) or _资源接近已知上限(
            当前圣水, "圣水", 候选上限=(最高档,), 最低绝对容差=500
        ):
            参考容量 = 最高档

    if 参考容量 <= 0:
        return {}
    return {"金币": 参考容量, "圣水": 参考容量}


def 进度条明显没满(资源字典: dict, 类型: str, 低于: float = 0.90) -> bool:
    """rc307：数字说满、进度条说没满时信进度条。

    12/19 06:19 夜世界金币 1 192 000 读成 1 920 000，超过 150 万的上限，被当成两边都满，
    3 小时不去；那一帧进度条是 77%。满仓时进度条实测读 0.98。
    """
    占比 = 资源字典.get(f"{类型}进度条占比") if isinstance(资源字典, dict) else None
    return isinstance(占比, (int, float)) and not isinstance(占比, bool) and 0.02 < float(占比) < 低于


def 夜世界资源满仓状态(
    资源字典: dict,
    历史峰值: dict | None = None,
    等级=None,
    阈值比例: int = 98,
) -> dict:
    """评估夜世界金币/圣水单边与双边满仓状态（OCR 失败或越界一律 fail-closed）。"""
    默认结果 = {
        "参考上限": {},
        "金币满仓": False,
        "圣水满仓": False,
        "任一满仓": False,
        "双满仓": False,
        "命中说明": [],
    }
    if not isinstance(资源字典, dict) or 资源字典.get("识别成功") is False:
        return 默认结果
    当前金币 = _安全解析正整数(资源字典.get("金币", 0))
    当前圣水 = _安全解析正整数(资源字典.get("圣水", 0))
    if (
        当前金币 <= 0
        or 当前圣水 <= 0
        or 当前金币 > 夜世界单项资源合理上限
        or 当前圣水 > 夜世界单项资源合理上限
    ):
        return 默认结果
    try:
        比例 = max(80, min(100, int(阈值比例)))
    except (TypeError, ValueError):
        比例 = 98

    参考上限 = 推断夜世界储存参考上限(资源字典, 历史峰值=历史峰值, 等级=等级)
    # 优先融合本号夜世界按货币独立校准出的储罐峰值（支持夜世界金库与圣水瓶等级不同及不同建筑大师大本）
    自带上限 = 资源字典.get("储罐参考上限")
    if isinstance(自带上限, dict):
        参考上限 = dict(参考上限)
        for 类型 in ("金币", "圣水"):
            值 = _安全解析正整数(自带上限.get(类型, 0))
            if 0 < 值 <= 夜世界单项资源合理上限:
                参考上限[类型] = 值
    满仓标记 = {"金币": False, "圣水": False}
    命中说明: list[str] = []
    视觉门槛 = max(0.80, (比例 - 3) / 100.0)
    for 类型, 当前值 in (("金币", 当前金币), ("圣水", 当前圣水)):
        上限 = int(参考上限.get(类型, 0) or 0)
        原始占比 = 资源字典.get(f"{类型}进度条占比")
        视觉满 = (
            isinstance(原始占比, (int, float))
            and not isinstance(原始占比, bool)
            and float(原始占比) >= 视觉门槛
        )
        if 上限 > 0:
            接近上限 = _资源接近已知上限(
                当前值, 类型, 候选上限=(上限,), 最低绝对容差=500
            )
            触发线 = int(上限 * (比例 / 100.0))
            达到比例 = 当前值 >= 触发线
            if 进度条明显没满(资源字典, 类型):
                接近上限 = 达到比例 = False
            if 接近上限 or 达到比例 or 视觉满:
                满仓标记[类型] = True
                命中说明.append(f"夜世界{类型} {当前值:,}/{上限:,} ({当前值 / 上限:.0%}，{比例}%线={触发线:,})")
        elif 视觉满:
            满仓标记[类型] = True
            命中说明.append(f"夜世界{类型}进度条 {float(原始占比):.0%}（余额 {当前值:,}）")

    双满仓 = bool(
        (满仓标记["金币"] and 满仓标记["圣水"])
        or 是否夜世界资源打满(
            资源字典, 模式="夜世界", 等级=等级, 历史峰值=历史峰值
        )
    )
    if 双满仓 and not (满仓标记["金币"] and 满仓标记["圣水"]):
        满仓标记["金币"] = True
        满仓标记["圣水"] = True
    return {
        "参考上限": 参考上限,
        "金币满仓": 满仓标记["金币"],
        "圣水满仓": 满仓标记["圣水"],
        "任一满仓": bool(满仓标记["金币"] or 满仓标记["圣水"]),
        "双满仓": 双满仓,
        "命中说明": 命中说明,
    }


def 是否夜世界资源打满(
    资源字典: dict, 模式: str = "夜世界", 等级=None, 历史峰值: dict | None = None
) -> bool:
    """根据 Builder Base 模式、可选大厅等级和历史峰值判断金币、圣水是否双满仓。

    未提供大厅等级时，保留旧版主世界容量识别，并兼容各个已确认的
    Builder Hall 满级总容量；提供历史峰值时，排除低于历史已确认容量
    的较低档位，避免高本账号在路过中间档位时误判满仓；明确大厅等级时，
    只认该等级的总容量。
    """
    if not isinstance(资源字典, dict) or 资源字典.get("识别成功") is False:
        return False
    if str(模式 or "").strip().casefold() not in {
        "夜世界", "建筑大师", "builder base", "builder_base", "bb"
    }:
        return False

    当前金币 = _安全解析正整数(资源字典.get("金币", 0))
    当前圣水 = _安全解析正整数(资源字典.get("圣水", 0))
    if 当前金币 <= 0 or 当前圣水 <= 0:
        return False
    if 进度条明显没满(资源字典, "金币") or 进度条明显没满(资源字典, "圣水"):
        return False

    历史金币, 历史圣水 = _有效夜世界历史峰值(历史峰值)
    最高历史 = max(历史金币, 历史圣水)
    if 等级 is None and 历史峰值 is not None and (
        当前金币 > 夜世界单项资源合理上限 or 当前圣水 > 夜世界单项资源合理上限
    ):
        return False

    if 等级 is None:
        if (
            最高历史 == 0
            and _资源接近已知上限(当前金币, "金币")
            and _资源接近已知上限(当前圣水, "圣水")
        ):
            return True
        候选容量 = tuple(_夜世界大厅资源上限.values())
        if 最高历史 > 0:
            候选容量 = tuple(
                容量
                for 容量 in 候选容量
                if 最高历史 <= 容量 + max(500, int(round(容量 * 0.005)))
            )
            if not 候选容量:
                return False
    else:
        容量 = _解析夜世界大厅容量(等级)
        if 容量 is None:
            return False
        候选容量 = (容量,)

    return any(
        _资源接近已知上限(
            当前金币, "金币", 候选上限=(容量,),
            最低绝对容差=500,
        )
        and _资源接近已知上限(
            当前圣水, "圣水", 候选上限=(容量,),
            最低绝对容差=500,
        )
        for 容量 in 候选容量
    )

def _资源行白色数字范围(img, 搜索左, 搜索右, 留白=6):
    """在资源行里找最右侧一串白色数字的横向范围；找不到返回 None。

    资源数字是白色描边字，按列统计“高亮低饱和”像素，从最右侧一列
    数字向左合并间隔不超过 10px 的列段（千分位空格约 5~7px）。
    遮罩变暗、弹窗覆盖等情况下数字不够白时返回 None，调用方沿用固定
    比例裁剪。
    """
    try:
        高, 宽 = img.shape[:2]
        搜索左 = max(0, int(搜索左))
        搜索右 = min(宽, int(搜索右))
        if 搜索右 - 搜索左 < 30:
            return None
        hsv = cv2.cvtColor(img[:, 搜索左:搜索右], cv2.COLOR_BGR2HSV)
        白 = (hsv[:, :, 2] >= 200) & (hsv[:, :, 1] <= 60)
        有字列 = 白.sum(axis=0) >= 2
        列段 = []
        起 = None
        for x, 有 in enumerate(有字列):
            if 有 and 起 is None:
                起 = x
            elif not 有 and 起 is not None:
                列段.append((起, x - 1))
                起 = None
        if 起 is not None:
            列段.append((起, len(有字列) - 1))
        if not 列段:
            return None
        左, 右 = 列段[-1]
        段数 = 1
        for 段左, 段右 in reversed(列段[:-1]):
            if 左 - 段右 - 1 > 10:
                break
            左 = 段左
            段数 += 1
        if 段数 < 3 or 右 - 左 + 1 < 25:
            return None
        # 左侧只留 1px：数字左边紧贴的船帆/条纹会被 OCR 读成额外的
        # “1”/“7”（实测留 4~6px 时读成 13 020 459）。右侧数字后是资源
        # 图标前的纯色条，留白更多以免切掉末位。
        return (
            max(0, 搜索左 + 左 - 1),
            min(宽, 搜索左 + 右 + 1 + 留白),
        )
    except Exception:
        记录当前异常()
        return None


def 估计资源数字位数(img):
    """按白色数字连通域 + 千分位分组估计资源数字位数；不可靠时返回 None。

    rc169 夜世界现场：CTC 识别模型会把相邻相同数字合并（3 644 819 →
    364819、1 777 970 → 177970），首读和轻量复读走同一预处理所以会一致地
    错，三次一致时甚至被写进状态。资源数字是白色描边字，每一位的白色
    内芯是独立连通域（相同数字之间也有描边隔开），按连通域计数不受 CTC
    合并影响。再按字间距分组（千分位空格明显更宽），要求“首组 1–3 位、
    其余每组恰好 3 位”，分组不符合时说明遮挡/噪声，返回 None 不做约束。
    """
    try:
        import numpy as np

        if img is None or getattr(img, "ndim", 0) != 3 or img.size == 0:
            return None
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        掩码 = ((hsv[:, :, 2] >= 200) & (hsv[:, :, 1] <= 70)).astype(np.uint8)
        数量, _, 统计, _ = cv2.connectedComponentsWithStats(掩码, connectivity=8)
        连通域 = [
            tuple(int(v) for v in 统计[序号][:5])
            for 序号 in range(1, 数量)
            if 统计[序号][4] >= 4
        ]
        if not 连通域:
            return None
        最高 = max(项[3] for 项 in 连通域)
        if 最高 < 9:
            return None
        高域 = [项 for 项 in 连通域 if 项[3] >= 0.85 * 最高 and 项[2] <= 最高 * 1.1]
        if not 高域:
            return None
        # 数字同在一条基线上：只保留顶边与多数数字对齐的连通域，排除
        # 数字下方/上方的图标、阴影碎块。
        顶边 = sorted(项[1] for 项 in 高域)
        中位顶边 = 顶边[len(顶边) // 2]
        数字域 = sorted(
            (项 for 项 in 高域 if abs(项[1] - 中位顶边) <= 3),
            key=lambda 项: 项[0],
        )
        if not 数字域:
            return None
        # 只取最右侧一串连续数字（左侧船帆/图标等零星白块不计）。
        分组阈值 = max(4, int(round(最高 * 0.30)))
        断开阈值 = 最高 * 1.5
        串 = [数字域[-1]]
        for 项 in reversed(数字域[:-1]):
            间距 = 串[0][0] - (项[0] + 项[2])
            if 间距 > 断开阈值:
                break
            串.insert(0, 项)
        分组 = [1]
        for 前, 后 in zip(串, 串[1:]):
            间距 = 后[0] - (前[0] + 前[2])
            if 间距 < 0:
                return None
            if 间距 >= 分组阈值:
                分组.append(1)
            else:
                分组[-1] += 1
        if not (1 <= 分组[0] <= 3) or any(组 != 3 for 组 in 分组[1:]):
            return None
        # 少于 4 位不做约束：小数值不涉及千分位合并，且弹窗遮罩变暗时
        # 只会剩下零星白块，宁可不校验也不能误拒正确读数。
        if sum(分组) < 4:
            return None
        return sum(分组)
    except Exception:
        记录当前异常()
        return None


def 合并相邻重复数字(数字: str) -> str:
    """模拟 CTC 合并：把相邻重复的数字压成一个（用于比对短读数）。"""
    结果 = []
    for 字符 in str(数字 or ""):
        if not 结果 or 结果[-1] != 字符:
            结果.append(字符)
    return "".join(结果)


def _裁剪资源数字区域(img, 裁到数字范围=False):
    """把资源行裁到数字区域（单行资源识别与位数估计共用同一裁剪）。"""
    高, 宽 = img.shape[:2]
    # 资源栏一行高度约 53px，但数字本身只有约 18px 高；直接把整行
    # 缩放会让识别模型把图标和背景一起当成文字。先裁掉上下空白和右侧
    # 资源图标，把数字放大到更接近模型训练尺寸。
    if 高 >= 35:
        # 资源栏三行的文字并不总位于每一行的上半部。当前 MuMu
        # 1280×720 映射到逻辑 800×600 后，圣水/黑油数字会贴近行底；
        # 旧的 12%~82% 裁剪会把“31 000 000”下半截切掉并读成 0。
        # 保留少量上下边界，仍由后续二值化和数字提取过滤图标噪声。
        上 = max(0, int(round(高 * 0.05)))
        下 = min(高, int(round(高 * 0.95)))
        img = img[上:下, :]
    if 宽 >= 180:
        # 旧的 82% 右边界会切掉最右一位：夜世界现场数字 3 020 459
        # 被裁成半个 9，OCR 因而读成 3 020 455。将边界移到数字末端之外，
        # 同时仍留在资源图标左侧，避免把图标噪声带进识别区域。
        左界 = int(round(宽 * 0.28))
        右界 = int(round(宽 * 0.86))
        # 夜世界资源条半透明，28% 左边界会带进数字左侧的船/地图亮块：
        # rc160 15:16 现场把 3 020 459 读成 “020 459”（首位丢失，int
        # 再吞掉前导 0 → 20459），船旁样本则多读出一位 “7”。能找到
        # 白色数字串时，裁到数字串左右各留几像素，图标/背景都不进 OCR。
        数字范围 = (
            _资源行白色数字范围(img, int(round(宽 * 0.20)), 右界)
            if 裁到数字范围 else None
        )
        if 数字范围 is not None:
            左界, 右界 = 数字范围
        img = img[:, 左界:右界]
    return img


def 估计资源行位数(img, 裁到数字范围=False):
    """对一整行资源图按 单行资源识别 的同一裁剪估计位数；不可靠返回 None。"""
    try:
        return 估计资源数字位数(_裁剪资源数字区域(img, 裁到数字范围))
    except Exception:
        记录当前异常()
        return None


def 单行资源识别(ocr引擎, img, 允许完整识别=False, 最大值=None, 裁到数字范围=False):
    """识别已裁剪好的单行资源数字。

    右上角资源图在调用前已经按行裁剪；再运行文字检测和方向分类会额外
    加载/执行两个 ONNX 模型，并在分页文件较小的设备上触发 bad allocation。
    这里直接交给文字识别模型，既更轻量也更符合输入形态。
    """
    img = _裁剪资源数字区域(img, 裁到数字范围)
    # 放大前按连通域估计期望位数：OCR 结果位数不符（CTC 合并相邻相同
    # 数字或多读噪声）时不采纳，返回 0 交给调用方保留上次可信值。
    期望位数 = 估计资源数字位数(img)
    img = cv2.resize(img, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)

    灰度 = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    二值图 = cv2.adaptiveThreshold(
        灰度,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        31,
        5
    )

    截断读数 = []

    def 拼接检测框数字(结果):
        """完整 OCR 可能把 “1 991 205” 拆成 “1991”“205” 两框；按 x 拼接。"""
        框 = []
        for 项 in 结果 or []:
            try:
                if len(项) >= 3:
                    左x = min(float(点[0]) for 点 in 项[0])
                    文本 = unicodedata.normalize("NFKC", str(项[1]))
                    数字 = "".join(字符 for 字符 in 文本.replace("O", "0").replace("o", "0") if 字符 in "0123456789")
                    if 数字:
                        框.append((左x, 数字))
            except (TypeError, ValueError, IndexError):
                continue
        if len(框) < 2:
            return ""
        return "".join(数字 for _, 数字 in sorted(框))

    def 提取候选数字(结果):
        if not 结果:
            return []
        # OCR 偶尔会把资源图标或阴影识别成额外的一项；取最长的数字
        # 串，而不是固定使用 result[0]，提高不同主题/分辨率下的稳定性。
        候选 = []
        for 项 in 结果:
            # 完整 OCR 返回 [坐标, 文字, 置信度]；轻量单行模式返回
            # [文字, 置信度]。两种格式都只提取真正的文字字段。
            if len(项) >= 3:
                原始文本 = 项[1]
            elif len(项) >= 2 and isinstance(项[0], str):
                原始文本 = 项[0]
            else:
                continue
            # OCR 可能返回全角/圈号数字；先做兼容性归一化，再只保留
            # ASCII 数字，避免 str.isdigit() 接受“①”却无法 int() 转换。
            清理文本 = unicodedata.normalize("NFKC", str(原始文本))
            # rc183：夜世界“6 350 000”轻量识别为“G350 0000”——首位 6 读成字母 G
            # 且末尾多一个 0，丢掉 G 后恰好仍是 7 位，被当成 3 500 000 写库。
            # G 归为 6 后位数不符被拒，转由完整 OCR（检测框拆分）读出正确值。
            清理文本 = 清理文本.replace('G', '6')
            清理文本 = 清理文本.replace('O', '0').replace('o', '0').replace(' ', '')
            数字 = ''.join(字符 for 字符 in 清理文本 if 字符 in "0123456789")
            if len(数字) > 1 and 数字.startswith("0"):
                # 真实资源数不会以 0 开头；“020459” 说明首位被漏读，
                # int() 会把它静默变成 20459。视为截断读数丢弃，交给
                # 备用二值图/完整识别；都失败时返回 0（不覆盖旧快照）。
                截断读数.append(数字)
                continue
            if 数字:
                候选.append(数字)
        return 候选

    位数不符读数 = []

    def 提取数字(结果, 只取合法=False):
        候选 = 提取候选数字(结果)
        if 只取合法 and 最大值 is not None:
            候选 = [数字 for 数字 in 候选 if int(数字) <= 最大值]
        if 期望位数 is not None:
            拼接 = 拼接检测框数字(结果)
            if 拼接 and not 拼接.startswith("0") and 拼接 not in 候选:
                候选.append(拼接)
            不符 = [数字 for 数字 in 候选 if len(数字) != 期望位数]
            位数不符读数.extend(不符)
            候选 = [数字 for 数字 in 候选 if len(数字) == 期望位数]
        return max(候选, key=len) if 候选 else ""

    def 安全OCR(输入图, **参数):
        """兼容 OCR 返回 ``(结果, 其他)``、结果列表和空结果。"""
        OCR返回 = ocr引擎(输入图, **参数)
        if isinstance(OCR返回, tuple):
            return OCR返回[0] if OCR返回 else []
        return OCR返回 or []

    # 彩色原图保留浅色数字的边缘；二值图作为不同主题下的备用输入。
    轻量数字 = ""
    for 输入图 in (img, 二值图):
        result = 安全OCR(输入图, use_det=False, use_cls=False)
        数字 = 提取数字(result, 只取合法=最大值 is not None)
        if len(数字) > len(轻量数字):
            轻量数字 = 数字
        if len(数字) >= 7 and not 允许完整识别:
            return int(数字)
        if 数字:
            # 彩色输入已经得到一个短数字时，不再无条件执行第二次
            # 轻量推理；调用方若认为它是截断值，会显式开启完整 OCR。
            break
        if 位数不符读数:
            # 彩色轻量读数因位数不符被拒（多为 CTC 合并）：直接走完整
            # OCR（彩色优先），不用二值图轻量读数兜底——实测二值图会把
            # “8”读成“3”且位数恰好对上。
            break

    # 仅在调用方确认轻量结果可能为 0/截断时启用检测模型。完整 OCR
    # 能处理“31 000 000”这类带空格的大数字，但不应在每一帧资源轮询中
    # 无条件执行，否则会放大 ONNX 内存峰值。
    if 允许完整识别 or (截断读数 and not 轻量数字) or (位数不符读数 and not 轻量数字):
        完整数字 = ""
        for 输入图 in (img, 二值图):
            result = 安全OCR(输入图, use_cls=False)
            数字 = 提取数字(result, 只取合法=最大值 is not None)
            if len(数字) > len(完整数字):
                完整数字 = 数字
            if 数字 and len(数字) >= 8:
                # 八位及以上已经覆盖当前主城常见的完整资源读数，
                # 不再读取备用二值图，避免把图标噪声拼到末尾。
                return int(数字)
        if len(完整数字) > len(轻量数字):
            轻量数字 = 完整数字
    if 截断读数 and not 允许完整识别:
        # 由截断读数触发的补读必须比截断串更长（补回了首位）；检测
        # 模型可能把 “3” 和 “020 459” 拆成两框，只剩 “3” 时不能采信。
        最长截断 = max(len(项) for 项 in 截断读数)
        if len(轻量数字) <= 最长截断:
            轻量数字 = ""
    if not 轻量数字:
        return 0
    if 最大值 is not None and int(轻量数字) > 最大值:
        return 0
    return int(轻量数字)


def OCR区域近似不变(当前, 上次, 最大像素差: int = 12, 平均差上限: float = 1.0) -> bool:
    """rc182 #2：相邻帧 OCR 区域是否可视为未变化（可复用上次读数）。

    只用平均差会把“数字只变了一位”（占 ROI 很小面积）误当成未变化，
    返回上一帧的旧读数；这里同时要求任一像素差都不超过 ``最大像素差``，
    数字笔画变化必然产生远超阈值的局部差，从而强制重新 OCR。
    """
    import numpy as _np

    if not isinstance(当前, _np.ndarray) or not isinstance(上次, _np.ndarray):
        return False
    if 当前.size == 0 or 当前.shape != 上次.shape or 当前.dtype != 上次.dtype:
        return False
    差 = _np.abs(当前.astype(_np.int16) - 上次.astype(_np.int16))
    return int(差.max()) <= int(最大像素差) and float(差.mean()) < float(平均差上限)

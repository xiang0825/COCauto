"""隔几小时一次：用游戏自带的“以 JSON 格式导出村庄数据”更新账号档案（仅 Mac）。

2026-12-12 实机流程：点左上角头像 → 设置 → 更多设置 → 往下滑到“数据导出” →
点“以JSON格式导出村庄数据”那一行的“复制”→ BlueStacks 把内容同步到 Mac 剪贴板。

这几页里有“删除账号”“退出（部落）”和账号令牌，所以：每一步都先读到本页标题才点；
“复制”必须和“JSON…导出”在同一行；滑动只在列表左侧空白处。对不上就关掉，不影响进攻。
剪贴板原来的文字用完会放回去。
"""
from __future__ import annotations

import subprocess
import sys
import time

from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _关掉窗口, _截图, _是主世界主页, _读文字
from 模块 import 账号档案

任务键 = "account_archive"
头像 = (42, 71)
标签栏区域 = (85, 25, 725, 80)
内容区域 = (85, 80, 717, 575)
列表区域 = (160, 120, 652, 532)
右上关闭区域 = (684, 30, 714, 66)
滑动起点, 滑动终点 = (350, 467), (350, 150)
最多滑动次数 = 8
成功间隔秒, 失败间隔秒 = 6 * 3600, 4 * 3600      # 一次约 20 秒
等剪贴板秒 = 6.0


def 读剪贴板() -> str:
    return subprocess.run(["pbpaste"], capture_output=True, timeout=5).stdout.decode("utf-8", "replace")


def 写剪贴板(文本: str) -> None:
    subprocess.run(["pbcopy"], input=文本.encode("utf-8"), timeout=5)


def 找文字(文字们, *关键词):
    """返回含全部关键词的第一条文字的中心；找不到返回 None。"""
    return next((点 for 文, 点 in 文字们 if all(词 in 文 for 词 in 关键词)), None)


def 找复制按钮(文字们):
    """“JSON…导出”那一行最右边的“复制”；同一行出现别的按钮文字就不点。"""
    行 = 找文字(文字们, "json", "导出")
    if 行 is None:
        return None
    右侧 = [(文, 点) for 文, 点 in 文字们 if abs(点[1] - 行[1]) <= 18 and 点[0] >= 520]
    return 右侧[0][1] if [文 for 文, _ in 右侧] == ["复制"] else None


def _等新导出(开始时间: float) -> str | None:
    截止 = time.monotonic() + 等剪贴板秒
    while time.monotonic() < 截止:
        文本 = 读剪贴板()
        try:
            # 模拟器时钟可能和电脑差几分钟；只防止误用很久以前复制的旧数据。
            if 账号档案.解析(文本).时间 >= 开始时间 - 900:
                return 文本
        except 账号档案.导出格式错误:
            pass
        time.sleep(0.4)
    return None


def _关闭(上下文) -> None:
    图像 = _截图(上下文)
    if not _是主世界主页(上下文, 图像):
        _关掉窗口(上下文, 图像, 右上关闭区域)


def _导出(上下文) -> 账号档案.档案 | None:
    def 点(位置, 等待=1300):
        上下文.点击已确认安全按钮(int(位置[0]), int(位置[1]))
        上下文.脚本延时(等待)

    点(头像)
    设置标签 = 找文字(_读文字(上下文, _截图(上下文), 标签栏区域), "设置")
    if 设置标签 is None:
        上下文.置脚本状态("账号档案：没读到“设置”标签，跳过")
        return None
    点(设置标签)
    更多 = 找文字(_读文字(上下文, _截图(上下文), 内容区域), "更多设置")
    if 更多 is None:
        上下文.置脚本状态("账号档案：没读到“更多设置”，跳过")
        return None
    点(更多)
    for _ in range(最多滑动次数):
        文字们 = _读文字(上下文, _截图(上下文), 列表区域)
        复制 = 找复制按钮(文字们)
        if 复制 is not None:
            break
        上下文.鼠标._设备.滑动(滑动起点, 滑动终点, 900)
        上下文.脚本延时(1200)
    else:
        上下文.置脚本状态("账号档案：没找到“以JSON格式导出村庄数据”，跳过")
        return None
    原剪贴板, 开始 = 读剪贴板(), time.time()
    try:
        点(复制, 600)
        文本 = _等新导出(开始)
    finally:
        if 原剪贴板:
            写剪贴板(原剪贴板)
    if 文本 is None:
        上下文.置脚本状态("账号档案：点了复制，但电脑剪贴板没收到数据（BlueStacks 剪贴板共享可能关了）")
        return None
    return 账号档案.保存(文本)


def 尝试更新账号档案(上下文) -> bool:
    """到时间就更新一次；返回是否更新成功。任何失败都只记日志。"""
    if sys.platform != "darwin":
        return False
    try:
        记录 = 日常公共.读取任务记录(上下文.数据库, 任务键)
        if 日常公共.冷却剩余秒(记录) > 0 or not _是主世界主页(上下文, _截图(上下文)):
            return False
    except Exception as 异常:
        上下文.置脚本状态(f"账号档案：无法确认主页，这次不更新：{异常}")
        return False
    档 = None
    try:
        上下文.置脚本状态("更新账号档案：读取大本营、建筑、兵种等级")
        档 = _导出(上下文)
    except Exception as 异常:
        上下文.置脚本状态(f"账号档案更新出错，跳过并继续：{异常}")
    finally:
        try:
            _关闭(上下文)
        except Exception:
            pass
        日常公共.写入任务记录(上下文.数据库, 任务键, {
            "下次检查时间": time.time() + (成功间隔秒 if 档 else 失败间隔秒),
        })
    if 档 is None:
        return False
    上下文.置脚本状态(f"账号档案已更新：{档.大本营} 本，" + ("；".join(账号档案.空闲提醒(档)) or "没有空闲项"))
    return True

"""夜世界进攻关键步骤失败时保存现场帧，便于以后做回放样本。

只读当前截图并写入 ``数据集/待命现场/night_*.png``；不发送任何游戏输入，
达到上限后不再新增，也绝不删除已有截图。任何异常都只记日志，不影响
调用方的失败处理。
"""

from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import os
import re
import time
from pathlib import Path
from typing import Optional

夜世界现场截图上限 = 50
待命现场目录上限 = 100
夜世界现场JPEG质量 = 90
默认容量上限MB = 150.0
_支持后缀 = frozenset({".png", ".jpg", ".jpeg"})


def _清理文件名片段(文本: str) -> str:
    片段 = re.sub(r"[\\/:*?\"<>|\s]+", "_", str(文本 or "未知")).strip("_")
    return 片段[:40] or "未知"


def 保存夜世界现场截图(
    上下文,
    步骤: str,
    屏幕图像=None,
    *,
    截图目录=None,
    最大留图数: int = 夜世界现场截图上限,
    容量上限MB: float | None = None,
) -> Optional[Path]:
    """保存当前帧到 night_<步骤>_<时间>.jpg，受张数与目录总容量上限约束，满额停写绝不删旧图。"""
    try:
        if getattr(上下文, "_内存保护已触发", False):
            return None
        if 屏幕图像 is None:
            取图 = getattr(getattr(上下文, "op", None), "获取屏幕图像cv", None)
            if callable(取图):
                try:
                    try:
                        屏幕图像 = 取图(0, 0, 800, 600, 强制刷新=True)
                    except TypeError:
                        屏幕图像 = 取图(0, 0, 800, 600)
                except Exception:
                    记录当前异常()
                    屏幕图像 = None
        if 屏幕图像 is None:
            屏幕图像 = getattr(上下文, "_点击识别截图", None)
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None

        from 模块.异常留证 import 是近几天的, 检查目录容量是否超限, 累加目录字节缓存
        from 工具包.运行路径 import 解析数据子路径

        目录 = 截图目录 or getattr(上下文, "_夜世界现场截图目录", None)
        目标目录 = Path(目录) if 目录 else 解析数据子路径("数据集", "待命现场")
        目标目录.mkdir(parents=True, exist_ok=True)
        上限 = max(1, int(最大留图数))
        if 容量上限MB is None:
            有效容量上限MB = float(getattr(上下文, "待命现场容量上限MB", 默认容量上限MB))
        else:
            有效容量上限MB = float(容量上限MB)
        if 有效容量上限MB > 0:
            已提示集合 = getattr(上下文, "_已提示待命容量上限目录", None)
            if not isinstance(已提示集合, set):
                已提示集合 = set()
                try:
                    上下文._已提示待命容量上限目录 = 已提示集合
                except Exception:
                    记录当前异常()
            容量超限, 目录总字节 = 检查目录容量是否超限(
                目标目录, 有效容量上限MB, 已提示目录集合=已提示集合
            )
            if 容量超限:
                目录键 = os.path.normcase(os.path.abspath(str(目标目录)))
                if 目录键 not in 已提示集合:
                    已提示集合.add(目录键)
                    当前MB = 目录总字节 / (1024.0 * 1024.0)
                    _记录(
                        上下文,
                        f"待命现场目录总容量已达上限（当前 {当前MB:.1f} MB / 上限 {有效容量上限MB:.1f} MB），"
                        "已停止写入新截图且未删除任何旧图，如需清理请由主人手动处理或批准",
                    )
                return None

        全部图片 = [
            项
            for 项 in 目标目录.iterdir()
            if 项.is_file() and 项.suffix.lower() in _支持后缀 and 是近几天的(项)
        ]
        夜世界图片数 = sum(1 for 项 in 全部图片 if 项.name.startswith("night_"))
        if 夜世界图片数 >= 上限 or len(全部图片) >= 待命现场目录上限:
            _记录(上下文, f"待命现场截图已达上限（单类{上限}/目录{待命现场目录上限}张），本次不再保存（不会自动删除旧图）")
            return None

        import cv2

        编码成功, 数据 = cv2.imencode(
            ".jpg", 屏幕图像, [int(cv2.IMWRITE_JPEG_QUALITY), 夜世界现场JPEG质量]
        )
        if not 编码成功:
            return None
        时间戳 = time.strftime("%Y%m%d_%H%M%S")
        毫秒 = int((time.time() % 1) * 1000)
        路径 = 目标目录 / f"night_{_清理文件名片段(步骤)}_{时间戳}_{毫秒:03d}.jpg"
        图片字节 = 数据.tobytes()
        路径.write_bytes(图片字节)
        累加目录字节缓存(目标目录, len(图片字节))
        _记录(上下文, f"夜世界{步骤}失败，已保存现场截图：{路径}")
        return 路径
    except Exception as 异常:
        _记录(上下文, f"夜世界现场截图保存失败（不影响后续处理）：{异常}")
        return None


def _记录(上下文, 文本: str) -> None:
    置状态 = getattr(上下文, "置脚本状态", None)
    if callable(置状态):
        try:
            置状态(文本)
        except Exception:
            记录当前异常()

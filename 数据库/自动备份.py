"""数据库每天自动备份；打开前先检查，坏了就换回最近一份好的。

12/23 破坏性测试：任务系统.db 坏掉（断电、磁盘写满、写到一半被杀）时程序直接起不来，设置和账号记录全没，
目录里也没有自动备份。现在每天留一份（最多 3 份，在 数据库/备份/），启动时先体检：
库坏了 → 坏的改名留着 → 换回最近一份好的备份；没有备份就把还读得出来的表抄到新库。
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

from 工具包.异常记录 import 记录当前异常

留几份 = 3
多久一份 = 20 * 3600.0
前缀 = "自动_"
要紧的表 = ("机器人设置", "系统配置", "运行时状态")


def _目录(库路径: Path) -> Path:
    return 库路径.parent / "备份"


def 备份们(库路径) -> list[Path]:
    """自动备份，新的在前。"""
    try:
        return sorted(_目录(Path(库路径)).glob(f"{前缀}*.db"), key=lambda 件: 件.name, reverse=True)
    except OSError:
        return []


def 是好的(路径, *, 拿不准=True) -> bool:
    """结构完整、设置也读得出来。锁着、暂时打不开这类拿不准的按 ``拿不准`` 算，免得把好库换掉。"""
    import json

    try:
        连接 = sqlite3.connect(Path(路径).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    except (sqlite3.Error, ValueError):
        return 拿不准
    try:
        if 连接.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
            return False
        if 连接.execute("SELECT 1 FROM sqlite_master WHERE name='机器人设置'").fetchone():
            行 = 连接.execute("SELECT 设置JSON FROM 机器人设置 LIMIT 1").fetchone()
            return 行 is None or isinstance(json.loads(行[0]), dict)
        return True
    except sqlite3.OperationalError:
        return 拿不准
    except (sqlite3.Error, ValueError, TypeError):
        return False
    finally:
        连接.close()


def 备份一次(库路径, 现在: float | None = None, 记录=print) -> Path | None:
    """距上一份够久才备份；先写临时文件再换名，多的旧备份删掉（只删自己建的 自动_*.db）。"""
    库路径 = Path(库路径)
    现在 = time.time() if 现在 is None else float(现在)
    try:
        if not 库路径.is_file():
            return None
        旧 = 备份们(库路径)
        if 旧 and 0 <= 现在 - 旧[0].stat().st_mtime < 多久一份:
            return None
        目录 = _目录(库路径)
        目录.mkdir(parents=True, exist_ok=True)
        目标 = 目录 / f"{前缀}{time.strftime('%Y%m%d_%H%M%S', time.localtime(现在))}.db"
        临时 = 目标.with_suffix(".tmp")
        临时.unlink(missing_ok=True)
        try:
            源 = sqlite3.connect(库路径.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
            try:
                写 = sqlite3.connect(临时)
                try:
                    源.backup(写)
                finally:
                    写.close()
            finally:
                源.close()
            if not 是好的(临时, 拿不准=False):
                return None
            os.replace(临时, 目标)
        finally:
            for 件 in (临时, Path(f"{临时}-wal"), Path(f"{临时}-shm"), Path(f"{临时}-journal")):
                件.unlink(missing_ok=True)
        for 件 in 备份们(库路径)[留几份:]:
            件.unlink(missing_ok=True)
        return 目标
    except (OSError, sqlite3.Error) as 异常:
        记录(f"数据库自动备份没成功，不影响运行：{异常}")
        return None


def _是设置(行) -> bool:
    import json

    for 值 in 行:
        try:
            if isinstance(json.loads(值), dict):
                return True
        except (TypeError, ValueError):
            continue
    return False


def _抄出来(坏库: Path, 新库: Path) -> int:
    """没有备份时，把要紧的表里还读得出来的行抄到新库；返回抄了几行。"""
    几行 = 0
    源 = sqlite3.connect(坏库.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    写 = sqlite3.connect(新库)
    try:
        for 表 in 要紧的表:
            try:
                建 = 源.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (表,)).fetchone()
                if not 建:
                    continue
                写.execute(建[0])
                for 行 in 源.execute(f'SELECT * FROM "{表}"'):
                    if 表 == "机器人设置" and not _是设置(行):
                        continue
                    写.execute(f'INSERT OR IGNORE INTO "{表}" VALUES ({",".join("?" * len(行))})', 行)
                    几行 += 1
            except sqlite3.Error:
                continue
        写.commit()
    finally:
        写.close()
        源.close()
    return 几行


def 打开前体检(库路径, 记录=print) -> str:
    """返回做了什么：「」没事、「换回备份」、「抄出设置」、「重新开始」。绝不抛异常。"""
    库路径 = Path(库路径)
    try:
        if not 库路径.is_file() or 是好的(库路径):
            return ""
        时间 = time.strftime("%Y%m%d_%H%M%S")
        坏的 = 库路径.with_name(f"{库路径.name}.坏_{时间}")
        for 尾 in ("", "-wal", "-shm"):
            件 = Path(f"{库路径}{尾}")
            if 件.exists():
                os.replace(件, f"{坏的}{尾}")
        for 件 in 备份们(库路径):
            if 是好的(件, 拿不准=False):
                临时 = 库路径.with_name(库路径.name + ".恢复中")
                临时.write_bytes(件.read_bytes())
                os.replace(临时, 库路径)
                记录(f"数据库坏了，已换回 {件.name} 的备份；坏的那份留着没删：{坏的.name}")
                return "换回备份"
        临时 = 库路径.with_name(库路径.name + ".恢复中")
        临时.unlink(missing_ok=True)
        try:
            几行 = _抄出来(坏的, 临时)
        except sqlite3.Error:
            几行 = 0
        if 几行 and 是好的(临时, 拿不准=False):
            os.replace(临时, 库路径)
            记录(f"数据库坏了又没有备份，从里面抄出了 {几行} 行设置和记录；坏的那份留着：{坏的.name}")
            return "抄出设置"
        临时.unlink(missing_ok=True)
        记录(f"数据库坏了，读不出东西也没有备份，用默认设置重新开始；坏的那份留着：{坏的.name}")
        return "重新开始"
    except OSError as 异常:
        记录当前异常()
        记录(f"数据库体检没做成：{异常}")
        return ""

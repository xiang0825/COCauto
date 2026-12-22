"""把战斗档案里每几秒一张的截图整理成可以放的「回放」。

图里有对手的名字，只在本机看，不上传、不进仓库。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from 应用.总览数据 import _抢到, 最漂亮一场, 读取战斗
from 数据库.今日统计 import 大数

_去头 = ("英雄_", "兵种_", "法术_")


@dataclass(frozen=True)
class 帧:
    秒: int
    文件: Path


@dataclass(frozen=True)
class 一场回放:
    时间: int
    星数: int
    摧毁率: int
    抢到: int
    阵容: str
    丢星: str
    帧们: tuple[帧, ...]
    投放: tuple[tuple[float, str], ...] = ()

    @property
    def 封面(self) -> Path:
        """打得正热闹的一张：最后一张是结算页，被压暗了。"""
        return self.帧们[int((len(self.帧们) - 1) * 0.55)].文件

    @property
    def 抢到文字(self) -> str:
        """档案记的是对手身上能抢多少，打满 100% 才算全抢到。"""
        return f"{'抢到' if self.摧毁率 >= 100 else '可抢'} {大数(self.抢到)}" if self.抢到 else ""

    @property
    def 总秒(self) -> int:
        return self.帧们[-1].秒

    def 旁白(self, 序: int) -> str:
        """上一张到这一张之间放下了什么。"""
        到 = self.帧们[序].秒
        从 = self.帧们[序 - 1].秒 if 序 else -1
        名们 = list(dict.fromkeys(名 for 秒, 名 in self.投放 if 从 < 秒 <= 到))
        return "放下 " + "、".join(名们) if 名们 else ""


def _名字(原: str) -> str:
    for 头 in _去头:
        if 原.startswith(头):
            return 原[len(头):] + ("法术" if 头 == "法术_" and not 原.endswith("法术") else "")
    return "攻城器械" if "攻城" in 原 else 原


def _投放表(项: dict) -> tuple[tuple[float, str], ...]:
    表 = []
    for 名, 段 in (项.get("投放") or {}).items():
        try:
            表.append((float(段[0]), _名字(str(名))))
        except (TypeError, ValueError, IndexError):
            continue
    return tuple(sorted(表))


def _一场(项: dict, 目录: Path) -> 一场回放 | None:
    帧们 = []
    for 文件 in 目录.glob("*.jpg"):
        if 文件.stem.isdigit():
            帧们.append(帧(int(文件.stem), 文件))
    if len(帧们) < 3:
        return None
    return 一场回放(
        int(项.get("时间") or 0), int(项.get("星数") or 0), int(float(项.get("摧毁率") or 0)), _抢到(项),
        str(项.get("阵容") or ""), str(项.get("丢星") or ""), tuple(sorted(帧们, key=lambda 张: 张.秒)), _投放表(项),
    )


def 过程目录() -> Path | None:
    from 任务流程.主世界打鱼 import 战斗档案

    目录 = 战斗档案.档案目录()
    return 目录 / 战斗档案.过程目录名 if 目录 else None


def 列出(战斗: list[dict] | None = None, 根: Path | None = None) -> list[一场回放]:
    """还留着截图的场次，新的在前。"""
    根 = 根 or 过程目录()
    if 根 is None or not 根.is_dir():
        return []
    有图 = {项.name for 项 in 根.iterdir() if 项.is_dir()}
    结果 = []
    for 项 in reversed(读取战斗() if 战斗 is None else 战斗):
        名 = str(int(项.get("时间") or 0))
        if 名 in 有图:
            有图.discard(名)
            场 = _一场(项, 根 / 名)
            if 场 is not None:
                结果.append(场)
    return 结果


def 找一场(项: dict | None, 根: Path | None = None) -> 一场回放 | None:
    根 = 根 or 过程目录()
    if 项 is None or 根 is None:
        return None
    目录 = 根 / str(int(项.get("时间") or 0))
    return _一场(项, 目录) if 目录.is_dir() else None


def 占用(根: Path | None = None) -> tuple[int, int]:
    """（几场, 多少字节）。"""
    根 = 根 or 过程目录()
    if 根 is None or not 根.is_dir():
        return 0, 0
    场们 = [项 for 项 in 根.iterdir() if 项.is_dir()]
    大小 = 0
    for 场 in 场们:
        for 文件 in 场.glob("*.jpg"):
            try:
                大小 += 文件.stat().st_size
            except OSError:
                continue            # 刚好被新的一场挤掉
    return len(场们), 大小


def 清空(根: Path | None = None) -> int:
    """删掉全部回放截图，战绩数字不动；返回删了几场。"""
    import shutil

    根 = 根 or 过程目录()
    if 根 is None or not 根.is_dir() or 根.is_symlink():
        return 0
    场们 = [项 for 项 in 根.iterdir() if 项.is_dir() and not 项.is_symlink() and 项.name.isdigit()]
    for 场 in 场们:
        shutil.rmtree(场, ignore_errors=True)
    return len(场们)


__all__ = ["一场回放", "帧", "列出", "找一场", "最漂亮一场", "过程目录", "占用", "清空"]

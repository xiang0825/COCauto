"""挂机时程序自己崩了，自动重新打开接着挂（macOS）。

主程序旁边放一个只会睡觉的 /bin/sh：主程序没了以后，三样都满足才重开：
1. 当时正在挂机（``挂机中.标记`` 还在；正常退出、停止挂机都会删掉它）；
2. 系统刚留下这个程序的崩溃报告，或者内存不够杀程序的记录（JetsamEvent）。
   用户强制退出、结束进程两样都没有，所以不会硬把它拉起来；
3. 最近一小时重开不到 3 次，免得一开就崩、没完没了。

12/20 22:23 崩过一次：系统读屏接口问界面控件时在系统库里崩的，自己的代码防不住。
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from 工具包.异常记录 import 记录当前异常

标记名, 记录名 = "挂机中.标记", "崩溃重开.txt"
重开参数 = "--崩溃后重开"
一小时最多 = 3
报告目录们 = (Path.home() / "Library/Logs/DiagnosticReports", Path("/Library/Logs/DiagnosticReports"))

# $1 进程号  $2 标记文件  $3 重开记录  $4 崩溃报告目录  $5 程序名  $6 一小时最多几次  $7 等报告几秒  $8 多久看一次
# $9 系统的报告目录  其余=重开命令
脚本 = r'''
p=$1; m=$2; r=$3; d=$4; n=$5; k=$6; w=$7; g=$8; j=$9; shift 9
while kill -0 "$p" 2>/dev/null; do sleep "$g"; done
[ -f "$m" ] || exit 0
[ "$(cat "$m" 2>/dev/null)" = "$p" ] || exit 0
i=0; f=
while [ "$i" -lt "$w" ]; do
  f=$(find "$d" "$j" -maxdepth 1 \( -name "$n-*.ips" -o -name "JetsamEvent-*.ips" \) -mmin -3 2>/dev/null | head -1)
  [ -n "$f" ] && break
  i=$((i+1)); sleep 1
done
[ -n "$f" ] || exit 0
now=$(date +%s); c=0
if [ -f "$r" ]; then
  while read -r t _; do [ "$t" -gt "$((now-3600))" ] 2>/dev/null && c=$((c+1)); done < "$r"
fi
[ "$c" -lt "$k" ] || exit 0
echo "$now $(basename "$f")" >> "$r"
rm -f "$m"
exec "$@"
'''


class 崩溃看护:
    def __init__(self, 目录: Path, 重开命令: list[str], 报告目录: Path, 程序名: str, 进程号: int | None = None, 等报告秒: int = 90,
                 看隔秒: float = 3, 系统报告目录: Path | None = None):
        self.标记, self.记录 = Path(目录) / 标记名, Path(目录) / 记录名
        self.重开命令, self.报告目录, self.程序名 = 重开命令, 报告目录, 程序名
        self.进程号, self.等报告秒, self.看隔秒 = 进程号 or os.getpid(), 等报告秒, 看隔秒
        self.系统报告目录 = 系统报告目录 or 报告目录
        self.进程 = None
        self._挂着 = None

    def 启动(self) -> None:
        self.标记.unlink(missing_ok=True)
        self.进程 = subprocess.Popen(
            ["/bin/sh", "-c", 脚本, "coc-watch", str(self.进程号), str(self.标记), str(self.记录), str(self.报告目录),
             self.程序名, str(一小时最多), str(self.等报告秒), str(self.看隔秒), str(self.系统报告目录), *self.重开命令],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def 更新(self, 正在挂机: bool) -> None:
        """界面每隔几秒报一次；状态没变不写盘。"""
        if 正在挂机 == self._挂着:
            return
        try:
            if 正在挂机:
                self.标记.write_text(str(self.进程号), encoding="ascii")
            else:
                self.标记.unlink(missing_ok=True)
            self._挂着 = 正在挂机
        except OSError:
            记录当前异常()

    def 收工(self) -> None:
        """正常退出：删标记，看护也不用留着。"""
        self.更新(False)
        if self.进程 is not None:
            self.进程.terminate()
            self.进程 = None


def 刚被系统关掉(程序名: str, 秒: float = 600.0, 目录们=None) -> bool:
    """最近几分钟内，这个程序崩过，或者系统因为内存不够杀过程序。"""
    线 = time.time() - 秒
    for 目录 in 目录们 or 报告目录们:
        try:
            if any(件.stat().st_mtime >= 线 for 名 in (f"{程序名}-*.ips", "JetsamEvent-*.ips") for 件 in Path(目录).glob(名)):
                return True
        except OSError:
            continue
    return False


def 模拟器在跑(程序名: str = "BlueStacks") -> bool:
    """查不出来当成在跑（不乱开）。"""
    try:
        return subprocess.run(["/usr/bin/pgrep", "-x", 程序名], capture_output=True, timeout=5, check=False).returncode != 1
    except (OSError, subprocess.SubprocessError):
        return True


def 干净环境() -> dict[str, str]:
    """叫别的程序时用。BlueStacks 也是 Qt 程序，``open`` 会把我们的 QT_*、DYLD_* 一起带过去，它找错插件一开就崩（12/23 实测）。"""
    return {键: 值 for 键, 值 in os.environ.items() if 键 in ("PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "SHELL")}


def 打开模拟器(程序名: str = "BlueStacks") -> bool:
    try:
        return subprocess.run(["/usr/bin/open", "-g", "-a", 程序名], capture_output=True, timeout=30, check=False,
                              env=干净环境()).returncode == 0
    except (OSError, subprocess.SubprocessError):
        记录当前异常()
        return False


def 建看护() -> 崩溃看护 | None:
    """只有打包好的 macOS 程序才看护；源码运行、测试、Windows 不管。"""
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    try:
        from 工具包.运行路径 import 获取macOS数据根目录

        执行 = Path(sys.executable).resolve()
        包 = next((上 for 上 in 执行.parents if 上.suffix == ".app"), None)
        if 包 is None:
            return None
        看护 = 崩溃看护(获取macOS数据根目录(创建=True),
                    ["/usr/bin/open", "-a", str(包), "--args", "--自动开始", 重开参数,
                     # 崩过以后系统可能先弹「要不要恢复窗口」，没人点就一直卡在那
                     "-ApplePersistenceIgnoreState", "YES"],
                    报告目录们[0], 执行.name, 系统报告目录=报告目录们[1])
        看护.启动()
        return 看护
    except Exception:
        记录当前异常()
        return None

"""本地 AI 持久化经验记忆库（在线少样本自进化 + 规则沉淀 + 标准 LoRA 微调集导出）。

为什么比在 16GB 笔记本上直接微调权重更实用：
1. **在线经验注入（Few-Shot RAG）**：每次 AI 决策与真实执行反馈（有效/无效/红线否决）都会落盘；
   下次同场景提问时自动带入最近最相关的成功与避坑经验，模型越用越懂你的账号，0 额外显存、0 卡顿。
2. **语义规则自沉淀**：AI 识别新版改名按钮并实测生效后，沉淀到本地映射表，后续 0.001 秒本地直配。
3. **标准微调数据集导出**：同步按 OpenAI ChatML ``{"messages": [...]}`` 格式沉淀高分样本，
   未来随时可拿去独显机用 MLX-LM / Unsloth / LLaMA-Factory 一键 LoRA 微调专属模型。
"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

from 模块 import 托管巡检日志
from 工具包.异常记录 import 记录当前异常

_锁 = threading.RLock()
最大保留条数 = 500
_认知手册缓存: dict[str, Any] | None = None
_已预灌注目录: set[str] = set()


def 基础认知手册路径() -> Path | None:
    """定位随包发布的 ``资源/AI/基础认知手册.json``（兼容源码运行与 PyInstaller 打包）。"""
    候选: list[Path] = []
    if getattr(sys, "frozen", False):
        程序目录 = Path(sys.executable).resolve().parent
        候选.extend([
            程序目录 / "资源" / "AI" / "基础认知手册.json",
            程序目录 / "_internal" / "资源" / "AI" / "基础认知手册.json",
            程序目录.parent / "Resources" / "资源" / "AI" / "基础认知手册.json",
        ])
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            候选.append(Path(meipass) / "资源" / "AI" / "基础认知手册.json")
    候选.append(Path(__file__).resolve().parents[1] / "资源" / "AI" / "基础认知手册.json")
    for 路径 in 候选:
        if 路径.is_file():
            return 路径
    return None


def 读取基础认知手册(*, 强制重载: bool = False) -> dict[str, Any]:
    """读取内置 CoC 游戏机制与脚本协作基础认知手册。"""
    global _认知手册缓存
    with _锁:
        if _认知手册缓存 is not None and not 强制重载:
            return _认知手册缓存
        路径 = 基础认知手册路径()
        if 路径 is None:
            _认知手册缓存 = {"版本": 0, "分场景认知手册": {}, "黄金种子经验": [], "默认沉淀语义规则": {}}
            return _认知手册缓存
        try:
            数据 = json.loads(路径.read_text(encoding="utf-8"))
            if isinstance(数据, dict):
                _认知手册缓存 = 数据
                return _认知手册缓存
        except Exception:
            记录当前异常()
        _认知手册缓存 = {"版本": 0, "分场景认知手册": {}, "黄金种子经验": [], "默认沉淀语义规则": {}}
        return _认知手册缓存


def 获取场景认知手册(场景: str) -> str:
    """返回指定场景的精简领域认知准则（用于直接注入本地 AI 提示词）。"""
    手册 = 读取基础认知手册().get("分场景认知手册")
    if not isinstance(手册, dict):
        return ""
    return str(手册.get(str(场景 or "").strip()) or "").strip()


def 重置预灌注缓存() -> None:
    with _锁:
        _已预灌注目录.clear()


def 确保已预灌注基础经验(
    根目录: str | Path | None = None,
    *,
    强制: bool = False,
) -> dict[str, int]:
    """幂等将内置黄金种子经验与默认安全语义规则预灌注到持久化经验库（绝不覆盖实战经验）。"""
    目录键 = str(托管巡检日志.巡检目录(根目录, 创建=True).resolve())
    with _锁:
        if not 强制 and 目录键 in _已预灌注目录:
            return {"新增经验": 0, "新增规则": 0}
        手册 = 读取基础认知手册()
        版本 = int(手册.get("版本") or 1)
        种子们 = 手册.get("黄金种子经验") or []
        默认规则 = 手册.get("默认沉淀语义规则") or {}
        新增经验 = 0
        新增规则 = 0

        try:
            路径 = 经验库路径(根目录, 创建=True)
            现有条目: list[dict[str, Any]] = []
            if 路径.exists():
                for 行 in 路径.read_text(encoding="utf-8", errors="ignore").splitlines():
                    行 = 行.strip()
                    if not 行:
                        continue
                    try:
                        项 = json.loads(行)
                    except Exception:
                        continue
                    if isinstance(项, dict):
                        现有条目.append(项)

            if 强制:
                # 强制刷新只替换旧版内置种子，100% 保留用户全部实战经验
                保留实战 = [x for x in 现有条目 if x.get("来源") != "内置种子"]
                已存在种子键: set[str] = set()
                目标条目 = 保留实战
                需要重写 = True
            else:
                已存在种子键 = {
                    str(x.get("种子ID") or f"{x.get('场景')}|{x.get('决策')}")
                    for x in 现有条目
                    if x.get("来源") == "内置种子"
                }
                目标条目 = list(现有条目)
                需要重写 = False

            现在 = time.time()
            时间文 = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(现在))
            for 序号, 种子 in enumerate(种子们, start=1):
                if not isinstance(种子, dict):
                    continue
                种子ID = f"v{版本}#{序号}"
                旧兼容键 = f"{种子.get('场景')}|{种子.get('决策')}"
                if 种子ID in 已存在种子键 or 旧兼容键 in 已存在种子键:
                    continue
                条目: dict[str, Any] = {
                    "ts": round(现在, 3),
                    "时间": 时间文,
                    "来源": "内置种子",
                    "种子版本": 版本,
                    "种子ID": 种子ID,
                    "场景": str(种子.get("场景") or "常规")[:30],
                    "输入": str(种子.get("输入") or "")[:240],
                    "决策": str(种子.get("决策") or "")[:120],
                    "理由": str(种子.get("理由") or "")[:120],
                    "反馈": str(种子.get("反馈") or "生效")[:30],
                    "模型": "内置基础认知库",
                }
                if isinstance(种子.get("sft"), dict) and 种子["sft"].get("user") and 种子["sft"].get("assistant"):
                    条目["sft"] = {
                        "system": str(种子["sft"].get("system") or "")[:300],
                        "user": str(种子["sft"].get("user") or "")[:800],
                        "assistant": str(种子["sft"].get("assistant") or "")[:400],
                    }
                目标条目.append(条目)
                已存在种子键.add(种子ID)
                新增经验 += 1
                需要重写 = True

            if 需要重写:
                临时 = 路径.with_suffix(".tmp")
                临时.write_text(
                    "\n".join(json.dumps(x, ensure_ascii=False) for x in 目标条目) + ("\n" if 目标条目 else ""),
                    encoding="utf-8",
                )
                临时.replace(路径)
        except Exception:
            记录当前异常()

        try:
            if isinstance(默认规则, dict) and 默认规则:
                规则路径 = 语义沉淀路径(根目录, 创建=True)
                数据: dict[str, list[str]] = {}
                if 规则路径.exists():
                    try:
                        旧 = json.loads(规则路径.read_text(encoding="utf-8"))
                        if isinstance(旧, dict):
                            数据 = {str(k): list(v) for k, v in 旧.items() if isinstance(v, list)}
                    except Exception:
                        数据 = {}
                变更 = False
                for 键, 词们 in 默认规则.items():
                    if not isinstance(词们, list):
                        continue
                    表 = 数据.setdefault(str(键)[:40], [])
                    for 词 in 词们:
                        规 = str(词 or "").replace(" ", "").strip()[:20]
                        if 规 and 规 not in 表:
                            表.append(规)
                            新增规则 += 1
                            变更 = True
                    数据[str(键)[:40]] = 表[-12:]
                if 变更:
                    临时 = 规则路径.with_suffix(".tmp")
                    临时.write_text(json.dumps(数据, ensure_ascii=False, indent=2), encoding="utf-8")
                    临时.replace(规则路径)
        except Exception:
            记录当前异常()

        _已预灌注目录.add(目录键)
        return {"新增经验": 新增经验, "新增规则": 新增规则}


def 经验库路径(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    return 托管巡检日志.巡检目录(根目录, 创建=创建) / "AI经验库.jsonl"


def 语义沉淀路径(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    return 托管巡检日志.巡检目录(根目录, 创建=创建) / "AI语义规则沉淀.json"


def 微调集默认路径(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    return 托管巡检日志.巡检目录(根目录, 创建=创建) / "AI微调训练集.jsonl"


def 记录用户偏好经验(
    偏好说明: str,
    *,
    场景: str = "宏观参谋",
    根目录: str | Path | None = None,
) -> dict[str, Any]:
    """把用户在软件内聊天框直接教给 AI 的偏好/规则写入当前账号经验库（下次决策立刻优先参考）。"""
    文 = str(偏好说明 or "").strip()[:120]
    return 记录AI经验(
        场景,
        f"用户要求：{文}",
        输入摘要="用户对话直接设定",
        理由=文,
        反馈="用户指定生效",
        模型="用户指导",
        根目录=根目录,
    )


def 记录AI经验(
    场景: str,
    决策: str,
    *,
    输入摘要: Any = "",
    理由: str = "",
    反馈: str = "已采纳",
    模型: str = "",
    原始问答: dict[str, str] | None = None,
    根目录: str | Path | None = None,
) -> dict[str, Any]:
    """追加一条 AI 决策与反馈记录到持久化经验库（不含玩家隐私标签）。"""
    现在 = time.time()
    条目 = {
        "ts": round(现在, 3),
        "时间": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(现在)),
        "场景": str(场景 or "常规")[:30],
        "输入": str(输入摘要 or "")[:240],
        "决策": str(决策 or "")[:120],
        "理由": str(理由 or "")[:120],
        "反馈": str(反馈 or "已采纳")[:30],
        "模型": str(模型 or "")[:60],
    }
    if isinstance(原始问答, dict) and 原始问答.get("user") and 原始问答.get("assistant"):
        条目["sft"] = {
            "system": str(原始问答.get("system") or "")[:300],
            "user": str(原始问答.get("user") or "")[:800],
            "assistant": str(原始问答.get("assistant") or "")[:400],
        }
    try:
        with _锁:
            路径 = 经验库路径(根目录, 创建=True)
            with 路径.open("a", encoding="utf-8") as fp:
                fp.write(json.dumps(条目, ensure_ascii=False) + "\n")
            _按上限裁剪(路径)
    except Exception:
        记录当前异常()
    return 条目


def _按上限裁剪(路径: Path) -> None:
    try:
        行们 = 路径.read_text(encoding="utf-8", errors="ignore").splitlines()
        if len(行们) > 最大保留条数 + 50:
            种子行: list[str] = []
            实战行: list[str] = []
            for 行 in 行们:
                if '"来源": "内置种子"' in 行 or '"来源":"内置种子"' in 行:
                    种子行.append(行)
                else:
                    实战行.append(行)
            保留 = 种子行 + 实战行[-最大保留条数:]
            临时 = 路径.with_suffix(".tmp")
            临时.write_text("\n".join(保留) + "\n", encoding="utf-8")
            临时.replace(路径)
    except Exception:
        pass


def 读取AI经验(
    *,
    场景: str | None = None,
    最多条数: int = 50,
    根目录: str | Path | None = None,
) -> list[dict[str, Any]]:
    路径 = 经验库路径(根目录, 创建=False)
    if not 路径.exists():
        return []
    结果: list[dict[str, Any]] = []
    try:
        with _锁:
            行们 = 路径.read_text(encoding="utf-8", errors="ignore").splitlines()
        for 行 in reversed(行们):
            行 = 行.strip()
            if not 行:
                continue
            try:
                项 = json.loads(行)
            except Exception:
                continue
            if not isinstance(项, dict):
                continue
            if 场景 and str(项.get("场景") or "") != 场景:
                continue
            结果.append(项)
            if len(结果) >= max(1, int(最多条数)):
                break
    except Exception:
        记录当前异常()
    return 结果


def 提取少样本提示(
    场景: str,
    *,
    最多条数: int = 3,
    仅实战: bool = False,
    根目录: str | Path | None = None,
) -> str:
    """提取同场景近期实战经验（优先）与内置黄金种子经验。

    在线推理可传 ``仅实战=True`` 避免 9B 非思考模型照抄无关范例（锚定偏差），
    由系统认知手册负责通用准则、仅用本账号真实跑出的经验做个性化校正。
    """
    确保已预灌注基础经验(根目录)
    历史 = 读取AI经验(场景=场景, 最多条数=40, 根目录=根目录)
    实战们 = [x for x in 历史 if x.get("来源") != "内置种子"]
    种子们 = [] if 仅实战 else [x for x in 历史 if x.get("来源") == "内置种子"]
    精选: list[str] = []
    已见决策: set[str] = set()
    for 项 in 实战们 + 种子们:
        反馈 = str(项.get("反馈") or "")
        决策 = str(项.get("决策") or "").strip()
        if not 决策 or 决策 in 已见决策:
            continue
        # 「已采纳」「通过红线」只说明照它说的做了，没验证对不对。以前当经验喂回去，
        # 一次说反（工人全忙＝先别用药水）就会一直说反。
        if any(k in 反馈 for k in ("成功", "生效", "已沉淀", "无效", "拦截")):
            已见决策.add(决策)
            标记 = "实战" if 项.get("来源") != "内置种子" else "范例"
            精选.append(f"- [{标记}/{反馈}] 决策={决策}（{str(项.get('理由') or '')[:40]}）")
            if len(精选) >= max(1, int(最多条数)):
                break
    if not 精选:
        return ""
    return "本账号实战经验参考（仅供辅助，必须严格依据【当前实时局面】独立判断）：\n" + "\n".join(精选) + "\n"


def 沉淀语义按钮规则(
    目标键: str,
    按钮文案: str,
    *,
    根目录: str | Path | None = None,
) -> None:
    """将 AI 成功识别的新版安全按钮文案沉淀到本地表，后续零延迟直接命中。"""
    键 = str(目标键 or "").strip()[:40]
    文 = str(按钮文案 or "").replace(" ", "").strip()[:20]
    if not 键 or not 文:
        return
    try:
        with _锁:
            路径 = 语义沉淀路径(根目录, 创建=True)
            数据: dict[str, list[str]] = {}
            if 路径.exists():
                try:
                    旧 = json.loads(路径.read_text(encoding="utf-8"))
                    if isinstance(旧, dict):
                        数据 = {str(k): list(v) for k, v in 旧.items() if isinstance(v, list)}
                except Exception:
                    数据 = {}
            表 = 数据.setdefault(键, [])
            if 文 not in 表:
                表.append(文)
                数据[键] = 表[-12:]
                临时 = 路径.with_suffix(".tmp")
                临时.write_text(json.dumps(数据, ensure_ascii=False, indent=2), encoding="utf-8")
                临时.replace(路径)
    except Exception:
        记录当前异常()


def 查询沉淀语义按钮(
    目标键: str,
    ocr项列表: list[tuple[str, tuple[int, int]]],
    *,
    根目录: str | Path | None = None,
) -> tuple[str, tuple[int, int]] | None:
    路径 = 语义沉淀路径(根目录, 创建=False)
    if not 路径.exists():
        return None
    try:
        with _锁:
            数据 = json.loads(路径.read_text(encoding="utf-8"))
        词们 = set(数据.get(str(目标键 or "").strip()[:40]) or ()) if isinstance(数据, dict) else set()
        if not 词们:
            return None
        for 文, 点 in ocr项列表 or []:
            规 = str(文 or "").replace(" ", "").strip()
            if 规 in 词们:
                return 规, (int(round(float(点[0]))), int(round(float(点[1]))))
    except Exception:
        pass
    return None


def 统计摘要(根目录: str | Path | None = None) -> dict[str, Any]:
    确保已预灌注基础经验(根目录)
    全部 = 读取AI经验(最多条数=最大保留条数 + 100, 根目录=根目录)
    实战 = [x for x in 全部 if x.get("来源") != "内置种子"]
    种子 = [x for x in 全部 if x.get("来源") == "内置种子"]
    可导出 = sum(
        1 for x in 全部
        if isinstance(x.get("sft"), dict)
        and "拦截" not in str(x.get("反馈") or "")
        and "无效" not in str(x.get("反馈") or "")
    )
    规则数 = 0
    路径 = 语义沉淀路径(根目录, 创建=False)
    if 路径.exists():
        try:
            数据 = json.loads(路径.read_text(encoding="utf-8"))
            if isinstance(数据, dict):
                规则数 = sum(len(v) for v in 数据.values() if isinstance(v, list))
        except Exception:
            规则数 = 0
    手册场景数 = len(读取基础认知手册().get("分场景认知手册") or {})
    return {
        "基础手册场景数": 手册场景数,
        "内置种子数": len(种子),
        "实战新增经验数": len(实战),
        "总经验条数": len(全部),
        "可训练样本数": 可导出,
        "沉淀语义规则数": 规则数,
        "近期记录": (实战 + 种子)[:40],
    }


def 导出微调数据集(
    输出路径: str | Path | None = None,
    *,
    根目录: str | Path | None = None,
) -> tuple[Path, int]:
    """将全部高质量有效样本导出为标准 OpenAI ChatML JSONL（可直接喂给 MLX-LM / Unsloth LoRA 训练）。"""
    确保已预灌注基础经验(根目录)
    目标 = Path(输出路径) if 输出路径 is not None else 微调集默认路径(根目录, 创建=True)
    目标.parent.mkdir(parents=True, exist_ok=True)
    全部 = list(reversed(读取AI经验(最多条数=最大保留条数 + 100, 根目录=根目录)))
    行数 = 0
    with 目标.open("w", encoding="utf-8") as fp:
        for 项 in 全部:
            sft = 项.get("sft")
            if not isinstance(sft, dict) or not sft.get("user") or not sft.get("assistant"):
                continue
            if "拦截" in str(项.get("反馈") or "") or "无效" in str(项.get("反馈") or ""):
                continue
            msgs = []
            if sft.get("system"):
                msgs.append({"role": "system", "content": sft["system"]})
            msgs.append({"role": "user", "content": sft["user"]})
            msgs.append({"role": "assistant", "content": sft["assistant"]})
            fp.write(json.dumps({"messages": msgs}, ensure_ascii=False) + "\n")
            行数 += 1
    return 目标, 行数

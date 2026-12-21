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
import threading
import time
from pathlib import Path
from typing import Any

from 模块 import 托管巡检日志
from 工具包.异常记录 import 记录当前异常

_锁 = threading.RLock()
最大保留条数 = 500


def 经验库路径(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    return 托管巡检日志.巡检目录(根目录, 创建=创建) / "AI经验库.jsonl"


def 语义沉淀路径(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    return 托管巡检日志.巡检目录(根目录, 创建=创建) / "AI语义规则沉淀.json"


def 微调集默认路径(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    return 托管巡检日志.巡检目录(根目录, 创建=创建) / "AI微调训练集.jsonl"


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
            临时 = 路径.with_suffix(".tmp")
            临时.write_text("\n".join(行们[-最大保留条数:]) + "\n", encoding="utf-8")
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
    根目录: str | Path | None = None,
) -> str:
    """提取同场景近期有效/避坑经验拼成精简少样本提示，实现 0 成本在线自进化。"""
    历史 = 读取AI经验(场景=场景, 最多条数=20, 根目录=根目录)
    精选: list[str] = []
    已见决策: set[str] = set()
    for 项 in 历史:
        反馈 = str(项.get("反馈") or "")
        决策 = str(项.get("决策") or "").strip()
        if not 决策 or 决策 in 已见决策:
            continue
        if any(k in 反馈 for k in ("成功", "生效", "已采纳", "无效", "拦截")):
            已见决策.add(决策)
            精选.append(f"- [{反馈}] 决策={决策}（理由：{str(项.get('理由') or '')[:35]}）")
            if len(精选) >= max(1, int(最多条数)):
                break
    if not 精选:
        return ""
    return "本账号近期历史经验参考：\n" + "\n".join(精选) + "\n"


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
    全部 = 读取AI经验(最多条数=最大保留条数, 根目录=根目录)
    可导出 = sum(1 for x in 全部 if isinstance(x.get("sft"), dict) and "拦截" not in str(x.get("反馈") or ""))
    规则数 = 0
    路径 = 语义沉淀路径(根目录, 创建=False)
    if 路径.exists():
        try:
            数据 = json.loads(路径.read_text(encoding="utf-8"))
            if isinstance(数据, dict):
                规则数 = sum(len(v) for v in 数据.values() if isinstance(v, list))
        except Exception:
            规则数 = 0
    return {
        "总经验条数": len(全部),
        "可训练样本数": 可导出,
        "沉淀语义规则数": 规则数,
        "近期记录": 全部[:30],
    }


def 导出微调数据集(
    输出路径: str | Path | None = None,
    *,
    根目录: str | Path | None = None,
) -> tuple[Path, int]:
    """将全部高质量有效样本导出为标准 OpenAI ChatML JSONL（可直接喂给 MLX-LM / Unsloth LoRA 训练）。"""
    目标 = Path(输出路径) if 输出路径 is not None else 微调集默认路径(根目录, 创建=True)
    目标.parent.mkdir(parents=True, exist_ok=True)
    全部 = list(reversed(读取AI经验(最多条数=最大保留条数, 根目录=根目录)))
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

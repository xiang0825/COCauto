#!/usr/bin/env bash
# 静态检查：只查几乎不会误报的真问题——未定义名字（F821）、没用的局部变量（F841）、
# 语法错误（E9）。第三方拷进来的 rapidocr / YOLO 代码和测试不查。
# 用法：bash scripts/静态检查.sh    （发布Mac.sh 在跑测试前会自动调用）
set -euo pipefail
cd "$(dirname "$0")/.."

RUFF_VERSION="0.17.7"
if command -v uvx >/dev/null 2>&1; then
    RUFF=(uvx "ruff@${RUFF_VERSION}")
elif command -v ruff >/dev/null 2>&1; then
    RUFF=(ruff)
else
    if [[ "${1:-}" == "--发布" ]]; then
        echo "发布失败，缺少 Ruff 或 uvx" >&2
        exit 1
    fi
    echo "⚠ 没找到 uvx 或 ruff，跳过静态检查（装 uv：brew install uv）" >&2
    exit 0
fi

"${RUFF[@]}" check --select F821,F841,E9 \
    --exclude tests \
    --exclude "模块/检测/OCR识别器/rapidocr_onnxruntime" \
    --exclude "模块/检测/YOLO检测器" \
    --output-format concise .
echo "静态检查通过"

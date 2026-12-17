#!/usr/bin/env bash
# 后台串行复跑。保留每个 worker 的用例名、最慢用例和超时栈，日志不进仓库。
set -eu
cd "$(dirname "$0")/.."
export QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 COCAUTO_ADB_SOCKET=0
mkdir -p 数据集/K6 .tmp
export TMPDIR="$PWD/.tmp"
out=$(mktemp -d "$PWD/数据集/K6/run.XXXXXXXX")
echo "$out"
status=0
for n in 1 2 3 4 5; do
    file="$out/round$n.log"
    taskpolicy -b nice -n 19 "${PY:-python3}" -u -m pytest -v -p no:cacheprovider -n 4 \
        -o faulthandler_timeout=600 --durations=12 tests >"$file" 2>&1 || status=1
    tail -1 "$file"
    if grep -q 'Timeout (' "$file"; then
        echo "第 $n 轮出现超时栈，请核对 $file"
        status=1
    fi
done
exit "$status"

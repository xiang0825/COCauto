#!/usr/bin/env bash
# 一键发版（Mac）：升版本 → 全量测试 → 提交并推送 → 打包 → 备份旧版 → 安装 → 自检。
#
# 用法：bash 发布Mac.sh rc195 [--不推送] [--跳过测试]
#   - 工作区里尚未提交的改动会和版本号一起提交（提交说明可用 COC_RELEASE_MSG 指定）。
#   - 旧版 /Applications/COCauto.app 备份到 ~/Library/Application Support/COCauto/回滚/，只保留最近 3 个。
#   - COCauto 正在运行时拒绝替换（避免用户跑着的旧进程和新文件混用）。
# 回滚：bash 发布Mac.sh --回滚 [rc194]（不写版本号就用最新的备份）。
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${COC_MAC_PYTHON:-/Users/xiang/orca/workspaces/coc_robot/conger/.venv/bin/python}"
APP="/Applications/COCauto.app"
ROLLBACK_DIR="${HOME}/Library/Application Support/COCauto/回滚"
BUILD_ROOT="${COC_MAC_BUILD_ROOT:-${TMPDIR:-/tmp}/cocauto-build}"
KEEP=3

die() { echo "错误：$*" >&2; exit 1; }
step() { echo; echo "==> $*"; }

app_running() { pgrep -f "${APP}/Contents/MacOS/COCauto" >/dev/null 2>&1; }

installed_ver() { cat "${APP}/Contents/Resources/版本号.txt" 2>/dev/null || echo "未知"; }

backup_current() {
    [[ -d "${APP}" ]] || return 0
    mkdir -p "${ROLLBACK_DIR}"
    local VER; VER="$(installed_ver)"
    local DEST="${ROLLBACK_DIR}/COCauto_${VER}.app"
    rm -rf "${DEST}"
    ditto "${APP}" "${DEST}"
    echo "已备份旧版 ${VER} → ${DEST}"
    # 只保留最近几个
    ls -1dt "${ROLLBACK_DIR}"/COCauto_*.app 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r OLD; do
        rm -rf "${OLD}"; echo "删除过旧备份 ${OLD}"
    done
}

self_check() {
    local REPORT="${BUILD_ROOT}/自检_$(installed_ver).txt"
    "${APP}/Contents/MacOS/COCauto" --自检 "${REPORT}" >/dev/null 2>&1 || true
    tail -n 8 "${REPORT}" 2>/dev/null || true
    grep -q "全部通过" "${REPORT}" 2>/dev/null || die "自检未全部通过，报告：${REPORT}"
}

# ------------------------------------------------------------ 回滚
if [[ "${1:-}" == "--回滚" ]]; then
    app_running && die "COCauto 正在运行，请先退出再回滚"
    if [[ -n "${2:-}" ]]; then SRC="${ROLLBACK_DIR}/COCauto_$2.app"; else SRC="$(ls -1dt "${ROLLBACK_DIR}"/COCauto_*.app 2>/dev/null | head -1)"; fi
    [[ -d "${SRC}" ]] || die "找不到回滚包：${SRC:-（回滚目录为空）}"
    step "回滚到 ${SRC}"
    rm -rf "${APP}"
    ditto "${SRC}" "${APP}"
    mkdir -p "${BUILD_ROOT}"
    self_check
    echo "已回滚到 $(installed_ver)"
    exit 0
fi

# ------------------------------------------------------------ 发版
VER="${1:-}"
[[ "${VER}" =~ ^rc[0-9]+$ ]] || die "用法：bash 发布Mac.sh rcNNN [--不推送] [--跳过测试]"
shift
DO_PUSH=1; DO_TEST=1
for ARG in "$@"; do
    case "${ARG}" in
        --不推送) DO_PUSH=0 ;;
        --跳过测试) DO_TEST=0 ;;
        *) die "未知参数：${ARG}" ;;
    esac
done

[[ "$(uname -s)" == "Darwin" ]] || die "只支持 macOS"
[[ -x "${PYTHON}" ]] || die "找不到 Python：${PYTHON}"
cd "${REPO_ROOT}"
app_running && die "COCauto 正在运行，请先退出（替换运行中的 App 会让旧进程读到新文件）"

if [[ ${DO_TEST} -eq 1 ]]; then
    step "静态检查"
    bash scripts/静态检查.sh || die "静态检查没通过，先修上面列出的问题"
fi

step "版本号 → ${VER}"
printf '%s' "${VER}" > 版本号.txt

if [[ ${DO_TEST} -eq 1 ]]; then
    step "全量测试"
    PAR=()
    if "${PYTHON}" -c "import xdist" 2>/dev/null; then PAR=(-n "${COC_TEST_WORKERS:-6}"); fi
    "${PYTHON}" -m pytest -q -p no:cacheprovider ${PAR[@]+"${PAR[@]}"} tests
fi

step "提交"
git add -A
if ! git diff --cached --quiet; then
    git commit -q -m "${COC_RELEASE_MSG:-chore: 发布 ${VER}}" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
fi
git log --oneline -1
if [[ ${DO_PUSH} -eq 1 ]]; then
    step "推送到 origin/main"
    git push -q origin HEAD:main
fi

step "打包"
rm -rf "${BUILD_ROOT}/work" "${BUILD_ROOT}/dist"
COC_MAC_PYTHON="${PYTHON}" COC_MAC_BUILD_ROOT="${BUILD_ROOT}" bash 打包Mac应用.sh > "${BUILD_ROOT}.log" 2>&1 \
    || { tail -n 30 "${BUILD_ROOT}.log"; die "打包失败，日志：${BUILD_ROOT}.log"; }
[[ -d "${BUILD_ROOT}/dist/COCauto.app" ]] || die "打包输出缺失"

step "安装"
app_running && die "COCauto 在打包期间被打开了，请退出后重跑（已提交，可加 --跳过测试 --不推送）"
backup_current
rm -rf "${APP}"
ditto "${BUILD_ROOT}/dist/COCauto.app" "${APP}"

step "自检"
self_check
echo
echo "发布完成：$(installed_ver)（$(git rev-parse --short HEAD)）。回滚：bash 发布Mac.sh --回滚"

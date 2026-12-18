#!/usr/bin/env bash
# 一键发版：升版本 → 全量测试 → 提交并推送 → 打包 → 备份旧版 → 安装 → 自检
#           → GitHub Release 同时放 macOS 的 app 和 Windows 的 exe。
#
# 用法：bash 发布Mac.sh rc195 [--不推送] [--跳过测试] [--不上架]
#   - Windows：总是附上一键启动文件 COCauto-Windows.cmd。启用了自动打包
#     （存在 .github/workflows/windows.yml）时，还会等 GitHub 打好 Windows 压缩包，约 15~30 分钟。
#     该有的文件都齐了才公开；缺一个就一直是草稿，别人看不到。
#   - 等待途中断了没关系，之后补一句：bash 发布Mac.sh --完成上架 rc195
#   - 更新说明可用 COC_RELEASE_NOTES 指定一个文本文件；不写就用提交说明。
#   - 工作区里尚未提交的改动会和版本号一起提交（提交说明可用 COC_RELEASE_MSG 指定）。
#   - 旧版 /Applications/COCauto.app 备份到 ~/Library/Application Support/COCauto/回滚/，只保留最近 3 个。
#   - COCauto 正在运行时拒绝替换（避免用户跑着的旧进程和新文件混用）。
#     设了 COC_STOP_APP_CMD（怎么停）就先打包、装之前才停；COC_START_APP_CMD（怎么开）装完马上重开。
#     这样挂机只停十几秒，不用从测试、打包开始就停着（12/18 一天发二十多版，光停机就一个半小时）。
# 回滚：bash 发布Mac.sh --回滚 [rc194]（不写版本号就用最新的备份）。
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${COC_MAC_PYTHON:-/Users/xiang/Documents/codex.task/coc/.venv-coc/bin/python}"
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

# ------------------------------------------------------------ 上架到 GitHub Release
release_tag() { git tag --list "v*-$1" --sort=-creatordate | head -1; }

windows_ci() { [[ -f "${REPO_ROOT}/.github/workflows/windows.yml" ]]; }

release_notes() {
    if [[ -n "${COC_RELEASE_NOTES:-}" ]]; then cat "${COC_RELEASE_NOTES}"; else git log -1 --format='%s'; fi
    cat <<'NOTES'

### 📥 下载哪个

| 系统 | 文件 | 怎么装 |
|---|---|---|
| 🍎 macOS（Apple 芯片） | `COCauto-macOS-….zip` | 解压，把 `COCauto.app` 拖进「应用程序」。第一次打开若提示无法验证开发者，到「系统设置 → 隐私与安全性」点「仍要打开」 |
| 🪟 Windows 10 / 11（测试中） | `COCauto-Windows.cmd` | 双击，自动装好最新版并在桌面放图标；没有现成的包时会在你的电脑上打一个 exe（约 10～20 分钟） |

macOS 版每次都在 BlueStacks 上实打过再发布。Windows 版还没有在真实电脑上完整实测，遇到问题请到 Issues 反馈。

> 自动化操作违反游戏服务条款，账号有被封的风险，请自行承担。
NOTES
}

# 草稿里两个系统的包都齐了才公开。返回 1 = 还没齐。
finish_release() {
    local TAG="$1" NAMES
    NAMES="$(gh release view "${TAG}" --json assets --jq '.assets[] | select(.size > 0) | .name')"
    local WANT WANTS=("COCauto-macOS-.*\.zip" "COCauto-macOS-.*\.zip\.sha256" "COCauto-Windows\.cmd")
    if windows_ci; then WANTS+=("COCauto-Windows-.*\.zip" "COCauto-Windows-.*\.zip\.sha256"); fi
    for WANT in "${WANTS[@]}"; do
        grep -Eq "^${WANT}$" <<<"${NAMES}" || { echo "还缺：${WANT}"; return 1; }
    done
    gh release edit "${TAG}" --draft=false --latest >/dev/null || { echo "公开失败，仍是草稿"; return 1; }
    echo "已公开：$(gh release view "${TAG}" --json url --jq .url)"
}

wait_windows() {
    local TAG="$1" RUN="" I
    for I in $(seq 1 30); do
        RUN="$(gh run list --workflow windows.yml --branch "${TAG}" --limit 1 --json databaseId --jq '.[0].databaseId // empty' 2>/dev/null || true)"
        [[ -n "${RUN}" ]] && break
        sleep 5
    done
    [[ -n "${RUN}" ]] || die "没看到 Windows 打包任务启动；Release 仍是草稿。检查 .github/workflows/windows.yml 是否已推送"
    echo "Windows 打包中：$(gh run view "${RUN}" --json url --jq .url)"
    gh run watch "${RUN}" --exit-status --interval 20 >/dev/null 2>&1 \
        || die "Windows 打包失败，Release 仍是草稿（别人看不到）。看原因：gh run view ${RUN} --log-failed；修好后重跑，再执行 bash 发布Mac.sh --完成上架 ${VER:-rcNNN}"
}

if [[ "${1:-}" == "--完成上架" ]]; then
    cd "${REPO_ROOT}"
    VER="${2:-}"
    [[ "${VER}" =~ ^rc[0-9]+$ ]] || die "用法：bash 发布Mac.sh --完成上架 rcNNN"
    TAG="$(release_tag "${VER}")"
    [[ -n "${TAG}" ]] || die "找不到 ${VER} 的标签"
    finish_release "${TAG}" && exit 0
    windows_ci || die "包还没齐（见上面），补传后再执行一次"
    wait_windows "${TAG}"
    finish_release "${TAG}" || die "Windows 任务结束了，但包还没齐"
    exit 0
fi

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
DO_PUSH=1; DO_TEST=1; DO_RELEASE=1
for ARG in "$@"; do
    case "${ARG}" in
        --不推送) DO_PUSH=0; DO_RELEASE=0 ;;
        --不上架) DO_RELEASE=0 ;;
        --跳过测试) DO_TEST=0 ;;
        *) die "未知参数：${ARG}" ;;
    esac
done

[[ "$(uname -s)" == "Darwin" ]] || die "只支持 macOS"
[[ -x "${PYTHON}" ]] || die "找不到 Python：${PYTHON}"
cd "${REPO_ROOT}"
if app_running && [[ -z "${COC_STOP_APP_CMD:-}" ]]; then
    die "COCauto 正在运行，请先退出（替换运行中的 App 会让旧进程读到新文件）"
fi
if [[ ${DO_RELEASE} -eq 1 ]]; then
    gh auth status >/dev/null 2>&1 || die "GitHub 还没登录（gh auth login），或加 --不上架 只装本机"
    [[ -z "$(release_tag "${VER}")" ]] || die "${VER} 已经有标签了，换一个版本号"
fi

step "静态检查"
bash scripts/静态检查.sh --发布 || die "静态检查没通过，先修上面列出的问题"

step "截图隐私检查"
"${PYTHON}" scripts/检查截图隐私.py || die "新截图里还读得出玩家名/部落名，先打码再发布"

# 2026-12-19 公开仓库的历史清过一次（旧截图里有玩家名）。把清理前拉出去的分支合进来，
# 会把旧截图整段带回公开仓库，所以历史里还有这个旧提交就不推。
OLD_HISTORY="c15e870990d60c596aee40791d0b6d318d1efa8d"
if git cat-file -e "${OLD_HISTORY}" 2>/dev/null && git merge-base --is-ancestor "${OLD_HISTORY}" HEAD; then
    die "当前历史里混进了清理前的旧提交（含玩家名截图）。把改动用 git cherry-pick 或补丁接到 origin/main 上再发布"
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

if app_running && [[ -n "${COC_STOP_APP_CMD:-}" ]]; then
    step "停挂机（装新版前才停）"
    bash -c "${COC_STOP_APP_CMD}" || true
fi

step "安装"
app_running && die "COCauto 在打包期间被打开了，请退出后重跑（已提交，可加 --跳过测试 --不推送）"
backup_current
rm -rf "${APP}"
ditto "${BUILD_ROOT}/dist/COCauto.app" "${APP}"

step "自检"
self_check
echo
echo "本机安装完成：$(installed_ver)（$(git rev-parse --short HEAD)）。回滚：bash 发布Mac.sh --回滚"
if [[ -n "${COC_START_APP_CMD:-}" ]]; then
    bash -c "${COC_START_APP_CMD}" || true
    echo "已重开挂机（$(date +%H:%M:%S)）"
fi

if [[ ${DO_RELEASE} -eq 1 ]]; then
    step "上架 GitHub Release（macOS + Windows）"
    DAY="$(date +%Y-%m-%d)"
    TAG="v${DAY//-/.}-${VER}"
    ZIP="COCauto-macOS-${DAY}-${VER}.zip"
    git tag -a "${TAG}" -m "COCauto ${TAG}"
    release_notes > "${BUILD_ROOT}/release_notes.md"
    # 先推标签让 Windows 那边开工，再建草稿；草稿几秒就好，Windows 打包要十几分钟。
    git push -q origin "${TAG}"
    gh release create "${TAG}" --draft --verify-tag --title "COCauto ${TAG}" --notes-file "${BUILD_ROOT}/release_notes.md" >/dev/null
    (
        cd "${BUILD_ROOT}"
        rm -f "${ZIP}" "${ZIP}.sha256"
        # 用刚打好的包，不用 /Applications 里的：后者一启动就可能被系统加上标记。
        ditto -c -k --sequesterRsrc --keepParent dist/COCauto.app "${ZIP}"
        shasum -a 256 "${ZIP}" > "${ZIP}.sha256"
        gh release upload "${TAG}" "${ZIP}" "${ZIP}.sha256" "${REPO_ROOT}/COCauto-Windows.cmd" --clobber -R xiang0825/COCauto
    )
    echo "macOS 包和 Windows 一键启动文件已传到草稿：${ZIP}"
    if windows_ci; then wait_windows "${TAG}"; fi
    finish_release "${TAG}" || die "文件还没齐；补好后执行 bash 发布Mac.sh --完成上架 ${VER}"
fi

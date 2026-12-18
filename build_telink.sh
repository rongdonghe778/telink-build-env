#!/usr/bin/env bash
# =============================================================================
# 一键构建：Windows 工程源码 → 同步到 WSL → Linux 编译 → 产物拷回 Windows 工程
#
# 用法：
#   wsl -d Ubuntu-24.04 -u root -e bash /mnt/<盘>/<目录>/build_telink.sh [别名|任意目录路径] [配置名]
#   - 不带参数：进入交互式菜单（选工程 → 选配置）
#   - 带参数：直接编译（给 .cmd 快捷方式用）
#       build_telink.sh <别名>                  → 该别名预设的默认配置
#       build_telink.sh <别名> <配置名>         → 指定配置
#       build_telink.sh "D:\...\任意目录"        → 自动找 .project + 选默认配置
#
# 说明：
#   - Windows IDE 只用来编辑，不要点它的 Build（建议关掉 Build Automatically）
#   - 每个工程在 WSL 里有独立镜像目录 /root/work/telink_<别名或哈希>
#   - 只改 .c/.h → make -j16 增量编译；增删源文件/改 .cproject → Eclipse headless 全量重建
#   - 产物(*.bin/*.elf/*.lst/*.map) 拷回 Windows 工程对应 <配置>/ 目录
#   - 新增常用工程：复制同目录 profiles.example 为 profiles.local 后按
#     "别名|Windows 路径|默认配置" 填写（profiles.local 已被 .gitignore 忽略）
#
# 远程编译服务器模式（新电脑无需 WSL，Windows 侧经 SSH 调用本脚本）：
#   export TELINK_ALLOW_NONROOT=1
#   export TELINK_IDE=/home/ubuntu/TelinkIoTStudio
#   export TELINK_WORK=/home/ubuntu/telink-build/work
#   export TELINK_JOBS=3                 # 4 核 / 4GB 机器用 3，避免 OOM
#   export TELINK_ECL_JVM="-Xmx1200m -XX:MaxMetaspaceSize=512m"
#   export TELINK_REMOTE_ROOT=/home/ubuntu/telink-build/remote
#   bash build_telink.sh --remote <本地工作目录> <配置名>
#   （--remote 时第一个参数是服务器本地的工程根目录，而不是 Windows 路径）
# =============================================================================
set -uo pipefail
# 可配置项（环境变量覆盖；远程服务器 / 普通用户 / 自定义目录时用）
IDE="${TELINK_IDE:-/root/TelinkIoTStudio}"
WORK="${TELINK_WORK:-/root/work}"
JOBS="${TELINK_JOBS:-16}"
BUILDLOG="${TELINK_BUILDLOG:-/tmp/telink_build.log}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "$(id -u)" -ne 0 ] && [ -z "${TELINK_ALLOW_NONROOT:-}" ]; then
    echo "错误：需要以 root 身份运行（编译环境在 $IDE，工程镜像在 $WORK）。"
    echo "  GUI 与 build_telink.cmd 会自动使用 -u root；手动运行时请加 -u root，例如："
    echo "    wsl -d Ubuntu-24.04 -u root -e bash build_telink.sh ..."
    echo "  或把该发行版的默认用户设为 root（见 docs/deploy.md），"
    echo "  或设置环境变量 TELINK_ALLOW_NONROOT=1 （并把 TELINK_IDE / TELINK_WORK 指到有权限的目录）。"
    exit 1
fi

# 预设工程列表：默认空，从同目录 profiles.local 加载本机配置（参考 profiles.example）
PROFILES=()
if [ -f "$SCRIPT_DIR/profiles.local" ]; then
    # shellcheck disable=SC1091
    # 用 tr 去掉 Windows 编辑可能带入的 CR，避免路径尾部多出 \r
    source <(tr -d '\r' < "$SCRIPT_DIR/profiles.local")
fi

step() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }

# ---- 远程模式：参数形如 build_telink.sh --remote <工程目录> [配置名] ----
REMOTE_MODE=0
if [ "${1:-}" = "--remote" ]; then
    REMOTE_MODE=1
    shift
fi

# 读 Windows 路径对应工程的配置列表（每行一个）
cfgs_of() {
    local dir proj
    dir=$(wslpath -u "$1" 2>/dev/null || printf '%s' "$1")
    proj="$dir"
    [ -f "$dir/.project" ] || proj=$(find "$dir" -maxdepth 6 -name .project -not -path '*/.git/*' -printf '%h\n' 2>/dev/null | sort | head -1)
    if [ -n "$proj" ] && [ -f "$proj/.cproject" ]; then
        grep -oE '<configuration [^>]*name="[^"]+"' "$proj/.cproject" 2>/dev/null \
            | grep -oE 'name="[^"]+"' | cut -d'"' -f2 | sort -u
    fi
}

# --configs-of <路径>：给图形界面用，输出该工程可用配置（每行一个）
if [ "${1:-}" = "--configs-of" ]; then
    cfgs_of "${2:-}"
    exit 0
fi

# --list：外部脚本可读取工程清单（别名|路径|默认配置|配置列表）
if [ "${1:-}" = "--list" ]; then
    for line in "${PROFILES[@]}"; do
        IFS='|' read -r pa pp pc <<< "$line"
        cl=$(cfgs_of "$pp" | tr '\n' ',' | sed 's/,$//')
        [ -n "$cl" ] || cl="(未找到配置)"
        printf '%s|%s|%s|%s\n' "$pa" "$pp" "$pc" "$cl"
    done
    exit 0
fi

# ================================ 交互式菜单 ================================
INTERACTIVE=0
SRC_WIN=""
TAG=""
CFG=""

if [ "$#" -eq 0 ]; then
    INTERACTIVE=1
    echo
    echo "==================== Telink 编译 ===================="
    echo "请选择要编译的工程："
    echo
    if [ "${#PROFILES[@]}" -eq 0 ]; then
        echo "  （未配置常用工程预设，可直接输入/粘贴工程或 SDK 目录路径）"
        echo "  提示：复制 profiles.example 为 profiles.local 可保存常用工程别名"
        echo
        while true; do
            read -r -p "工程目录/SDK 目录> " SEL || { echo; echo "未读取到输入，退出"; exit 1; }
            SEL="${SEL% }"
            _chk=$(wslpath -u "$SEL" 2>/dev/null || printf '%s' "$SEL")
            if [ -d "$_chk" ]; then
                SRC_WIN="$SEL"; TAG=$(printf '%s' "$SEL" | md5sum | cut -c1-8); CFG=""; break
            else
                echo "  找不到这个目录：$SEL ，请重新输入"
            fi
        done
    else
    i=1
    for line in "${PROFILES[@]}"; do
        IFS='|' read -r pa pp pc <<< "$line"
        echo "  [$i] $pa"
        echo "      $pp"
        cl=$(cfgs_of "$pp" | tr '\n' ' ')
        if [ -n "$cl" ]; then
            echo "      配置: $cl（默认 $pc）"
        else
            echo "      配置: (未找到 .cproject，需先恢复)"
        fi
        echo
        i=$((i+1))
    done
    echo "  [0] 其他工程：手动输入/粘贴工程目录或 SDK 目录路径"
    echo
    n=$((i-1))
    while true; do
        if ! read -r -p "请输入序号，或直接粘贴目录路径 [1]: " SEL; then
            echo; echo "未读取到输入，退出"; exit 1
        fi
        [ -z "${SEL:-}" ] && SEL=1
        if [[ "$SEL" =~ ^[0-9]+$ ]]; then
            if [ "$SEL" -ge 1 ] && [ "$SEL" -le "$n" ]; then
                idx=1
                for line in "${PROFILES[@]}"; do
                    if [ "$idx" -eq "$SEL" ]; then
                        IFS='|' read -r _pa SRC_WIN CFG <<< "$line"
                        TAG="$_pa"
                        break
                    fi
                    idx=$((idx+1))
                done
                break
            elif [ "$SEL" -eq 0 ]; then
                echo "  请在下面输入或粘贴工程目录/SDK 目录路径："
                continue
            else
                echo "  无效序号：$SEL（请输入 1~$n，或直接粘贴目录路径）"
                continue
            fi
        else
            SEL="${SEL% }"
            _chk=$(wslpath -u "$SEL" 2>/dev/null || printf '%s' "$SEL")
            if [ -d "$_chk" ]; then
                SRC_WIN="$SEL"
                TAG=$(printf '%s' "$SEL" | md5sum | cut -c1-8)
                CFG=""
                break
            else
                echo "  找不到这个目录：$SEL ，请重新输入"
                continue
            fi
        fi
    done
    fi
else
    ARG1="${1:-}"
    ARG2="${2:-}"
    if [ -n "$ARG1" ] && { [[ "$ARG1" == *:* ]] || [[ "$ARG1" == */* ]]; }; then
        SRC_WIN="$ARG1"
        CFG="$ARG2"
        TAG=$(printf '%s' "$SRC_WIN" | md5sum | cut -c1-8)
    else
        ALIAS="$ARG1"
        FOUND=0
        for line in "${PROFILES[@]}"; do
            IFS='|' read -r pa ps pc <<< "$line"
            if [ "$pa" = "$ALIAS" ]; then
                SRC_WIN="$ps"; CFG="${ARG2:-$pc}"; TAG="$ALIAS"; FOUND=1; break
            fi
        done
        if [ "$FOUND" -ne 1 ]; then
            echo "未知工程别名: $ALIAS"
            echo "可用别名: $(for l in "${PROFILES[@]}"; do IFS='|' read -r a _ _ <<< "$l"; printf '%s ' "$a"; done)"
            echo "也可以直接传任意工程目录路径。"
            exit 1
        fi
    fi
fi
TAG=$(printf '%s' "$TAG" | tr -c 'A-Za-z0-9._-' '_')

# ================================ 定位工程 ================================
if [ "$REMOTE_MODE" -eq 1 ]; then
    ORIG="$SRC_WIN"
else
    ORIG=$(wslpath -u "$SRC_WIN" 2>/dev/null || printf '%s' "$SRC_WIN")
fi
ORIG="${ORIG%/}"
[ -d "$ORIG" ] || { echo "错误：找不到目录 $SRC_WIN"; exit 1; }

if [ -f "$ORIG/.project" ]; then
    PROJ="$ORIG"
else
    mapfile -t _p < <(find "$ORIG" -maxdepth 6 -name .project -not -path '*/.git/*' -printf '%h\n' 2>/dev/null | sort)
    if [ "${#_p[@]}" -eq 0 ]; then
        echo "错误：$SRC_WIN 下找不到 .project（不是 Telink SDK 工程目录？）"
        exit 1
    elif [ "${#_p[@]}" -gt 1 ]; then
        echo "错误：该目录下找到多个 Eclipse 工程，请直接传具体工程目录:"
        printf '  %s\n' "${_p[@]}"
        exit 1
    fi
    PROJ="${_p[0]}"
fi

# 若工程用 PARENT-n-PROJECT_LOC 链接外部源码（常见于 751x 多目录 SDK），同步根必须盖住它
SYNC_ROOT="$ORIG"
NMAX=$(grep -oE 'PARENT-[0-9]+-PROJECT_LOC' "$PROJ/.project" 2>/dev/null | grep -oE '[0-9]+' | sort -rn | head -1)
if [ -n "${NMAX:-}" ] && [ "$NMAX" -gt 0 ]; then
    R="$PROJ"
    for ((k = 0; k < NMAX; k++)); do R=$(dirname "$R"); done
    case "$R/" in
        "$ORIG/"*) ;;
        *) SYNC_ROOT="$R" ;;
    esac
fi
REL="${PROJ#"$SYNC_ROOT"/}"
[ "$REL" = "$PROJ" ] && REL="."
DST="$WORK/telink_${TAG}"
[ -d "$SYNC_ROOT" ] || { echo "错误：同步根目录不存在 $SYNC_ROOT"; exit 1; }

# ================================ 配置列表 ================================
CONFIGS=""
[ -f "$PROJ/.cproject" ] && CONFIGS=$(grep -oE '<configuration [^>]*name="[^"]+"' "$PROJ/.cproject" 2>/dev/null | grep -oE 'name="[^"]+"' | cut -d'"' -f2 | sort -u)
PROJNAME_REAL=$(grep -oE '<name>[^<]+' "$PROJ/.project" 2>/dev/null | head -1 | sed 's/<name>//' | tr -d '[:space:]')

if [ "$INTERACTIVE" -eq 1 ]; then
    # 算默认配置：所选工程带的默认值（若有效）→ 否则按偏好规则
    DEF=""
    if [ -n "$CFG" ] && printf '%s\n' "$CONFIGS" | grep -qx "$CFG"; then
        DEF="$CFG"
    else
        for pref in _TLKAPP_GENERAL_ recording_card; do
            if printf '%s\n' "$CONFIGS" | grep -qx "$pref"; then DEF="$pref"; break; fi
        done
        [ -z "$DEF" ] && DEF=$(printf '%s\n' "$CONFIGS" | head -1)
    fi
    if [ -z "$DEF" ]; then
        echo "错误：$PROJ 里没有可用的配置（.cproject 缺失或为空）"
        exit 1
    fi

    echo
    echo "==================== 选择配置 ===================="
    echo "工程  : ${PROJNAME_REAL:-?}   ($PROJ)"
    echo "可用配置："
    i=1
    for c in $CONFIGS; do
        if [ "$c" = "$DEF" ]; then echo "  [$i] $c   (默认)"; else echo "  [$i] $c"; fi
        i=$((i+1))
    done
    echo
    while true; do
        if ! read -r -p "输入序号或配置名，直接回车 = $DEF: " CI; then
            echo; echo "未读取到输入，退出"; exit 1
        fi
        [ -z "${CI:-}" ] && CI="$DEF"
        if [[ "$CI" =~ ^[0-9]+$ ]]; then
            if [ "$CI" -ge 1 ] && [ "$CI" -le $((i-1)) ]; then
                j=1
                for c in $CONFIGS; do
                    if [ "$j" -eq "$CI" ]; then CFG="$c"; break; fi
                    j=$((j+1))
                done
                break
            else
                echo "  无效序号：$CI（应为 1~$((i-1))）"
                continue
            fi
        elif printf '%s\n' "$CONFIGS" | grep -qx "$CI"; then
            CFG="$CI"; break
        else
            echo "  没有配置 '$CI'，可选：$(echo $CONFIGS | tr '\n' ' ')"
            continue
        fi
    done
    echo
    echo "=> 即将编译：$SRC_WIN"
    echo "             工程 ${PROJNAME_REAL:-?} / 配置 $CFG"
else
    if [ -z "$CFG" ]; then
        for pref in _TLKAPP_GENERAL_ recording_card; do
            if printf '%s\n' "$CONFIGS" | grep -qx "$pref"; then CFG="$pref"; break; fi
        done
        [ -z "$CFG" ] && CFG=$(printf '%s\n' "$CONFIGS" | head -1)
    fi
    [ -n "$CFG" ] || { echo "错误：无法确定编译配置"; exit 1; }
    if [ -n "$CONFIGS" ] && ! printf '%s\n' "$CONFIGS" | grep -qx "$CFG"; then
        echo "错误：配置 '$CFG' 不存在。该工程可用配置："
        printf '  %s\n' $CONFIGS
        exit 1
    fi
    echo "工程: $SRC_WIN"
    echo "配置: $CFG"
fi

# ---------------------------------------------------------------- 1) 同步源码
step "1/3 同步源码 Windows → WSL"
if [ -f "$DST/.tl_syncroot" ] && [ "$(cat "$DST/.tl_syncroot" 2>/dev/null)" != "$SYNC_ROOT" ]; then
    echo "镜像根变化，重建 WSL 编译目录"
    rm -rf "$DST"
fi
mkdir -p "$DST"
printf '%s' "$SYNC_ROOT" > "$DST/.tl_syncroot"

PFX=""
[ "$REL" != "." ] && PFX="$REL/"

# 旧版 Telink RDS 格式工程（.cproject 里 superClass 是 nds.*）必须先转成 IoT Studio 格式，
# 否则 Linux IDE 导入后 0 sources → "Nothing to build"。转换结果留在 WSL 镜像里，
# 源 .cproject 不参与 rsync（避免每次把转换结果覆盖回旧版）。
RDS_SRC=0
if grep -q 'superClass="nds\.' "$PROJ/.cproject" 2>/dev/null; then RDS_SRC=1; fi

EXC=( --exclude='.tl_syncroot' --exclude='.tl_aliases' --exclude='*.o' --exclude='*.d' )
for c in $CONFIGS; do EXC+=( --exclude="/${PFX}${c}/" ); done
if [ "$RDS_SRC" -eq 1 ]; then EXC+=( --exclude="/${PFX}.cproject" ); fi
# 大小写兼容软链接由 fix_include_case 建在镜像里；让 rsync 保护它们不被 --delete 删掉
ALIAS_FILE="$DST/.tl_aliases"
if [ -f "$ALIAS_FILE" ]; then
    while IFS= read -r al; do
        [ -n "$al" ] && EXC+=( --filter="P /$al" )
    done < "$ALIAS_FILE"
fi

SYNC_LOG=$(mktemp)
rsync -a --delete --itemize-changes "${EXC[@]}" "$SYNC_ROOT/" "$DST/" > "$SYNC_LOG"

CHANGED=$(wc -l < "$SYNC_LOG" | tr -d ' ')
echo "变更条目: $CHANGED"
if [ "$CHANGED" -gt 0 ]; then
    grep -vE '^\.d\.\.t' "$SYNC_LOG" | head -15 | sed 's/^/    /'
fi

NEED_FULL=0
if grep -E '^(>f\+\+\+\+|\*deleting)' "$SYNC_LOG" | grep -qE '\.(c|h|s|S|cpp|cc)$|(^|/)(\.cproject|\.project|makefile)( |$)'; then
    NEED_FULL=1
fi
if grep -E '^>f' "$SYNC_LOG" | grep -qE ' (\.cproject|\.project|makefile|.*\.mk)$'; then
    NEED_FULL=1
fi
[ "$NEED_FULL" -eq 1 ] && echo "检测到源文件增删或工程配置变化 → 将全量重建"

# 旧 Windows SDK 里有些 #include 用了错误的大小写（Windows 文件系统不区分大小写，
# WSL ext4 区分 → 编译时报 No such file）。在 WSL 镜像里给真实文件建小写同名软链接，
# 不动 Windows 源码；rsync --delete 每次会删掉它，所以每次同步后重建（仅命中时才有输出）。
fix_include_case() {
    local base="$1" f inc ddir bn real n=0
    while IFS= read -r f; do
        while IFS= read -r inc; do
            case "$inc" in */*|*\\*) ;; *) continue ;; esac
            inc=${inc//\\//}
            ddir=$(cd "$(dirname "$f")/$(dirname "$inc")" 2>/dev/null && pwd -P)
            # 相对当前文件找不到时，按工程根目录解析（#include "codec/filter/xxx.h" 这类 -I 根路径写法）
            if [ -z "$ddir" ] || [ ! -d "$ddir" ]; then
                ddir="$base/$(dirname "$inc")"
                [ -d "$ddir" ] || continue
            fi
            bn=$(basename "$inc")
            [ -e "$ddir/$bn" ] && continue
            real=$(find "$ddir" -maxdepth 1 -type f -iname "$bn" 2>/dev/null | head -1)
            if [ -n "$real" ] && [ "$(basename "$real")" != "$bn" ]; then
                ln -sf "$(basename "$real")" "$ddir/$bn" && {
                    echo "  大小写兼容(仅 WSL 镜像): ${f#"$base"/} 里的 \"$inc\" → $(basename "$real")"
                    echo "${ddir#"$DST"/}/$bn" >> "$DST/.tl_aliases"
                    n=$((n+1))
                }
            fi
        done < <(grep -oE '^[[:space:]]*#[[:space:]]*include[[:space:]]*"[^"]+"' "$f" 2>/dev/null | sed -E 's/.*"([^"]+)"/\1/' | sort -u)
    done < <(find "$base" -type f \( -name '*.c' -o -name '*.h' \) -not -path '*/.*' 2>/dev/null)
    if [ -s "$DST/.tl_aliases" ]; then sort -u -o "$DST/.tl_aliases" "$DST/.tl_aliases"; fi
    [ "$n" -gt 0 ] && echo "已为 $n 处大小写不一致的头文件引用建立软链接"
}

# 注意 REL="." 时不要写成 "$DST/."（否则 find 出的路径都带 "/."，会被 -not -path '*/.*' 全部过滤掉）
if [ "$REL" = "." ]; then PROJ_DST="$DST"; else PROJ_DST="$DST/$REL"; fi
OUTDIR="$PROJ_DST/$CFG"
COPYBACK="$PROJ/$CFG"
: > "$BUILDLOG"

fix_include_case "$PROJ_DST"

# 修正镜像里 post-build 相关脚本/工具的 Linux 可用性（只改 WSL 镜像，不动 Windows 源码）：
#  1) .sh 统一 LF 换行并加执行权限（Windows 工程里可能带 CRLF / 无执行位，WSL 下会直接 Permission denied
#     或语法错误退出；而 makefile 的 post-build 命令前有 '-'，失败被吞掉，最终留下 objcopy 的裸 bin）
#  2) fw_tools/linux/* 与 bin_post_execute/bin_pack 加执行权限
#  3) 厂商打包脚本里 add_head / add_tail / 子脚本失败时退出非 0（原本吞掉错误并 exit 0）
harden_postbuild_scripts() {
    local f n_crlf=0 n_patch=0
    while IFS= read -r f; do
        if grep -q $'\r' "$f" 2>/dev/null; then
            sed -i 's/\r$//' "$f" && n_crlf=$((n_crlf+1))
        fi
        chmod +x "$f" 2>/dev/null || true
    done < <(find "$DST" -type f -name '*.sh' -not -path '*/.git/*' 2>/dev/null)

    find "$DST" -type f \( -path '*/fw_tools/linux/*' -o -path '*/bin_post_execute/bin_pack' \) \
        -not -name '*.c' -not -name '*.md' -not -name '*.sh' -exec chmod +x {} + 2>/dev/null || true

    while IFS= read -r f; do
        if ! grep -q 'Error: bin_pack add_head failed' "$f" 2>/dev/null; then
            # tl_bin_general_pack.sh：add_head 原本 >/dev/null 2>&1 吞错且继续 exit 0
            sed -i -E 's|^([[:space:]]*)"\$\{BIN_PACK_EXE\}" add_head (.*) >/dev/null 2>&1[[:space:]]*$|\1"${BIN_PACK_EXE}" add_head \2 >/dev/null \|\| { echo "Error: bin_pack add_head failed" >\&2; exit 1; }|' "$f"
            # tl_mic_bootloader.sh：add_head <in> <out> magic len auto_len
            sed -i -E 's|^([[:space:]]*)"\$\{BIN_PACK_EXE\}" add_head ([^#]*) (auto_len)[[:space:]]*$|\1"${BIN_PACK_EXE}" add_head \2 \3 \|\| { echo "Error: bin_pack add_head failed" >\&2; exit 1; }|' "$f"
            n_patch=$((n_patch+1))
        fi
        # add_tail 失败不能继续
        sed -i -E 's|^([[:space:]]*)"\$add_tail_tool" "\$BIN_FILE"[[:space:]]*$|\1"$add_tail_tool" "$BIN_FILE" \|\| { echo "Error: add_tail failed" >\&2; exit 1; }|' "$f"
        sed -i -E 's|^([[:space:]]*)"\$add_tail_tool" \$BOOTLOADER_BIN[[:space:]]*$|\1"$add_tail_tool" $BOOTLOADER_BIN \|\| { echo "Error: add_tail failed" >\&2; exit 1; }|' "$f"
    done < <(find "$DST" -type f \( -name '*pack*.sh' -o -name 'tl_mic_bootloader.sh' \) 2>/dev/null | sort -u)

    # tl_mic_bin_pack*.sh：调用 tl_bin_general_pack.sh / fw_version / 合并脚本失败时要退出非 0
    while IFS= read -r f; do
        sed -i -E 's|^([[:space:]]*)"\$SCRIPT_DIR/tl_bin_general_pack\.sh"[[:space:]]+"\$1"[[:space:]]*$|\1"$SCRIPT_DIR/tl_bin_general_pack.sh" "$1" \|\| exit 1|' "$f"
        sed -i -E '/\|\| exit 1/! s|^([[:space:]]*"\$SCRIPT_DIR/[^#]*\$PROJ_DIR[^#]*[^[:space:]])[[:space:]]*$|\1 \|\| exit 1|' "$f"
        sed -i -E 's|^([[:space:]]*)"\$fw_version_tool" -E([^#]*)[[:space:]]*$|\1"$fw_version_tool" -E\2 \|\| exit 1|' "$f"
    done < <(find "$DST" -type f -name 'tl_mic_bin_pack*.sh' 2>/dev/null | sort -u)

    [ "$n_crlf" -gt 0 ] && echo "统一换行符(仅 WSL 镜像): $n_crlf 个 .sh 文件"
    [ "$n_patch" -gt 0 ] && echo "增强 post-build 失败检测: 已加固 $n_patch 个打包脚本"
}
harden_postbuild_scripts

# 旧 RDS SDK 的 fw_check.sh 用了 bash 写法 [ "$x" == "0" ]；WSL 里 make 调的是 dash 的 sh
# 会报 "unexpected operator" 并把合并好的 output/_img*.bin 当失败删掉 → 镜像里改成 POSIX "="
if [ -f "$PROJ_DST/fw_check.sh" ]; then
    sed -i 's/[[:space:]]==[[:space:]]/ = /g' "$PROJ_DST/fw_check.sh" 2>/dev/null || true
fi

# 旧版 RDS 格式 .cproject：在 WSL 镜像里转成 IoT Studio 格式（只转一次，不动 Windows 源文件）
if [ "$RDS_SRC" -eq 1 ]; then
    if [ ! -f "$PROJ_DST/.cproject" ] || grep -q 'superClass="nds\.' "$PROJ_DST/.cproject" 2>/dev/null; then
        echo "检测到旧版 Telink RDS 格式 .cproject → 用 TelinkRDS2IDE 转换（只改 WSL 镜像，不动 Windows 源文件）"
        cp -f "$PROJ/.cproject" "$PROJ_DST/.cproject"
        CONV="$IDE/tools/Converter/TelinkRDS2IDE"
        if [ -f "$CONV" ]; then
            chmod +x "$CONV" 2>/dev/null || true
            ( cd "$PROJ_DST" && "$CONV" "$PROJ_DST/.cproject" ) 2>&1 | tail -6 | sed 's/^/    /'
        else
            echo "错误：找不到 RDS 转换器 $CONV"
            exit 1
        fi
        if grep -q 'superClass="nds\.' "$PROJ_DST/.cproject" 2>/dev/null; then
            echo "错误：RDS → IoT Studio 格式转换失败（请看上面转换器输出）"
            exit 1
        fi
        echo "已转换为 IoT Studio 格式 → 触发全量重建"
        NEED_FULL=1
    fi
fi

# 旧版 RDS 工程（951x 等）的构建脚本在 <配置>/output/ 下找 bootloader、写合并镜像，
# 例如 tx 配置 post-build: ../_proj_boot_device_/output/_proj_boot_device_.bin。
# Linux 构建默认只产出 <配置>/<配置>.bin，不会建 output/ → 这里构建前准备好 output 目录和 bootloader
prepare_rds_outputs() {
    mkdir -p "$OUTDIR/output"
    local d cfg bin src rel dst
    # 1) 镜像里已编译出的配置 bundle → 同步复制到各自 output/<配置>.bin
    for d in "$PROJ_DST"/*/; do
        [ -d "$d" ] || continue
        cfg=$(basename "$d")
        bin="$d/$cfg.bin"
        if [ -f "$bin" ]; then
            mkdir -p "$d/output"
            cp -f "$bin" "$d/output/$cfg.bin"
        fi
    done
    # 2) Windows 工程里旧 IDE 生成的 bootloader/输出 → 镜像里没有或比镜像旧时才带入
    for src in "$PROJ"/*/output/*.bin; do
        [ -f "$src" ] || continue
        rel="${src#"$PROJ"/}"
        case "$rel" in */_img*.bin) continue ;; esac
        dst="$PROJ_DST/$rel"
        mkdir -p "$(dirname "$dst")"
        if [ ! -f "$dst" ] || [ "$src" -nt "$dst" ]; then
            cp -pu "$src" "$dst" || true
        fi
    done
}
if [ "$RDS_SRC" -eq 1 ]; then prepare_rds_outputs; fi

if [ ! -f "$OUTDIR/makefile" ]; then
    NEED_FULL=1
    echo "该工程/配置还没在 Linux 侧编译过（没有 makefile）→ 需要全量重建"
fi
PROJNAME=$(grep -oE '<name>[^<]+' "$PROJ_DST/.project" 2>/dev/null | head -1 | sed 's/<name>//' | tr -d '[:space:]')
echo "Eclipse 工程名: ${PROJNAME:-<未知>}"

if [ ! -f "$PROJ_DST/.cproject" ]; then
    echo "警告：$PROJ 下没有 .cproject（只有 .project）"
    if [ ! -f "$OUTDIR/makefile" ]; then
        echo "  → 该工程尚未在 Linux 侧生成过 makefile，无法编译。"
        echo "    请先把 .cproject 备份恢复为 .cproject（或跑 get_project.bat / RDS 转换器），再重新运行。"
        exit 1
    fi
    echo "  → 已有 Linux makefile，尝试走增量编译"
fi

detect_tc() {
    local found
    found=$(grep -rhoE 'RDS/V[^/"]+/toolchains/[^/"]+' "$OUTDIR" --include='*.mk' --include=makefile 2>/dev/null | head -1)
    if [ -n "$found" ] && [ -x "$IDE/$found/bin/riscv32-elf-gcc" ]; then
        echo "$IDE/$found/bin"; return
    fi
    # 旧版 RDS 格式工程（951x/921x，RDS v3.2.3）：转换为 IoT Studio 工程后 makefile 里只有裸命令
    # riscv32-elf-gcc，没有工具链路径；这类工程对应 RDS V3.2.3（GCC 7.4.0，32 位）
    if [ "$RDS_SRC" -eq 1 ] && [ -x "$IDE/RDS/V3.2.3/toolchains/nds32le-elf-mculib-v5f/bin/riscv32-elf-gcc" ]; then
        echo "$IDE/RDS/V3.2.3/toolchains/nds32le-elf-mculib-v5f/bin"; return
    fi
    if grep -rq 'tc32-elf-gcc' "$OUTDIR" --include='*.mk' --include=makefile 2>/dev/null; then
        echo "$IDE/tc32/bin"; return
    fi
    echo "$IDE/RDS/V5.1.2/toolchains/nds32le-elf-mculib-v5f/bin"
}

# ---------------------------------------------------------------- 产物校验
# 厂商 makefile 的 post-build 命令前带 '-'（失败也被 make 忽略），且打包脚本常吞掉错误后 exit 0。
# 这里在拷回 Windows 前做硬校验：post-build 报错、缺少 HEADER V1.0 / WXHY 头、缺少 CRC 尾、
# 缺少 img_/output/_img 合并镜像 → 一律判失败，不覆盖 Windows 上原来的产物。
verify_outputs() {
    local bad=0 bin="$OUTDIR/$CFG.bin" mk="$OUTDIR/makefile"
    if [ -f "$BUILDLOG" ] && grep -qE '\[makefile:[0-9]+: (pre-build|post-build)\] Error [0-9]+ \(ignored\)' "$BUILDLOG" 2>/dev/null; then
        echo "✘ 检测到 pre-build/post-build 步骤报错（被 makefile 的 '-' 前缀吞掉）："
        grep -nE '\[makefile:[0-9]+: (pre-build|post-build)\] Error' "$BUILDLOG" | tail -5 | sed 's/^/    /'
        bad=1
    fi
    if [ -f "$mk" ]; then
        if grep -q 'tl_mic_bootloader\.sh' "$mk" 2>/dev/null; then
            # bootloader post-build（tl_mic_bootloader.sh）：bin_pack add_head(WXHY) + add_tail(CRC32)
            if [ ! -f "$bin" ]; then
                echo "✘ 缺少产物 $CFG.bin"; bad=1
            elif [ "$(head -c 4 "$bin" 2>/dev/null)" != "WXHY" ] || \
                 [ "$(tail -c 4 "$bin" 2>/dev/null | od -An -tx1 | tr -d ' \n')" != "ffffffff" ]; then
                echo "✘ $CFG.bin 缺少 bootloader 加头(WXHY)/CRC 尾 —— post-build 未生效（仍是裸 bin）"; bad=1
            fi
        elif grep -qE 'tl_mic_bin_pack' "$mk" 2>/dev/null; then
            # 752x 类应用配置 post-build：tl_mic_bin_pack* → tl_bin_general_pack.sh 加 HEADER V1.0 + add_tail
            if [ ! -f "$bin" ]; then
                echo "✘ 缺少产物 $CFG.bin"; bad=1
            elif [ "$(head -c 11 "$bin" 2>/dev/null)" != "HEADER V1.0" ]; then
                echo "✘ $CFG.bin 开头不是 HEADER V1.0（还是 objcopy 裸镜像）—— post-build 加头未生效"; bad=1
            elif [ "$(tail -c 4 "$bin" 2>/dev/null | od -An -tx1 | tr -d ' \n')" != "ffffffff" ]; then
                echo "✘ $CFG.bin 末尾缺少 add_tail 的 CRC32 尾/对齐填充 —— post-build 未完整执行"; bad=1
            fi
        fi
        if grep -qE 'tl_merge_fw|tl_mic_bin_pack_app0' "$mk" 2>/dev/null; then
            if ! ls "$OUTDIR"/img_"$CFG".bin >/dev/null 2>&1; then
                echo "✘ post-build 没有生成合并镜像 img_$CFG.bin"; bad=1
            fi
        fi
        if grep -q 'fw_check\.sh' "$mk" 2>/dev/null; then
            if [ ! -f "$OUTDIR/output/_img${CFG}.bin" ]; then
                echo "✘ post-build 没有生成合并镜像 output/_img${CFG}.bin"; bad=1
            fi
        fi
    fi
    return $bad
}

# ---------------------------------------------------------------- 2) 编译
START=$(date +%s)
BUILD_OK=0
MODE="增量"

if [ "$NEED_FULL" -eq 0 ] && [ -f "$OUTDIR/makefile" ]; then
    TC=$(detect_tc)
    step "2/3 增量编译 (make -j$JOBS all，工具链: ${TC#$IDE/})"
    ( cd "$OUTDIR" && PATH="$TC:$PATH" make -j"$JOBS" all > "$BUILDLOG" 2>&1 )
    RC=$?
    if [ "$RC" -eq 0 ]; then
        BUILD_OK=1
    else
        echo "增量编译失败(rc=$RC)，回退全量重建"
        NEED_FULL=1
    fi
fi

if [ "$NEED_FULL" -eq 1 ]; then
    MODE="全量"
    [ -n "$PROJNAME" ] || { echo "错误：读不到 .project 里的工程名"; exit 1; }
    [ -f "$PROJ_DST/.cproject" ] || { echo "错误：缺少 .cproject，无法全量重建"; exit 1; }
    step "2/3 全量重建 (Eclipse headless + 重新生成 makefile，首次约 40s~2min)"
    WS="${TELINK_WS:-$WORK/ws}_${TAG}"
    rm -rf "$WS"; mkdir -p "$WS"
    # Eclipse 里的 CDT 调用 make 时会用裸命令 riscv32-elf-gcc / tc32-elf-gcc，
    # 转换后的旧版 RDS 工程 makefile 里没有工具链绝对路径 → 必须把工具链目录放进 PATH 再启动 Eclipse
    TC=$(detect_tc)
    echo "构建工具链: ${TC#$IDE/}"
    if [ -n "${TELINK_ECL_JVM:-}" ]; then
        PATH="$TC:$PATH" "$IDE/TelinkIoTStudio" -nosplash -data "$WS" \
            -application org.eclipse.cdt.managedbuilder.core.headlessbuild \
            -import "$PROJ_DST" -build "$PROJNAME/$CFG" \
            -vmargs $TELINK_ECL_JVM > "$BUILDLOG" 2>&1 &
    else
        PATH="$TC:$PATH" "$IDE/TelinkIoTStudio" -nosplash -data "$WS" \
            -application org.eclipse.cdt.managedbuilder.core.headlessbuild \
            -import "$PROJ_DST" -build "$PROJNAME/$CFG" > "$BUILDLOG" 2>&1 &
    fi
    EPID=$!
    # 看门狗：CDT 会先输出一次 clean 的 Build Finished，必须等第 2 次才算结束；
    # Eclipse 构建完不自行退出，但 post-build 可能仍在跑 → 等日志停止增长（最多 20s）再结束，避免掐断加头
    for i in $(seq 1 300); do
        kill -0 "$EPID" 2>/dev/null || break
        NFIN=$(grep -cE 'Build (Finished|Failed)\.' "$BUILDLOG" 2>/dev/null); NFIN=${NFIN:-0}
        if [ "$NFIN" -ge 2 ] || { [ "$NFIN" -ge 1 ] && ! grep -q 'Clean-only build' "$BUILDLOG" 2>/dev/null; }; then
            L_SZ=-1; L_STABLE=0
            for j in $(seq 1 10); do
                L_NOW=$(stat -c%s "$BUILDLOG" 2>/dev/null || echo 0)
                if [ "$L_NOW" = "$L_SZ" ]; then
                    L_STABLE=$((L_STABLE+1))
                    [ "$L_STABLE" -ge 2 ] && break
                else
                    L_STABLE=0; L_SZ=$L_NOW
                fi
                sleep 2
            done
            break
        fi
        sleep 2
    done
    kill "$EPID" 2>/dev/null; sleep 1; kill -9 "$EPID" 2>/dev/null
    wait "$EPID" 2>/dev/null
    if grep -qE 'Build Finished\. 0 errors' "$BUILDLOG"; then
        BUILD_OK=1
    fi
fi
END=$(date +%s)
ELAPSED=$((END - START))

# post-build 产物校验：不通过就绝不拷回，避免用裸 bin 覆盖 Windows 里原来正确的 bin
if [ "$BUILD_OK" -eq 1 ]; then
    if ! verify_outputs; then
        BUILD_OK=0
        echo "post-build 产物校验未通过：未拷回 Windows（Windows 工程里的原产物保持不变）"
    fi
fi

# ---------------------------------------------------------------- 3) 结果 + 拷回
shopt -s nullglob
BINS=( "$OUTDIR"/*.bin )
if [ "$BUILD_OK" -eq 1 ] && [ "${#BINS[@]}" -gt 0 ]; then
    W=$(grep -cE 'warning:' "$BUILDLOG" 2>/dev/null); W=${W:-0}
    [ "$W" -gt 0 ] && echo "警告行数: $W"

    step "3/3 拷回产物到 Windows: $COPYBACK/"
    mkdir -p "$COPYBACK"
    # bootloader 配置：把刚编出的 bin 同步到 output/（供其它配置 post-build 合并使用）
    case "$CFG" in
        *_boot_*|*_boot)
            if [ -f "$OUTDIR/$CFG.bin" ]; then
                mkdir -p "$OUTDIR/output"
                cp -f "$OUTDIR/$CFG.bin" "$OUTDIR/output/$CFG.bin"
            fi
            ;;
    esac
    for f in "$OUTDIR"/*.bin "$OUTDIR"/*.elf "$OUTDIR"/*.lst "$OUTDIR"/*.map; do
        [ -f "$f" ] || continue
        cp -f "$f" "$COPYBACK/" && echo "  ✓ $(basename "$f")"
    done
    # 旧 RDS 工程的合并镜像 (_img*.bin) 与 app bin 位于 <配置>/output/，一并带回
    if [ -d "$OUTDIR/output" ]; then
        for f in "$OUTDIR"/output/*.bin; do
            [ -f "$f" ] || continue
            mkdir -p "$COPYBACK/output"
            cp -f "$f" "$COPYBACK/output/" && echo "  ✓ output/$(basename "$f")"
        done
    fi
    printf '\n\033[1;32m✔ 编译成功\033[0m  模式=%s  耗时=%ss  配置=%s\n' "$MODE" "$ELAPSED" "$CFG"
    echo "产物目录: $COPYBACK"
    for f in "$COPYBACK"/*.bin; do
        [ -f "$f" ] || continue
        printf '  %10s 字节  %s\n' "$(stat -c%s "$f")" "$(basename "$f")"
    done
    exit 0
else
    echo
    echo "✘ 编译失败（模式=$MODE，耗时=${ELAPSED}s）。日志末尾："
    echo "--------------------------------------------------------------"
    tail -30 "$BUILDLOG"
    echo "--------------------------------------------------------------"
    if grep -qE 'tl_mic_bin_pack|tl_mic_bootloader' "$OUTDIR/makefile" 2>/dev/null; then
        echo "提示：这类工程（752x 等）的 post-build 依赖同系列 bootloader 的 bin（如 ../bootloader_tx/bootloader_tx.bin）；"
        echo "      若是首次编译，请先编 bootloader_tx / bootloader_rx，再编应用配置。"
    fi
    echo "完整日志在 WSL: $BUILDLOG"
    echo "Linux 里的构建目录: $OUTDIR"
    echo "Windows 工程产物未改动: $COPYBACK"
    exit 1
fi

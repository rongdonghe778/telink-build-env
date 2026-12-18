#!/usr/bin/env bash
# =============================================================================
# 在全新的 WSL Ubuntu 24.04 里“免安装”恢复 Telink Linux 编译环境：
#   解压 Release 里的 TelinkIoTStudio-2025.2-linux-x64.tar.gz(.part-*) → /root/TelinkIoTStudio
#   并补齐 apt 依赖（make/rsync/32 位运行库等）
#
# 用法（在 Windows PowerShell）：
#   wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/.../setup/install_toolchain_bundle.sh <压缩包或所在目录>
# 例：
#   wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/telink-build-env/setup/install_toolchain_bundle.sh /mnt/d/dl
#   目录 /mnt/d/dl 放单文件 .tar.gz 或多个 .part-* 分卷均可
# =============================================================================
set -uo pipefail

BUNDLE="${1:-}"
DEST="${TELINK_IDE_DIR:-$HOME/TelinkIoTStudio}"
NAME="TelinkIoTStudio-2025.2-linux-x64.tar.gz"

step() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "请以 root 运行：在命令里加 -u root（wsl -d Ubuntu-24.04 -u root -e bash ...），或把默认用户设为 root"; exit 1; }

step "安装系统依赖（make / rsync / 32 位运行库 / 可选 GTK）"
if [ -f /etc/apt/sources.list.d/ubuntu.sources ]; then
    sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://mirrors.aliyun.com/ubuntu/#g' \
        /etc/apt/sources.list.d/ubuntu.sources 2>/dev/null || true
fi
export DEBIAN_FRONTEND=noninteractive
dpkg --add-architecture i386 >/dev/null 2>&1 || true
apt-get update -qq || warn "apt update 部分失败"
apt-get install -y -qq ca-certificates curl rsync build-essential || warn "基础依赖安装失败（若已装可忽略）"
apt-get install -y -qq libc6:i386 libstdc++6:i386 || warn "32 位运行库安装失败（旧版 RDS V3.2.3 工具链需要）"
for pkg in libgtk-3-0t64 libnss3 libgbm1 libasound2t64 libxtst6 libxi6 libxrender1; do
    apt-get install -y -qq "$pkg" >/dev/null 2>&1 || apt-get install -y -qq "${pkg%t64}" >/dev/null 2>&1 || true
done

if [ -z "$BUNDLE" ]; then
    echo "用法: $0 <tar.gz 文件 或 包含分卷/压缩包的目录>"
    echo "你可以先在 Windows 用 gh release download 下载，再传 /mnt/<盘>/... 路径过来。"
    exit 1
fi

step "准备压缩包: $BUNDLE"
mkdir -p "$DEST"

extract_stream() { tar -xzf - -C "$DEST"; }

if [ -d "$BUNDLE" ]; then
    mapfile -t PARTS < <(ls "$BUNDLE/$NAME".part-* 2>/dev/null | sort)
    if [ "${#PARTS[@]}" -gt 0 ]; then
        echo "发现 ${#PARTS[@]} 个分卷，合并解压中（5GB 内容，需数分钟）..."
        cat "${PARTS[@]}" | extract_stream || { echo "解压失败"; exit 1; }
    elif [ -f "$BUNDLE/$NAME" ]; then
        echo "解压 $NAME ..."
        extract_stream < "$BUNDLE/$NAME" || { echo "解压失败"; exit 1; }
    else
        echo "目录里没找到 $NAME(.part-*)"; exit 1
    fi
elif ls "$BUNDLE".part-* >/dev/null 2>&1; then
    mapfile -t PARTS < <(ls "$BUNDLE".part-* | sort)
    echo "发现 ${#PARTS[@]} 个分卷，合并解压中（5GB 内容，需数分钟）..."
    cat "${PARTS[@]}" | extract_stream || { echo "解压失败"; exit 1; }
elif [ -f "$BUNDLE" ]; then
    echo "解压 $BUNDLE ..."
    extract_stream < "$BUNDLE" || { echo "解压失败"; exit 1; }
else
    echo "找不到 $BUNDLE"; exit 1
fi

step "工具链自检"
ok=0; all=0
check() {
    local rel="$1" bin=""
    all=$((all+1))
    bin="$DEST/$rel"
    if [ -x "$bin" ]; then
        local out; out=$("$bin" --version 2>&1 | head -1)
        if [ -n "$out" ]; then printf 'OK  %-70s -> %s\n' "$rel" "$out"; ok=$((ok+1)); return; fi
    fi
    printf 'FAIL %s\n' "$rel"
}
check "tc32/bin/tc32-elf-gcc"
check "RDS/V3.2.3/toolchains/nds32le-elf-mculib-v5f/bin/riscv32-elf-gcc"
check "RDS/V5.1.2/toolchains/nds32le-elf-mculib-v5f/bin/riscv32-elf-gcc"
check "RDS/V5.3.x/toolchains/nds32le-elf-mculib-v5f/bin/riscv32-elf-gcc"

echo
echo "自检: $ok / $all 个工具链可用"
[ -x "$DEST/TelinkIoTStudio" ] && echo "IDE: $DEST/TelinkIoTStudio（已解压，无需运行安装程序）"
echo "完成。现在可在 Windows 上打开 TelinkBuild.exe 编译工程。"

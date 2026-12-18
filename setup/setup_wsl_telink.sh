#!/usr/bin/env bash
# =============================================================================
# 在全新的 WSL Ubuntu 24.04（Ubuntu Base 裸镜像）里搭建 Telink Linux 编译环境
# 用法（在 Windows PowerShell 中）：
#   wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/.../setup/setup_wsl_telink.sh [安装包路径.run]
# 可选参数：已有 Telink_IoT_Studio_2025.2_Installer.run 的路径；不传则自动下载（约 5.6GB）
# =============================================================================
set -uo pipefail

IDE_URL="https://doc.telink-semi.cn/tools/telink_iot_studio/Telink_IoT_Studio_2025.2_Installer.run"
INSTALLER="${1:-$HOME/Telink_IoT_Studio_2025.2_Installer.run}"
DEST="$HOME/TelinkIoTStudio"

step() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*"; }

step "环境检查"
. /etc/os-release 2>/dev/null || true
echo "系统: ${PRETTY_NAME:-unknown}  $(uname -m)"
[ "$(id -u)" -eq 0 ] || { echo "请以 root 运行：在命令里加 -u root（wsl -d Ubuntu-24.04 -u root -e bash ...），或把默认用户设为 root"; exit 1; }
df -h "$HOME" | tail -1

step "配置 apt 源（阿里云 http）并安装依赖"
if [ -f /etc/apt/sources.list.d/ubuntu.sources ]; then
    sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://mirrors.aliyun.com/ubuntu/#g' \
        /etc/apt/sources.list.d/ubuntu.sources
fi
export DEBIAN_FRONTEND=noninteractive
dpkg --add-architecture i386 >/dev/null 2>&1 || true
apt-get update -qq || warn "apt update 部分失败，继续尝试安装"
# ca-certificates 必须先装（精简 rootfs 无证书，https 源会全部失败）
apt-get install -y -qq ca-certificates curl rsync build-essential || {
    warn "基础依赖安装失败，检查网络后重试"; exit 1; }
# V3.2.3 工具链是 32 位 ELF，需要 i386 运行库
apt-get install -y -qq libc6:i386 libstdc++6:i386 || warn "32 位运行库安装失败（仅影响旧版 RDS v3.2.3 工程）"
# Eclipse 界面所需 GTK 库（只做 headless 编译可不装；失败不阻塞）
for pkg in libgtk-3-0t64 libnss3 libgbm1 libasound2t64 libxtst6 libxi6 libxrender1; do
    apt-get install -y -qq "$pkg" >/dev/null 2>&1 || apt-get install -y -qq "${pkg%t64}" >/dev/null 2>&1 || true
done
echo "make: $(make --version | head -1)"
echo "gcc : $(gcc --version | head -1)"

step "准备 Telink IoT Studio 2025.2 安装包"
if [ ! -f "$INSTALLER" ]; then
    echo "未找到安装包，开始下载（约 5.6GB，耗时取决于网速）："
    curl -L --retry 5 --retry-all-errors -C - -o "$INSTALLER" "$IDE_URL" || { echo "下载失败"; exit 1; }
fi
chmod +x "$INSTALLER"
ls -lh "$INSTALLER"

step "安装 Telink IoT Studio → $DEST"
if [ -x "$DEST/TelinkIoTStudio" ]; then
    echo "检测到已安装，跳过"
else
    printf '%s\n' "$DEST" | "$INSTALLER" || warn "安装程序返回非 0（若无致命错误可继续自检）"
fi

step "工具链自检"
ok_n=0; all_n=0
check_tc() {
    all_n=$((all_n+1))
    local rel="$1" name="$2"
    local bin="$DEST/$rel"
    if [ -x "$bin" ]; then
        local out
        out=$("$bin" --version 2>&1 | head -1)
        if [ -n "$out" ]; then
            printf 'OK  %-70s -> %s\n' "$rel" "$out"
            ok_n=$((ok_n+1))
        else
            printf 'FAIL %-70s\n' "$rel"
        fi
    else
        printf 'MISSING %-67s\n' "$rel"
    fi
}
check_tc "tc32/bin/tc32-elf-gcc" "tc32"
check_tc "RDS/V3.2.3/toolchains/nds32le-elf-mculib-v5f/bin/riscv32-elf-gcc" "v323"
check_tc "RDS/V5.1.2/toolchains/nds32le-elf-mculib-v5f/bin/riscv32-elf-gcc" "v512"
check_tc "RDS/V5.3.x/toolchains/nds32le-elf-mculib-v5/bin/riscv32-elf-gcc" "v53"
check_tc "RDS/V5.3.x/toolchains/nds32le-elf-mculib-v5f/bin/riscv32-elf-gcc" "v53f"

echo
echo "自检结果: $ok_n / $all_n 个工具链可用（V3.2.3 需要 libc6:i386）"
if [ -x "$DEST/TelinkIoTStudio" ]; then
    echo "IDE: $DEST/TelinkIoTStudio"
    echo "完成。现在可以在 Windows 上打开 TelinkBuild.exe 编译工程了。"
else
    echo "未检测到 $DEST/TelinkIoTStudio，请检查上面的安装输出"
    exit 1
fi

#!/usr/bin/env bash
# 清理 WSL 中可再生的缓存：
#   - apt 缓存
#   - Eclipse headless 临时工作区 /root/tl_ws_build_* 与旧日志
# 工程镜像 /root/work/telink_* 默认保留（删除后下次会重新全量同步 + 编译）
# 用法： bash cleanup_wsl.sh [--mirrors]
#   --mirrors  连同所有工程镜像 /root/work/telink_* 一起删除
set -uo pipefail

echo "=== 清理前 ==="
du -sh /root/work/* /root/tl_ws* 2>/dev/null || true

rm -rf /root/tl_ws_build_* /root/tl_ws /root/telink_ws /root/telink_ws* /root/ws 2>/dev/null || true
rm -f /tmp/telink_build.log
apt-get clean >/dev/null 2>&1 || true

if [ "${1:-}" = "--mirrors" ]; then
    echo "删除所有工程镜像 /root/work/telink_* ..."
    rm -rf /root/work/telink_* 2>/dev/null || true
fi

echo
echo "=== 清理后 ==="
du -sh /root/work/* 2>/dev/null || true
df -h / | tail -1
echo "完成（如还想回收虚拟磁盘空间：在 Windows 执行 wsl --shutdown 后 wsl --manage Ubuntu-24.04 --set-sparse true）"

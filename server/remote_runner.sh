#!/bin/bash
# 远程编译入口（由 TelinkBuild.exe 经 SSH 调用；首次部署时由 remote.py/setup 放到服务器）
# 用法: run.sh <本地工作目录(服务器上)> <配置名> [build_telink.sh 路径]
set -uo pipefail
WDIR="${1:-}"; CFG="${2:-}"; SCRIPT="${3:-/home/ubuntu/telink-build/remote/tools/build_telink.sh}"
export TELINK_ALLOW_NONROOT=1
export TELINK_IDE="${TELINK_IDE:-/home/ubuntu/TelinkIoTStudio}"
export TELINK_WORK="${TELINK_WORK:-/home/ubuntu/telink-build/work}"
export TELINK_JOBS="${TELINK_JOBS:-3}"
export TELINK_ECL_JVM="${TELINK_ECL_JVM:--Xmx1200m -XX:MaxMetaspaceSize=512m}"
export TELINK_BUILDLOG="${TELINK_BUILDLOG:-/home/ubuntu/telink-build/remote/build.log}"
export TELINK_WS="${TELINK_WS:-/home/ubuntu/telink-build/ws/ws}"
mkdir -p /home/ubuntu/telink-build/remote /home/ubuntu/telink-build/ws /home/ubuntu/telink-build/work
exec bash "$SCRIPT" "$WDIR" "$CFG"

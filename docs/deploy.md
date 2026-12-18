[简体中文](deploy.md) | [English](deploy.en.md)

# 新电脑部署指南

本文档从一台**没装过 WSL 的 Windows 电脑**开始，一步步把 Telink Linux 编译环境准备好。
已经装好环境的电脑只需看 [README](../README.md) 的「快速开始」。

## 0. 准备条件

| 项 | 要求 |
|---|---|
| 系统 | Windows 10 2004+ / Windows 11，64 位 |
| 硬件 | BIOS/UEFI 中已开启虚拟化（Intel VT-x / AMD-V，绝大多数电脑默认开启） |
| 权限 | 首次启用 WSL 功能需要**管理员** PowerShell，之后不需要 |
| 磁盘 | 目标盘至少 20 GB 可用（WSL 系统 + 环境包解压 5.33 GB + 构建缓存） |
| 网络 | 能访问 GitHub（下载约 2.2 GB 环境包）；或用备选方案从 Telink 官网下载安装包（5.6 GB） |
| 工具 | `git`（可选，没有可下 ZIP）；`gh`（可选，浏览器手动下载也可） |

> 下文命令都在 **PowerShell** 中执行。仓库假设放在 `D:\telink-build-env`
> （对应 WSL 里的 `/mnt/d/telink-build-env`）；放在其他位置/盘符时按实际路径替换，
> 其他盘在 WSL 里是 `/mnt/e`、`/mnt/f` 等。

## 1. 安装 WSL2 + Ubuntu 24.04

先尝试**路线 A**；如果 `wsl --install` 报错（比如 `已禁止(403)`、商店被拦截），再走**路线 B**。
两条路线最后得到的东西一样：一个名为 **`Ubuntu-24.04`** 的 WSL2 发行版。

> 发行版名称必须是 `Ubuntu-24.04`：`TelinkBuild.exe`、`build_telink.cmd` 和文档里的命令都使用这个名字。

### 路线 A：`wsl --install`（普通电脑推荐）

**A1.** 以管理员身份打开 PowerShell：

```powershell
wsl --install -d Ubuntu-24.04
```

这条命令会自动：启用「适用于 Linux 的 Windows 子系统」和「虚拟机平台」→ 安装 WSL 运行时 →
下载并安装 Ubuntu 24.04。提示需要重启时正常重启。

**A2.** 重启后首次打开 Ubuntu（开始菜单里的 Ubuntu 24.04），按提示设置一个 Linux 用户名和密码。

**A3.** 确认版本为 WSL2：

```powershell
wsl -l -v
```

应看到 `Ubuntu-24.04    Stopped    2`。如果 VERSION 是 1，执行 `wsl --set-version Ubuntu-24.04 2`。

**A4.** 把默认用户设为 root（重要）：

本项目把编译环境放在 `/root/TelinkIoTStudio`、工程镜像放在 `/root/work`，脚本需要 root 身份。
`wsl --install` 创建的默认用户是普通用户，所以执行：

```bash
# 在 Ubuntu 终端里（或 wsl -d Ubuntu-24.04 -e bash 执行）
sudo tee /etc/wsl.conf >/dev/null <<'EOF'
[user]
default=root
EOF
```

然后在 PowerShell 重启发行版并确认：

```powershell
wsl --shutdown
wsl -d Ubuntu-24.04 -e id -u
```

输出 `0` 即成功。

> 即使不做这一步，`TelinkBuild.exe` 和 `build_telink.cmd` 也会自己加 `-u root`；
> 但设为默认 root 后，文档里所有手动命令都不用再带 `-u root`，更省事。

### 路线 B：手动安装（`wsl --install` 不可用 / 商店被拦）

**B1.** 管理员 PowerShell 启用两个 Windows 功能：

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Windows-Subsystem-Linux,VirtualMachinePlatform -All -NoRestart
```

**然后重启电脑**（开始菜单 → 重启；不要用“关机再开机”，快速启动可能跳过配置）。
不重启会在导入时遇到 `HCS_E_SERVICE_NOT_AVAILABLE`。

**B2.** 重启后安装 WSL 运行时，二选一：

```powershell
# 在线安装
wsl --update --web-download

# 或离线 MSI：从 https://github.com/microsoft/WSL/releases 下载 wsl.<版本>.x64.msi 后
msiexec /i D:\dl\wsl.3.0.5.0.x64.msi
```

执行 `wsl --version`，能打印版本号即成功。

**B3.** 下载 Ubuntu 24.04 rootfs（任选一个，不需要解压）：

- 阿里云镜像（ubuntu-base 精简版，约 30 MB）：
  `https://mirrors.aliyun.com/ubuntu-cdimage/ubuntu-base/releases/24.04/release/ubuntu-base-24.04.5-base-amd64.tar.gz`
- 清华镜像同路径：`https://mirrors.tuna.tsinghua.edu.cn/ubuntu-cdimage/ubuntu-base/releases/24.04/release/`
- 或 Ubuntu 官方 WSL rootfs：
  `https://cloud-images.ubuntu.com/wsl/releases/24.04/current/ubuntu-noble-wsl-amd64-wsl.rootfs.tar.gz`

**B4.** 导入到 D 盘（三个参数缺一不可）：

```powershell
New-Item -ItemType Directory -Force D:\WSL\Ubuntu-24.04 | Out-Null
wsl --import Ubuntu-24.04 D:\WSL\Ubuntu-24.04 "D:\dl\ubuntu-base-24.04.5-base-amd64.tar.gz" --version 2
wsl -l -v
```

导入的发行版默认用户就是 root，无需再设。

## 2. 获取本项目

```powershell
cd D:\
git clone https://github.com/rongdonghe778/telink-build-env
```

没有 git：在仓库页面 Code → Download ZIP，解压到 `D:\telink-build-env`（目录名随意）。

## 3. 安装 Linux 编译环境（免安装环境包）

### 3.1 下载 Release 附件（两个分卷，共约 2.1 GB）

方式一（gh 命令）：

```powershell
gh release download v2025.2 -R rongdonghe778/telink-build-env -D D:\dl
```

方式二（浏览器）：打开
https://github.com/rongdonghe778/telink-build-env/releases/tag/v2025.2
下载 `TelinkIoTStudio-2025.2-linux-x64.tar.gz.part-00` 和 `...part-01`，放到同一个目录（如 `D:\dl`）。

### 3.2 在 WSL 里解压安装

```powershell
wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/telink-build-env/setup/install_toolchain_bundle.sh /mnt/d/dl
```

脚本会：

1. 把 apt 源切到阿里云 http，安装 `make`、`rsync`、`build-essential`、`ca-certificates`、`libc6:i386` 等依赖
2. 合并两个分卷并解压到 `/root/TelinkIoTStudio`（约 5.33 GB，几分钟）
3. 逐个运行交叉编译器自检

结尾应看到：

```
自检: 4 / 4 个工具链可用
完成。现在可在 Windows 上打开 TelinkBuild.exe 编译工程。
```

### 3.3 验证

```powershell
wsl -d Ubuntu-24.04 -u root -e /root/TelinkIoTStudio/RDS/V5.1.2/toolchains/nds32le-elf-mculib-v5f/bin/riscv32-elf-gcc --version
```

能打印 `riscv32-elf-gcc.gnu ... 10.3.0` 即环境可用。

## 4. 开始使用

1. 双击 `D:\telink-build-env\TelinkBuild.exe`
   （exe 未签名，SmartScreen 提示时点「更多信息 → 仍要运行」）
2. 首页点「自定义工程目录…」→ 选择或粘贴工程 / SDK 目录 → 选配置 → 点「开始编译」
3. 常用工程可复制 `profiles.example` 为 `profiles.local`，按里面格式填
   `"别名|D:\\工程路径\\sdk|默认配置"`；之后首页列表和 `build_telink.cmd` 菜单都会出现
   （文件是文本 / bash 语法，路径里的反斜杠写两个；用记事本保存为 UTF-8 即可，CRLF 也能读取）

## 5. 故障排查

| 现象 | 原因 | 解决 |
|---|---|---|
| `wsl --install` 报 `已禁止(403)` / 商店相关错误 | Microsoft Store 下载链路被网络或策略拦截 | 走路线 B：手动 MSI + rootfs 导入 |
| 导入/启动时报 `HCS_E_SERVICE_NOT_AVAILABLE` | 启用 Windows 功能后没重启 | 重启电脑后重试 |
| `wsl --import` 报 `Wsl/E_INVALIDARG` | 参数不全（漏了 rootfs 路径） | 用 `wsl --import <名称> <安装目录> <rootfs tar.gz> --version 2` |
| 脚本提示“需要以 root 身份运行”或权限不足 | 发行版默认用户不是 root | 按 A4 设 `default=root` 并 `wsl --shutdown`；或命令里加 `-u root` |
| apt 报 `Certificate verification failed` / `No system certificates` | 精简 rootfs 没有 `ca-certificates`，但源是 https | 安装脚本已自动把源切到 http 阿里云并先装证书；手动操作时同理 |
| 编译报 `make: not found` | 依赖没装全（网络中断等） | 重新执行 `install_toolchain_bundle.sh` 一次 |
| GUI 提示找不到 `Ubuntu-24.04` | 发行版不叫这个名字 | `wsl -l -v` 查看名称；安装时用 `Ubuntu-24.04`，或导出改名重新导入 |
| 双击 exe 没反应 / 被系统拦 | SmartScreen 对未签名 exe 的提示 | 「更多信息 → 仍要运行」 |

## 6. 备选安装方式

- **官方安装包**：`wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/telink-build-env/setup/setup_wsl_telink.sh`
  会自动下载 5.6 GB 的 `Telink_IoT_Studio_2025.2_Installer.run` 并安装到 `/root/TelinkIoTStudio`。
- **整机迁移**（连 WSL 系统一起搬）：
  ```powershell
  # 旧电脑
  wsl --shutdown
  wsl --export Ubuntu-24.04 D:\Ubuntu-24.04.tar
  # 新电脑
  wsl --import Ubuntu-24.04 D:\WSL\Ubuntu-24.04 D:\Ubuntu-24.04.tar --version 2
  ```

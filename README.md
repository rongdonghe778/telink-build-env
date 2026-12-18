**简体中文** | [English](README.en.md)

# Telink Linux Build（Windows IDE 写代码 + WSL 编译）

在 Windows 上用 Telink IDE 编辑代码，一键同步到 WSL Ubuntu 24.04，用 Linux 版 Telink IoT Studio
2025.2 工具链编译，再把产物写回 Windows 工程目录，照常用 BDT 烧录。

Windows 下 cygwin/MSYS 工具链编译很慢（实测全量构建 **6.5 分钟 → 36 秒，约 10 倍**），本仓库把这套
"Windows 编辑 + Linux 编译"的流程封装成了图形界面和命令行工具。

## 特性

- **图形界面**：选工程、选配置、实时日志、停止、一键打开产物目录；支持最近工程列表
- **增量 / 全量自动判断**：只改 `.c/.h` 走 `make -j16` 增量；增删文件或改工程配置自动 Eclipse headless 全量重建
- **多类 Telink 工程可用**：新版 IoT Studio 工程（B91/B91M、751x、752x 等，含 PARENT-n 外部链接工程）、旧版 RDS v3.2.3 工程（951x/921x，自动在 WSL 镜像里转换，不动 Windows 源文件）
- **post-build 失败保护**：make 的 `-` 前缀吞掉的错误、缺失 `HEADER V1.0`/`CRC` 头尾、缺失合并镜像都会被判失败，**绝不把裸 bin 覆盖回 Windows 工程**
- **免安装编译环境**：Release 提供打包好的 Linux 版 IDE + 全套工具链（压缩后约 2.1 GB），解压即用

## 目录结构

| 文件 | 说明 |
|---|---|
| `TelinkBuild.exe` | Windows 图形界面（双击运行） |
| `telink_gui.py` | GUI 源码（Python 3 + Tkinter，PyInstaller 打包为单文件 exe） |
| `build_telink.sh` | 核心脚本（WSL 内执行）：同步 → 编译 → 校验 → 拷回；也支持命令行交互菜单 |
| `build_telink.cmd` | 命令行入口（双击或在 cmd/PowerShell 中调用） |
| `profiles.example` | 常用工程预设示例，复制为 `profiles.local` 后填写本机路径（不会提交） |
| `setup/install_toolchain_bundle.sh` | 新电脑免安装：下载 Release 环境包并解压到 `/root/TelinkIoTStudio` |
| `setup/setup_wsl_telink.sh` | 新电脑从官方安装包安装 Linux 版 IDE（需下载约 5.6 GB） |
| `cleanup_wsl.sh` | 清理 WSL 临时工作区与 apt 缓存（`--mirrors` 可清工程镜像） |

## 快速开始（已按下面方式准备好环境的电脑）

1. 双击 `TelinkBuild.exe`
2. 首页点「自定义工程目录…」，选择或粘贴工程 / SDK 目录（脚本会自动找 `.project` 并列出可用配置）
   - 也可以把常用工程写进 `profiles.local`（格式见 `profiles.example`），下次直接在列表里选
3. 选配置 → 点「开始编译」
4. 成功后产物在工程 `<配置>/` 目录；旧 RDS 工程的合并镜像在 `<配置>/output/_img*.bin`

> **不要在 Windows IDE 里点 Build**（建议关掉 Build Automatically）；Windows IDE 只用来编辑。
> 只需 `TelinkBuild.exe` 和 `build_telink.sh` 放在同一目录即可使用。

命令行方式：

```powershell
# 交互式：选工程 → 选配置（没有 profiles.local 时直接粘贴目录路径）
build_telink.cmd

# 直接编译任意工程目录（第 2 个参数可选，默认自动选配置）
wsl -d Ubuntu-24.04 -e bash /mnt/d/你的目录/build_telink.sh "D:\work\工程\sdk" _TLKAPP_GENERAL_
```

## 新电脑部署

要求：已启用 WSL2，且 WSL 发行版名为 **`Ubuntu-24.04`**（脚本里默认使用这个名字）。
还需要一个干净的 Ubuntu 24.04 发行版：

```powershell
# 管理员 PowerShell 启用功能并重启（仅首次）
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Windows-Subsystem-Linux,VirtualMachinePlatform -All -NoRestart

# 安装/更新 WSL 运行时后，导入 Ubuntu 24.04 rootfs（默认 root 用户）
wsl --import Ubuntu-24.04 D:\WSL\Ubuntu-24.04 "<ubuntu-base-24.04.x-base-amd64.tar.gz 路径>" --version 2
```

### 推荐：免安装环境包（不用跑 5.6 GB 安装程序）

1. 拉取仓库并下载 Release 附件（两个分卷放到同一目录）

   ```powershell
   git clone https://github.com/rongdonghe778/telink-build-env
   gh release download v2025.2 -R rongdonghe778/telink-build-env -D D:\dl
   ```

   也可以在浏览器打开仓库的 Releases 页面手动下载两个 `part-*` 文件。

2. 在 WSL 中执行（自动装 `make`/`rsync`/32 位运行库，合并分卷解压到 `/root/TelinkIoTStudio` 并自检）

   ```powershell
   wsl -d Ubuntu-24.04 -e bash /mnt/d/telink-build-env/setup/install_toolchain_bundle.sh /mnt/d/dl
   ```

3. 打开 `TelinkBuild.exe` 使用。

Release 包内容：Eclipse 2025.2 + JRE + tc32（GCC 4.5）+ RDS V3.2.3 / V5.1.2 / V5.3.x 全套交叉工具链 +
`TelinkRDS2IDE` 转换器，解压后约 5.33 GB。

### 备选：从官方安装包安装

```powershell
wsl -d Ubuntu-24.04 -e bash /mnt/d/telink-build-env/setup/setup_wsl_telink.sh
```

脚本会下载并非交互安装官方 `Telink_IoT_Studio_2025.2_Installer.run`（约 5.6 GB）。

### 备选：整机迁移（连 WSL 系统一起搬）

```powershell
# 旧电脑
wsl --shutdown
wsl --export Ubuntu-24.04 D:\Ubuntu-24.04.tar
# 新电脑
wsl --import Ubuntu-24.04 D:\WSL\Ubuntu-24.04 D:\Ubuntu-24.04.tar --version 2
```

## 工作原理

1. GUI/脚本执行 `wsl -d Ubuntu-24.04 -e bash build_telink.sh <工程目录> <配置名>`
2. `rsync` 把源码同步到 WSL 内部 `/root/work/telink_<别名或哈希>/`（排除各配置构建目录和 `.o/.d`）
3. 只改 `.c/.h` → `make -j16 all` 增量；新增/删除源文件或改 `.cproject`/`.project` → Eclipse headless 全量重建
4. 编译后校验 post-build 产物，通过后把 `.bin / .elf / .lst / .map` 写回 Windows 工程的 `<配置>/`
   （旧 RDS 工程还会回写 `<配置>/output/*.bin`，其中 `_img_*.bin` 为合并镜像）

**兼容性处理**（全部只作用于 WSL 镜像，不改 Windows 源码）：

- 旧 RDS v3.2.3 工程：自动用 `TelinkRDS2IDE` 转换工程格式，选用 `RDS/V3.2.3` GCC 7.4；自动处理 `fw_check.sh` 与 `output/` 目录、bootloader 带入
- Linux 区分大小写：自动为大小写不一致的 `#include` 建立兼容软链接
- 打包脚本：自动统一 `.sh` 换行符/执行权限，并让 `add_head`/`add_tail`/合并脚本失败时退出非 0
- post-build 校验：检测 `ignored` 错误；按脚本类型校验 `HEADER V1.0` + CRC（应用）、`WXHY` + CRC（bootloader）、`img_*.bin` / `output/_img*.bin` 合并镜像

## 常见问题

- **Windows 工程目录里为什么只有最终产物？** 中间 `.o/.d` 和旧 IDE 生成的 `objdump.txt` 等留在 WSL 镜像里，不写回，避免污染工程目录，也保证增量编译速度。
- **会覆盖 Windows IDE 之前编出的文件吗？** 只有校验通过的产物才会覆盖同名 `.bin/.elf/.lst/.map`；校验失败时 Windows 原产物保持不变。
- **编译大概多快？** 增量通常几秒；全量（Eclipse headless 重建 makefile）约 20 秒～2 分钟，取决于工程大小。
- **路径不在 D 盘可以吗？** 可以，WSL 自动把各盘挂载为 `/mnt/c`、`/mnt/d`、`/mnt/e`…，GUI 会自动换算。
- **需要 USB 直通吗？** 不需要，编译在 WSL 内完成，烧录仍在 Windows 下用 BDT。
- **清理空间**：`wsl -d Ubuntu-24.04 -e bash /mnt/d/.../cleanup_wsl.sh`（加 `--mirrors` 连工程镜像一起清）；`wsl --shutdown` 可释放 WSL 占用的内存。

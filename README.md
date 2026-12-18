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
| `docs/deploy.md` | 新电脑部署详细指南：WSL 安装（两条路线）、环境包、验证、故障排查（英文版 `docs/deploy.en.md`） |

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
wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/你的目录/build_telink.sh "D:\work\工程\sdk" _TLKAPP_GENERAL_
```

## 新电脑部署

完整步骤（含 WSL 安装教程的两条路线、环境包、验证与故障排查）见 **[docs/deploy.md](docs/deploy.md)**。
最短路径（假设仓库在 `D:\telink-build-env`，分卷下载到 `D:\dl`）：

1. 安装 WSL2 + 名为 `Ubuntu-24.04` 的发行版：普通电脑执行 `wsl --install -d Ubuntu-24.04` 并按提示重启；
   商店被拦截（如 `已禁止(403)`）时走 [文档路线 B](docs/deploy.md)（启用功能并重启 → 装 WSL 运行时 MSI → 导入 Ubuntu rootfs）。
   另外把发行版默认用户设为 root（文档 A4 节），或手动命令都加 `-u root`（GUI 与 `build_telink.cmd` 已自带）。
2. 获取仓库并下载 Release 两个分卷（各约 1.03 GiB）：

   ```powershell
   git clone https://github.com/rongdonghe778/telink-build-env
   gh release download v2025.2 -R rongdonghe778/telink-build-env -D D:\dl
   ```

3. 在 WSL 里安装环境包（自动装依赖、合并分卷解压到 `/root/TelinkIoTStudio` 并自检）：

   ```powershell
   wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/telink-build-env/setup/install_toolchain_bundle.sh /mnt/d/dl
   ```

4. 双击 `TelinkBuild.exe` 开始编译。

环境包内容：Eclipse 2025.2 + JRE + tc32（GCC 4.5）+ RDS V3.2.3 / V5.1.2 / V5.3.x 全套交叉工具链 +
`TelinkRDS2IDE` 转换器，解压后约 5.33 GB。其他方式（官方安装包 `setup/setup_wsl_telink.sh`、整机迁移
`wsl --export/--import`）见 [docs/deploy.md](docs/deploy.md)。

## 远程编译（可选：没有文件环境的电脑也能编译）

如果不想每台电脑都装 WSL，可以把编译环境放在一台 Linux 服务器上：Windows 侧仍然用 IDE 写代码，
`TelinkBuild.exe` 通过 SSH 把改动同步到服务器编译，再把 `.bin/.elf/.lst/.map` 拉回本地工程目录。

- 服务器要求：x86_64 Linux（Ubuntu 24.04 最佳）、SSH 可登录、装好 Telink Linux 编译环境
  （用本仓库 Release 环境包或官方安装包都可）
- 推荐配置：4 GB 内存用 `jobs=3`、`jvm=-Xmx1200m -XX:MaxMetaspaceSize=512m`，避免 OOM
- 服务器目录布局（默认）：
  - `/home/ubuntu/TelinkIoTStudio` —— 编译环境
  - `/home/ubuntu/telink-build/remote/run.sh` —— 入口脚本（模板见 `server/remote_runner.sh`）
  - `/home/ubuntu/telink-build/remote/wd` —— 远端镜像目录
  - `/home/ubuntu/telink-build/work` —— 编译缓存
- 使用：`TelinkBuild.exe` 右上角点后端名可切换「本机 WSL / 远程服务器」；选远程服务器后，
  工程/配置选择和本机一致，点开始编译即可（首次同步上传整个工程，之后只传改动）
- 配置文件：`remote.json`（同目录，已 gitignore，模板 `remote.example.json`），包含
  `host / port / user / key / remote_dir / work / jobs / jvm`
- 命令行测试：`python remote.py --check` 检查连接与远端环境；`python remote.py <配置名> <本地工程目录>` 编译
- 已知限制：旧版 RDS 工程（post-build 调用 Windows 的 `bin_ota.exe`）暂不支持远程纯 Linux 编译

## 工作原理

1. GUI/脚本执行 `wsl -d Ubuntu-24.04 -u root -e bash build_telink.sh <工程目录> <配置名>`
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
- **清理空间**：`wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/.../cleanup_wsl.sh`（加 `--mirrors` 连工程镜像一起清）；`wsl --shutdown` 可释放 WSL 占用的内存。

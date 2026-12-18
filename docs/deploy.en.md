[简体中文](deploy.md) | [English](deploy.en.md)

# Deploying on a New Computer

This guide starts from a Windows machine **without WSL** and walks through preparing the Telink Linux
build environment. If the environment is already set up, just read the "Quick start" section of the
[README](../README.en.md).

## 0. Prerequisites

| Item | Requirement |
|---|---|
| OS | Windows 10 2004+ / Windows 11, 64-bit |
| Hardware | Virtualization enabled in BIOS/UEFI (Intel VT-x / AMD-V; usually on by default) |
| Privileges | An **elevated** PowerShell is needed only to enable WSL features the first time |
| Disk | At least 20 GB free on the target drive (WSL system + 5.33 GB extracted bundle + build caches) |
| Network | Access to GitHub (to download the ~2.2 GB environment bundle); or the alternative Telink official installer (5.6 GB) |
| Tools | `git` (optional, ZIP download also works); `gh` (optional, manual browser download also works) |

> All commands below run in **PowerShell**. We assume the repository lives at `D:\telink-build-env`
> (which WSL sees as `/mnt/d/telink-build-env`); adjust the path if you use another folder or drive.
> Other drives are `/mnt/e`, `/mnt/f`, etc. inside WSL.

## 1. Install WSL2 + Ubuntu 24.04

Try **Route A** first. If `wsl --install` fails (for example `403 forbidden` or the Store is blocked),
use **Route B**. Both routes produce the same result: a WSL2 distro named **`Ubuntu-24.04`**.

> The distro name must be `Ubuntu-24.04`: `TelinkBuild.exe`, `build_telink.cmd` and the commands in the
> docs all use this name.

### Route A: `wsl --install` (recommended for normal PCs)

**A1.** Open PowerShell as Administrator:

```powershell
wsl --install -d Ubuntu-24.04
```

This automatically enables "Windows Subsystem for Linux" and "Virtual Machine Platform", installs the
WSL runtime and downloads Ubuntu 24.04. Reboot when prompted.

**A2.** After rebooting, launch Ubuntu 24.04 from the Start menu once and create a Linux user and
password when prompted.

**A3.** Confirm it is WSL2:

```powershell
wsl -l -v
```

You should see `Ubuntu-24.04    Stopped    2`. If VERSION is 1, run `wsl --set-version Ubuntu-24.04 2`.

**A4.** Make root the default user (important):

The project keeps the build environment in `/root/TelinkIoTStudio` and project mirrors in `/root/work`,
so scripts need root. `wsl --install` creates a normal default user, so run inside Ubuntu:

```bash
sudo tee /etc/wsl.conf >/dev/null <<'EOF'
[user]
default=root
EOF
```

Then restart the distro from PowerShell and check:

```powershell
wsl --shutdown
wsl -d Ubuntu-24.04 -e id -u
```

Output `0` means success.

> Even without this step, `TelinkBuild.exe` and `build_telink.cmd` pass `-u root` themselves; however,
> with root as the default user every manual command in the docs works without adding `-u root`.

### Route B: manual install (`wsl --install` unavailable / Store blocked)

**B1.** In an elevated PowerShell, enable the two Windows features:

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Windows-Subsystem-Linux,VirtualMachinePlatform -All -NoRestart
```

**Then reboot** (Start menu → Restart; do not use Shut down + power on, since Fast Startup may skip
configuration). Without a reboot, importing fails with `HCS_E_SERVICE_NOT_AVAILABLE`.

**B2.** After rebooting, install the WSL runtime using either option:

```powershell
# Online
wsl --update --web-download

# Or offline MSI: download wsl.<version>.x64.msi from https://github.com/microsoft/WSL/releases, then
msiexec /i D:\dl\wsl.3.0.5.0.x64.msi
```

Run `wsl --version`; it should print the version numbers.

**B3.** Download an Ubuntu 24.04 rootfs (pick one; no need to extract):

- Aliyun mirror (minimal ubuntu-base, ~30 MB):
  `https://mirrors.aliyun.com/ubuntu-cdimage/ubuntu-base/releases/24.04/release/ubuntu-base-24.04.5-base-amd64.tar.gz`
- Tsinghua mirror, same path: `https://mirrors.tuna.tsinghua.edu.cn/ubuntu-cdimage/ubuntu-base/releases/24.04/release/`
- Or the official Ubuntu WSL rootfs:
  `https://cloud-images.ubuntu.com/wsl/releases/24.04/current/ubuntu-noble-wsl-amd64-wsl.rootfs.tar.gz`

**B4.** Import to drive D (all three arguments are required):

```powershell
New-Item -ItemType Directory -Force D:\WSL\Ubuntu-24.04 | Out-Null
wsl --import Ubuntu-24.04 D:\WSL\Ubuntu-24.04 "D:\dl\ubuntu-base-24.04.5-base-amd64.tar.gz" --version 2
wsl -l -v
```

The imported distro logs in as root by default, so no extra step is needed.

## 2. Get the repository

```powershell
cd D:\
git clone https://github.com/rongdonghe778/telink-build-env
```

Without git: on the repository page choose Code → Download ZIP and extract it to `D:\telink-build-env`
(the folder name does not matter).

## 3. Install the Linux build environment (pre-built bundle)

### 3.1 Download the Release assets (two parts, ~2.1 GB total)

Option 1 (`gh` CLI):

```powershell
gh release download v2025.2 -R rongdonghe778/telink-build-env -D D:\dl
```

Option 2 (browser): open
https://github.com/rongdonghe778/telink-build-env/releases/tag/v2025.2 and download
`TelinkIoTStudio-2025.2-linux-x64.tar.gz.part-00` and `...part-01` into the same folder (e.g. `D:\dl`).

### 3.2 Extract and install inside WSL

```powershell
wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/telink-build-env/setup/install_toolchain_bundle.sh /mnt/d/dl
```

The script will:

1. Switch apt sources to the Aliyun HTTP mirror and install `make`, `rsync`, `build-essential`,
   `ca-certificates`, `libc6:i386`, etc.
2. Join the two parts and extract to `/root/TelinkIoTStudio` (about 5.33 GB, takes a few minutes)
3. Run self-checks on each cross compiler

The output should end with:

```
自检: 4 / 4 个工具链可用
完成。现在可在 Windows 上打开 TelinkBuild.exe 编译工程。
```

### 3.3 Verify

```powershell
wsl -d Ubuntu-24.04 -u root -e /root/TelinkIoTStudio/RDS/V5.1.2/toolchains/nds32le-elf-mculib-v5f/bin/riscv32-elf-gcc --version
```

If it prints `riscv32-elf-gcc.gnu ... 10.3.0`, the environment is ready.

## 4. Start using it

1. Double-click `D:\telink-build-env\TelinkBuild.exe`
   (the exe is unsigned; if SmartScreen appears choose "More info → Run anyway")
2. On the Home page click 「自定义工程目录…」 (Custom project directory…) → choose or paste the project /
   SDK folder → pick a configuration → click 「开始编译」 (Start build)
3. For frequently used projects, copy `profiles.example` to `profiles.local` and add entries in the
   `"alias|D:\\path\\to\\sdk|default-config"` format; they will then appear on the Home page and in the
   `build_telink.cmd` menu (plain text / bash syntax; double the backslashes in paths; saving as UTF-8
   from Notepad works, CRLF is handled too)

## 5. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `wsl --install` returns `403 forbidden` / Store errors | Microsoft Store download path blocked by network or policy | Use Route B: manual MSI + rootfs import |
| `HCS_E_SERVICE_NOT_AVAILABLE` when importing/starting | Windows features enabled but not rebooted | Reboot and retry |
| `wsl --import` returns `Wsl/E_INVALIDARG` | Missing argument (the rootfs path) | Use `wsl --import <name> <install dir> <rootfs tar.gz> --version 2` |
| Script says root is required / permission denied | Default distro user is not root | Set `default=root` per A4 and `wsl --shutdown`, or add `-u root` to the command |
| apt reports `Certificate verification failed` / `No system certificates` | Minimal rootfs lacks `ca-certificates` while sources use https | The install scripts switch to the Aliyun HTTP mirror and install ca-certificates first; do the same if running steps manually |
| Build reports `make: not found` | Dependencies not fully installed (network interruption etc.) | Re-run `install_toolchain_bundle.sh` |
| GUI says distro `Ubuntu-24.04` not found | Distro has a different name | Check `wsl -l -v`; install using the name `Ubuntu-24.04`, or export/rename/re-import |
| Double-clicking the exe does nothing / blocked | SmartScreen prompt for unsigned exe | "More info → Run anyway" |

## 6. Alternative installation methods

- **Official installer**: `wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/telink-build-env/setup/setup_wsl_telink.sh`
  downloads the 5.6 GB `Telink_IoT_Studio_2025.2_Installer.run` automatically and installs it to
  `/root/TelinkIoTStudio`.
- **Whole-machine migration** (move the WSL system as well):
  ```powershell
  # Old computer
  wsl --shutdown
  wsl --export Ubuntu-24.04 D:\Ubuntu-24.04.tar
  # New computer
  wsl --import Ubuntu-24.04 D:\WSL\Ubuntu-24.04 D:\Ubuntu-24.04.tar --version 2
  ```

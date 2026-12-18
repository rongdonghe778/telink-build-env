[简体中文](README.md) | **English**

# Telink Linux Build (Edit in Windows IDE, Build in WSL)

Edit code with the Telink IDE on Windows, sync the project to WSL Ubuntu 24.04 with one click, compile it
with the Linux Telink IoT Studio 2025.2 toolchains, then copy the artifacts back into the Windows project
folder and flash with BDT as usual.

Building with the Windows cygwin/MSYS toolchain is slow (measured on a real project: full build
**6.5 minutes → 36 seconds, about 10× faster**). This repository packages that
"Windows editing + Linux building" workflow into a GUI and command-line tools.

## Features

- **GUI**: pick a project and configuration, live build log, stop button, one-click open of the output folder, recent-projects list
- **Automatic incremental / full builds**: `.c`/`.h` changes only → incremental `make -j16`; added/removed source files or changed project settings → automatic Eclipse headless full rebuild
- **Multiple Telink project types**: modern IoT Studio projects (B91/B91M, 751x, 752x, including `PARENT-n-PROJECT_LOC` linked-resource projects) and legacy RDS v3.2.3 projects (951x/921x, converted automatically inside the WSL mirror without touching the Windows source tree)
- **post-build failure protection**: errors swallowed by make's `-` prefix, a missing `HEADER V1.0` header/CRC tail, or a missing merged image are all treated as build failures — a raw binary is **never** copied back over your Windows project
- **No-install build environment**: the Release ships a pre-packed Linux IDE + full toolchain set (~2.1 GB compressed) that works as soon as it is extracted

## Repository layout

| File | Description |
|---|---|
| `TelinkBuild.exe` | Windows GUI (double-click to run) |
| `telink_gui.py` | GUI source (Python 3 + Tkinter, packaged into a single-file exe with PyInstaller) |
| `build_telink.sh` | Core script (runs inside WSL): sync → build → verify → copy back; also offers an interactive terminal menu |
| `build_telink.cmd` | Command-line launcher (double-click or call from cmd/PowerShell) |
| `profiles.example` | Example project presets; copy to `profiles.local` and fill in your local paths (not committed) |
| `setup/install_toolchain_bundle.sh` | New machine, no installer: downloads/extracts the Release environment bundle to `/root/TelinkIoTStudio` |
| `setup/setup_wsl_telink.sh` | New machine, alternative: install the Linux IDE from the official installer (~5.6 GB download) |
| `cleanup_wsl.sh` | Clean WSL temporary workspaces and apt cache (`--mirrors` also removes project mirrors) |

## Quick start (on a machine already set up as described below)

1. Double-click `TelinkBuild.exe`
2. On the Home page click 「自定义工程目录…」 (Custom project directory…), then choose or paste the project / SDK folder
   (the script locates `.project` automatically and lists the available configurations)
   - You can also add frequently used projects to `profiles.local` (format in `profiles.example`) so they show up in the list next time
3. Pick a configuration → click 「开始编译」 (Start build)
4. Artifacts are written to `<configuration>/` in the project; for legacy RDS projects the merged image is `<configuration>/output/_img*.bin`

> **Do not click Build in the Windows IDE** (turn off Build Automatically); use the Windows IDE for editing only.
> Only `TelinkBuild.exe` and `build_telink.sh` are required, placed in the same folder.

Command line:

```powershell
# Interactive: choose project → choose configuration (paste a folder path when no profiles.local exists)
build_telink.cmd

# Build any project folder directly (2nd argument optional; a default configuration is picked automatically)
wsl -d Ubuntu-24.04 -e bash /mnt/d/your-folder/build_telink.sh "D:\work\project\sdk" _TLKAPP_GENERAL_
```

## Setting up a new computer

Requirements: WSL2 enabled, and a WSL distribution named **`Ubuntu-24.04`** (the scripts use this name by default).
You also need a clean Ubuntu 24.04 distribution:

```powershell
# In an elevated PowerShell: enable the features and reboot (first time only)
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Windows-Subsystem-Linux,VirtualMachinePlatform -All -NoRestart

# After installing/updating the WSL runtime, import the Ubuntu 24.04 rootfs (logs in as root by default)
wsl --import Ubuntu-24.04 D:\WSL\Ubuntu-24.04 "<path to ubuntu-base-24.04.x-base-amd64.tar.gz>" --version 2
```

### Recommended: pre-built environment bundle (no need to run the 5.6 GB installer)

1. Clone the repository and download the Release assets (both parts into the same folder)

   ```powershell
   git clone https://github.com/rongdonghe778/telink-build-env
   gh release download v2025.2 -R rongdonghe778/telink-build-env -D D:\dl
   ```

   You can also open the repository's Releases page in a browser and download the two `part-*` files manually.

2. Run the installer script inside WSL (installs `make`/`rsync`/32-bit runtime libraries, joins the parts,
   extracts to `/root/TelinkIoTStudio` and runs self-checks)

   ```powershell
   wsl -d Ubuntu-24.04 -e bash /mnt/d/telink-build-env/setup/install_toolchain_bundle.sh /mnt/d/dl
   ```

3. Launch `TelinkBuild.exe` and start building.

Release bundle contents: Eclipse 2025.2 + JRE + tc32 (GCC 4.5) + RDS V3.2.3 / V5.1.2 / V5.3.x full cross
toolchains + `TelinkRDS2IDE` converter; about 5.33 GB after extraction.

### Alternative: install from the official installer

```powershell
wsl -d Ubuntu-24.04 -e bash /mnt/d/telink-build-env/setup/setup_wsl_telink.sh
```

The script downloads and non-interactively installs the official `Telink_IoT_Studio_2025.2_Installer.run` (~5.6 GB).

### Alternative: migrate the whole machine (move the WSL distro)

```powershell
# Old computer
wsl --shutdown
wsl --export Ubuntu-24.04 D:\Ubuntu-24.04.tar
# New computer
wsl --import Ubuntu-24.04 D:\WSL\Ubuntu-24.04 D:\Ubuntu-24.04.tar --version 2
```

## How it works

1. The GUI/script runs `wsl -d Ubuntu-24.04 -e bash build_telink.sh <project folder> <configuration>`
2. `rsync` mirrors the sources into the WSL filesystem at `/root/work/telink_<alias-or-hash>/` (excluding configuration output folders and `.o/.d` files)
3. Only `.c/.h` changed → incremental `make -j16 all`; source files added/removed or `.cproject`/`.project` changed → Eclipse headless full rebuild
4. After the build, post-build outputs are verified and then `.bin / .elf / .lst / .map` are copied back to `<configuration>/` in the Windows project
   (legacy RDS projects also get `<configuration>/output/*.bin` copied back, where `_img_*.bin` is the merged image)

**Compatibility handling** (applied only to the WSL mirror, never modifying Windows sources):

- Legacy RDS v3.2.3 projects: automatically converted to the IoT Studio format with `TelinkRDS2IDE` and built with `RDS/V3.2.3` GCC 7.4; `fw_check.sh`, the `output/` directory and the bootloader are handled automatically
- Linux is case-sensitive: compatible symlinks are created automatically for `#include`s whose case differs from the actual file names
- Packing scripts: `.sh` line endings and executable bits are normalized, and `add_head`/`add_tail`/merge scripts are made to exit non-zero on failure
- post-build verification: detects ignored errors; checks `HEADER V1.0` + CRC (application), `WXHY` + CRC (bootloader) and `img_*.bin` / `output/_img*.bin` merged images according to the script type in use

## FAQ

- **Why does the Windows project folder only contain final artifacts?** Intermediate `.o/.d` files and `objdump.txt` etc. from the old IDE build stay in the WSL mirror and are not copied back, keeping the project folder clean and incremental builds fast.
- **Will it overwrite files produced by the Windows IDE earlier?** Only verified artifacts overwrite the same-named `.bin/.elf/.lst/.map`; if verification fails, the existing Windows artifacts are left untouched.
- **How fast is a build?** Incremental builds usually take a few seconds; a full build (Eclipse headless regenerating makefiles) takes about 20 seconds to 2 minutes depending on project size.
- **Does my project have to be on drive D:?** No. WSL mounts every drive as `/mnt/c`, `/mnt/d`, `/mnt/e`, … and the GUI converts paths automatically.
- **Do I need USB passthrough?** No. Building happens inside WSL; flashing is still done on Windows with BDT.
- **Freeing disk space**: `wsl -d Ubuntu-24.04 -e bash /mnt/d/.../cleanup_wsl.sh` (add `--mirrors` to also remove project mirrors); `wsl --shutdown` releases the memory held by WSL.

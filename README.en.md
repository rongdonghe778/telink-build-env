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
| `docs/deploy.md` / `docs/deploy.en.md` | Detailed new-computer deployment guide: WSL setup (two routes), environment bundle, verification, troubleshooting |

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
wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/your-folder/build_telink.sh "D:\work\project\sdk" _TLKAPP_GENERAL_
```

## Setting up a new computer

See **[docs/deploy.en.md](docs/deploy.en.md)** for the complete guide (both WSL installation routes,
environment bundle, verification and troubleshooting). Shortest path (assuming the repo is at
`D:\telink-build-env` and the bundle parts were downloaded to `D:\dl`):

1. Install WSL2 with a distro named `Ubuntu-24.04`: on a normal PC run `wsl --install -d Ubuntu-24.04` and
   reboot when prompted; if the Store is blocked (e.g. `403 forbidden`), follow Route B in the guide
   (enable features + reboot → install the WSL runtime MSI → import the Ubuntu rootfs). Also make root the
   default user (section A4 of the guide), or add `-u root` to manual commands (the GUI and
   `build_telink.cmd` already pass it).
2. Get the repository and download the two Release parts (~1.03 GiB each):

   ```powershell
   git clone https://github.com/rongdonghe778/telink-build-env
   gh release download v2025.2 -R rongdonghe778/telink-build-env -D D:\dl
   ```

3. Install the environment bundle inside WSL (installs dependencies, joins the parts, extracts to
   `/root/TelinkIoTStudio` and runs self-checks):

   ```powershell
   wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/telink-build-env/setup/install_toolchain_bundle.sh /mnt/d/dl
   ```

4. Double-click `TelinkBuild.exe` and start building.

The bundle contains Eclipse 2025.2 + JRE + tc32 (GCC 4.5) + RDS V3.2.3 / V5.1.2 / V5.3.x full cross
toolchains + the `TelinkRDS2IDE` converter; about 5.33 GB after extraction. Other methods (official
installer `setup/setup_wsl_telink.sh`, whole-machine migration via `wsl --export/--import`) are covered in
[docs/deploy.en.md](docs/deploy.en.md).

## Remote build (optional: compile without a local WSL setup)

If you do not want to install WSL on every machine, put the build environment on a Linux server. Edit
code in the Windows IDE as usual; `TelinkBuild.exe` syncs changes to the server over SSH, builds there,
and pulls `.bin/.elf/.lst/.map` back into the local project folder.

- Server requirements: x86_64 Linux (Ubuntu 24.04 preferred), reachable over SSH, with the Telink Linux
  build environment installed (the Release bundle or the official installer both work)
- Suggested settings for 4 GB RAM: `jobs=3`, `jvm=-Xmx1200m -XX:MaxMetaspaceSize=512m` (avoid OOM)
- Default server layout:
  - `/home/ubuntu/TelinkIoTStudio` — build environment
  - `/home/ubuntu/telink-build/remote/run.sh` — entry script (template: `server/remote_runner.sh`)
  - `/home/ubuntu/telink-build/remote/wd` — remote mirror of the project
  - `/home/ubuntu/telink-build/work` — build cache
- Usage: click the backend name in the top-right corner of `TelinkBuild.exe` to switch between
  "Local WSL" and "Remote server"; project/configuration selection is the same, click Build. The first
  sync uploads the whole project; later builds only transfer changed files.
- Settings file: `remote.json` (same folder, gitignored, template `remote.example.json`) with
  `host / port / user / key / remote_dir / work / jobs / jvm`
- CLI checks: `python remote.py --check`, `python remote.py <config> <local project dir>`
- Known limitation: legacy RDS projects whose post-build calls the Windows `bin_ota.exe` are not yet
  supported for pure-Linux remote builds

## How it works

1. The GUI/script runs `wsl -d Ubuntu-24.04 -u root -e bash build_telink.sh <project folder> <configuration>`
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
- **Freeing disk space**: `wsl -d Ubuntu-24.04 -u root -e bash /mnt/d/.../cleanup_wsl.sh` (add `--mirrors` to also remove project mirrors); `wsl --shutdown` releases the memory held by WSL.

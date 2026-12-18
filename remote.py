# -*- coding: utf-8 -*-
"""
远程编译客户端（Windows 侧，供 TelinkBuild.exe 使用，也可命令行测试）：
  remote.py --check                      检查服务器连接与编译环境
  remote.py <配置名> <本地工程目录>       同步源码 → 服务器编译 → 回传产物

流程：
 1. 读 remote.json（同目录或 %APPDATA%\\TelinkBuild\\）
 2. `find` 取服务器上已有文件清单，与本地按 (大小, mtime) 比对出差异（首次全量约 4~5 MB 压缩包，之后只传改动）
 3. 把差异打包 tar.gz，经 SSH stdin 传到服务器解压到 remote/wd
 4. 上传最新 build_telink.sh 到服务器 tools/，执行远程模式编译（输出实时回显）
 5. 把 <配置>/*.bin|elf|lst|map（含 output/*.bin）拉回本地本地工程 <配置>/ 目录
"""
import os
import re
import io
import sys
import json
import time
import fnmatch
import tarfile
import subprocess

def _app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))

APP_DIR = _app_dir()
SCRIPT_PATH = os.path.join(APP_DIR, "build_telink.sh")
REMOTE_CFG_LOCAL = os.path.join(APP_DIR, "remote.json")
REMOTE_CFG_USER = os.path.join(os.environ.get("APPDATA") or APP_DIR, "TelinkBuild", "remote.json")
CMD_NO_WIN = 0x08000000 if os.name == "nt" else 0
EXCL_DIRS = {".git", ".metadata", ".settings", "__pycache__"}
EXCL_FILE_PATTERNS = [
    # 注意：*.a 是工程依赖的预编译库（例如 tlklib/lib），必须同步，不能排除
    "*.o", "*.d", "*.elf", "*.lst", "*.map", "*.bin", "*.hex", "*.axf",
    "*.log", "*.tmp", "*.swp", "*.orig", "*.rej", "*.zip", "*.tar", "*.gz",
    "*.7z", "*.rar", "*.pdf", "*.doc", "*.docx", "*.xls", "*.xlsx",
]


def out(s=""):
    print(s, flush=True)


def load_cfg():
    """remote.json 存在则覆盖；否则使用内置的本机远程服务器配置（可用同目录或 %APPDATA%\\TelinkBuild\\remote.json 覆盖）"""
    cfg = {"host": "122.51.230.114", "port": 22, "user": "ubuntu",
           "key": "~/.ssh/telink_build_ed25519", "home": "/home/ubuntu",
           "remote_dir": "/home/ubuntu/telink-build/remote",
           "work": "/home/ubuntu/telink-build/work", "jobs": 3,
           "jvm": "-Xmx1200m -XX:MaxMetaspaceSize=512m"}
    for p in (REMOTE_CFG_LOCAL, REMOTE_CFG_USER):
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and d.get("host"):
                cfg.update(d)
            break
        except Exception:
            continue
    return cfg


def ssh_argv(cfg, remote_cmd):
    key = os.path.expanduser(os.path.expandvars(str(cfg.get("key") or "~/.ssh/telink_build_ed25519")))
    return ["ssh", "-i", key, "-p", str(cfg.get("port") or 22),
            "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
            "-o", "ServerAliveInterval=30", "-o", "StrictHostKeyChecking=accept-new",
            "-l", str(cfg.get("user") or "ubuntu"), str(cfg["host"]), remote_cmd]


def remote_paths(cfg):
    home = str(cfg.get("home") or "/home/ubuntu").rstrip("/")
    base = str(cfg.get("remote_dir") or (home + "/telink-build/remote")).rstrip("/")
    return home, base


def run_stream(cfg, remote_cmd, stdin_data=None, echo=True, timeout=None):
    """执行一条远程命令，stdout 实时回显，返回 (rc, 全部输出)"""
    p = subprocess.Popen(ssh_argv(cfg, remote_cmd), stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         creationflags=CMD_NO_WIN)
    if stdin_data is not None:
        try:
            p.stdin.write(stdin_data)
            p.stdin.close()
        except Exception:
            pass
    lines = []
    for raw in iter(p.stdout.readline, b""):
        s = raw.decode("utf-8", "replace").rstrip("\r\n")
        lines.append(s)
        if echo:
            out("  " + s)
    p.wait(timeout)
    return p.returncode, "\n".join(lines)


def check(cfg):
    home, base = remote_paths(cfg)
    ide = str(cfg.get("ide") or (home + "/TelinkIoTStudio"))
    script = (
        f'echo "user=$(id -un) host=$(hostname)"; '
        f'[ -x "{ide}/TelinkIoTStudio" ] && echo "IDE_OK" || echo "IDE_MISSING"; '
        f'ls "{ide}/RDS" 2>/dev/null | tr "\\n" " "; echo; '
        f'[ -f "{base}/run.sh" ] && echo "RUNNER_OK" || echo "RUNNER_MISSING"; '
        f'echo "kernel=$(uname -r) mem=$(free -m | awk \'/Mem:/{{print $2}}\')MB"'
    )
    rc, txt = run_stream(cfg, script, echo=True)
    ok = rc == 0 and "IDE_OK" in txt and "RUNNER_OK" in txt
    out("REMOTE_CHECK_OK" if ok else "REMOTE_CHECK_FAIL")
    return ok


# 工程里需要随源码一起同步的 .bin/.hex 等「资源二进制」目录（不是编译产物）
KEEP_BIN_DIR_HINTS = ("boot_loader", "bootloader", "/dsp/", "dsp/bin", "/flash/",
                      "/prebuilt", "/binary", "/bin/",
                      # 751x 系列的 controller 固件（controller/controller.bin）与 boot_loader 一样是初始资源
                      "/controller/", "controller/controller.bin")


def _is_keep_bin(rel):
    low = ("/" + rel).lower()
    return any(h in low for h in KEEP_BIN_DIR_HINTS)


def _excluded(rel):
    parts = rel.split("/")
    if any(p in EXCL_DIRS or p.startswith(".") for p in parts[:-1]):
        return True
    low = parts[-1].lower()
    if low == "makefile" or low.endswith(".mk"):
        return True
    # 注意：工程自带的 .sh（如 merge_bin_new.sh / fw_check.sh）必须同步，不能排除；
    # 只有本工具自己上传到服务器的 build_telink.sh 由 upload_script() 单独维护
    if low == "build_telink.sh":
        return True
    # boot_loader/dsp 等目录里的 .bin 是初始固件资源，必须同步
    if low.endswith((".bin", ".hex")) and _is_keep_bin(rel):
        return False
    # 构建配置输出目录（如 _TLKAPP_GENERAL_/、recording_card/、boot_loader/ 等）整体跳过
    if len(parts) > 1 and parts[0].startswith("_"):
        return True
    return any(fnmatch.fnmatch(low, p) for p in EXCL_FILE_PATTERNS)


def _local_files(root):
    files = {}
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in EXCL_DIRS and not d.startswith(".")]
        for f in fn:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, root).replace("\\", "/")
            if _excluded(rel):
                continue
            try:
                st = os.stat(p)
                files[rel] = (st.st_size, st.st_mtime)
            except OSError:
                pass
    return files


def _remote_files(cfg, wd):
    rc, txt = run_stream(cfg, f"cd {wd} 2>/dev/null && find . -type f -printf '%P|%s|%T@\\n' | head -200000; echo LIST_END",
                         echo=False)
    files = {}
    for line in txt.splitlines():
        if line.strip() == "LIST_END":
            break
        parts = line.split("|")
        if len(parts) == 3:
            try:
                files[parts[0]] = (int(parts[1]), float(parts[2]))
            except ValueError:
                pass
    return files


def sync(cfg, wd, local_dir, first_print=True):
    t0 = time.time()
    remote = _remote_files(cfg, wd)
    loc = _local_files(local_dir)
    upload = [r for r, (sz, mt) in loc.items()
              if r not in remote or remote[r][0] != sz or abs(remote[r][1] - mt) > 2]
    delete = [r for r in remote if r not in loc]
    out("  本地 %d 个文件，服务器已有 %d 个；需上传 %d，需删除 %d（扫描 %.1fs）"
        % (len(loc), len(remote), len(upload), len(delete), time.time() - t0))
    if upload:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=1) as tf:
            for rel in upload:
                p = os.path.join(local_dir, rel)
                try:
                    ti = tf.gettarinfo(p, arcname=rel)
                    ti.mtime = int(loc[rel][1])
                    with open(p, "rb") as f:
                        tf.addfile(ti, f)
                except OSError:
                    pass
        data = buf.getvalue()
        out("  差异包 %.2f MB，上传中…" % (len(data) / 1048576.0))
        rc, _ = run_stream(cfg, "cat > /tmp/tl_diff.tgz", data, echo=False)
        if rc != 0:
            out("✘ 上传差异包失败")
            return False
        out("  上传完成 %.1fs" % (time.time() - t0))
    else:
        data = b""
        # 无上传内容：清空旧包，避免上次遗留被重复解压
        run_stream(cfg, "rm -f /tmp/tl_diff.tgz", echo=False)
    dl = "\n".join(delete)
    script = (
        "set -e\n"
        f"mkdir -p {wd} && cd {wd}\n"
        "if [ -s /tmp/tl_diff.tgz ]; then tar -xzf /tmp/tl_diff.tgz && rm -f /tmp/tl_diff.tgz; fi\n"
        "cat > /tmp/tl_del.txt <<'TLDEL'\n" + dl + "\nTLDEL\n"
        "while IFS= read -r f; do [ -n \"$f\" ] && rm -f -- \"$f\"; done < /tmp/tl_del.txt\n"
        "rm -f /tmp/tl_del.txt\n"
        "echo SYNC_OK\n"
    )
    rc, txt = run_stream(cfg, "bash -s", script.encode(), echo=False)
    if rc != 0 or "SYNC_OK" not in txt:
        out("✘ 同步失败：" + txt[-200:])
        return False
    return True


def upload_script(cfg, base):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(SCRIPT_PATH, arcname="build_telink.sh")
    script = (
        f"mkdir -p {base}/tools && cd {base}/tools && cat > /tmp/tl_tools.tgz "
        f"&& tar -xzf /tmp/tl_tools.tgz && chmod +x build_telink.sh && rm -f /tmp/tl_tools.tgz && echo TOOLS_OK\n"
    )
    p = subprocess.Popen(ssh_argv(cfg, "bash -s"), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, creationflags=CMD_NO_WIN)
    p.stdin.write(script.encode())
    p.stdin.write(buf.getvalue())
    p.stdin.close()
    txt = p.stdout.read().decode("utf-8", "replace")
    p.wait()
    return p.returncode == 0 and "TOOLS_OK" in txt


def build(cfg, base, wd, cfg_name):
    home = str(cfg.get("home") or "/home/ubuntu").rstrip("/")
    ide = str(cfg.get("ide") or (home + "/TelinkIoTStudio"))
    work = str(cfg.get("work") or (home + "/telink-build/work"))
    jobs = str(cfg.get("jobs") or 3)
    jvm = str(cfg.get("jvm") or "-Xmx1200m -XX:MaxMetaspaceSize=512m")
    log = base + "/build.log"
    env = ("export TELINK_ALLOW_NONROOT=1 TELINK_IDE=%s TELINK_WORK=%s TELINK_JOBS=%s "
           "TELINK_ECL_JVM='%s' TELINK_BUILDLOG=%s;" % (ide, work, jobs, jvm, log))
    cmd = (f"cd {base} && {env} bash {base}/run.sh {wd} {cfg_name} {base}/tools/build_telink.sh 2>&1 | tee /tmp/tl_build_out.txt; "
           f"rc=${{PIPESTATUS[0]}}; echo RC=$rc; exit $rc")
    rc, txt = run_stream(cfg, cmd)
    m = re.search(r"^RC=(\d+)", txt, re.M)
    return int(m.group(1)) if m else rc, txt


def fetch(cfg, wd, cfg_name, local_dir):
    """服务端把 <配置>/ 的最终产物（*.bin/elf/lst/map 及 output/*.bin）打成一个 tar 流一次传回"""
    sub = "%s/%s" % (wd, cfg_name)
    dest = os.path.join(local_dir, cfg_name)
    os.makedirs(dest, exist_ok=True)
    got = []
    cmd = (f"cd {sub} 2>/dev/null && tar --ignore-failed-read -cf - *.bin *.elf *.lst *.map 2>/dev/null; "
           f"[ -d output ] && tar --ignore-failed-read -rf /tmp/tl_out.tar output/*.bin 2>/dev/null && cat /tmp/tl_out.tar && rm -f /tmp/tl_out.tar")
    # 用两步更稳妥：先服务端打完整包，再 cat 回本地
    cmd = (f"cd {sub} 2>/dev/null && {{ tar --ignore-failed-read -chf - *.bin *.elf *.lst *.map $( [ -d output ] && echo output/*.bin ) 2>/dev/null; }}")
    p = subprocess.Popen(ssh_argv(cfg, cmd), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    data = p.stdout.read()
    p.wait()
    if p.returncode == 0 and data:
        try:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tf:
                for m in tf.getmembers():
                    if not m.isfile():
                        continue
                    rel = m.name.replace("./", "", 1)
                    if rel.startswith("/") or ".." in rel.split("/"):
                        continue
                    fp = os.path.join(dest, rel.replace("/", os.sep))
                    os.makedirs(os.path.dirname(fp), exist_ok=True)
                    with open(fp, "wb") as f:
                        f.write(tf.extractfile(m).read())
                    got.append((rel, m.size))
        except tarfile.TarError:
            pass
    return dest, got


def main():
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    cfg = load_cfg()
    if not cfg.get("host"):
        out("错误：未配置 remote.json（见 README 远程编译章节）")
        return 2
    if "--check" in sys.argv:
        return 0 if check(cfg) else 1
    if len(argv) < 2:
        out("用法: remote.py <配置名> <本地工程目录>")
        return 2
    cfg_name, local_dir = argv[0], os.path.abspath(argv[1])
    if not os.path.isdir(local_dir):
        out("错误：目录不存在 %s" % local_dir)
        return 2
    home, base = remote_paths(cfg)
    wd = base + "/wd"
    t0 = time.time()
    cfg_short = cfg_name
    out("[1/4] 同步源码到远程服务器 %s" % cfg["host"])
    if not sync(cfg, wd, local_dir):
        return 1
    out("[2/4] 上传编译脚本")
    if not upload_script(cfg, base):
        out("✘ 上传脚本失败")
        return 1
    out("[3/4] 服务器编译（配置 %s）" % cfg_name)
    out("─" * 72)
    rc, txt = build(cfg, base, wd, cfg_name)
    out("─" * 72)
    out("[4/4] 回传产物到本地工程")
    dest, got = fetch(cfg, wd, cfg_name, local_dir)
    for rel, sz in got:
        out("  ✓ %-40s %9d 字节" % (rel, sz))
    out("产物目录: %s" % dest)
    if rc == 0:
        out("✔ 编译成功  总耗时 %ds" % (time.time() - t0))
        return 0
    out("✘ 编译失败（rc=%d），详情见服务器 %s" % (rc, base + "/build.log"))
    return 1


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""
泰凌固件编译工具（图形界面 v2：首页 + 编译页）
- 首页：大卡片入口 + 最近工程/预设工程列表（类似 IDE 的欢迎页）
- 编译页：选工程/配置 → 实时日志 → 成功后一键打开产物目录
- 后台调用 WSL 里的 build_telink.sh，记录最近编译历史到 %APPDATA%
"""
import os
import re
import sys
import json
import time
import queue
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

DISTRO = "Ubuntu-24.04"
APP_TITLE = "泰凌固件编译工具"
HAS_WSL = True   # 运行环境是否有 WSL（远程模式下不需要）
CMD_NO_WIN = 0x08000000 if os.name == "nt" else 0
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

def win_to_wsl(path):
    p = os.path.abspath(path).replace("\\", "/")
    if len(p) > 2 and p[1] == ":":
        return "/mnt/" + p[0].lower() + p[2:]
    return p

def wsl_to_win(path):
    m = re.match(r"^/mnt/([A-Za-z])/(.*)$", path.strip())
    if m:
        return m.group(1).upper() + ":\\" + m.group(2).replace("/", "\\")
    return path

APP_DIR = app_dir()
SH_WSL = win_to_wsl(os.path.join(APP_DIR, "build_telink.sh"))
CLEAN_WSL = win_to_wsl(os.path.join(APP_DIR, "cleanup_wsl.sh"))
RECENT_DIR = os.path.join(os.environ.get("APPDATA") or APP_DIR, "TelinkBuild")
RECENT_FILE = os.path.join(RECENT_DIR, "recent.json")

C_BG = "#f3f4f6"
C_CARD = "#ffffff"
C_BORDER = "#e5e7eb"
C_DARK = "#0f172a"
C_MUTED = "#6b7280"
C_ACCENT = "#2563eb"
C_OK = "#15803d"
C_ERR = "#b91c1c"
C_WARN = "#b45309"

def run_wsl_script(script, args=(), timeout=60):
    cmd = ["wsl", "-d", DISTRO, "-u", "root", "-e", "bash", script] + list(args)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=CMD_NO_WIN)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:
        return 1, "", str(e)

def run_wsl(args=(), timeout=60):
    return run_wsl_script(SH_WSL, args, timeout)

def remote_mode():
    """是否远程服务器模式：环境变量 TELINK_REMOTE 优先，其次 %APPDATA%\\TelinkBuild\\mode.txt（=remote）"""
    ev = os.environ.get("TELINK_REMOTE")
    if ev == "1":
        return True
    if ev == "0":
        return False
    try:
        mf = os.path.join(RECENT_DIR, "mode.txt")
        if os.path.isfile(mf):
            return open(mf, "r", encoding="utf-8").read().strip() == "remote"
    except Exception:
        pass
    return False

def builtin_remote_cfg():
    """内置的远程服务器配置（本机使用）：可通过同目录 remote.json 覆盖"""
    cfg = {"host": "122.51.230.114", "port": 22, "user": "ubuntu",
           "key": "~/.ssh/telink_build_ed25519", "home": "/home/ubuntu",
           "remote_dir": "/home/ubuntu/telink-build/remote",
           "work": "/home/ubuntu/telink-build/work", "jobs": 3,
           "jvm": "-Xmx1200m -XX:MaxMetaspaceSize=512m"}
    for p in (os.path.join(APP_DIR, "remote.json"), os.path.join(RECENT_DIR, "remote.json")):
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and d.get("host"):
                cfg.update(d)
            break
        except Exception:
            continue
    return cfg

def load_recent():
    try:
        with open(RECENT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []

def save_recent(lst):
    try:
        os.makedirs(RECENT_DIR, exist_ok=True)
        with open(RECENT_FILE, "w", encoding="utf-8") as f:
            json.dump(lst[:15], f, ensure_ascii=False, indent=2)
    except Exception:
        pass

def dir_from_clipboard(root):
    """从剪贴板取目录路径（支持 Listary 复制路径 / 资源管理器地址栏 / 带引号 / file:///）"""
    raw = ""
    for typ in ("UTF8_STRING", "STRING"):
        try:
            raw = root.clipboard_get(type=typ)
            if raw:
                break
        except Exception:
            pass
    if not raw:
        try:
            raw = root.clipboard_get()
        except Exception:
            raw = ""
    cand = ""
    for line in raw.splitlines():
        s = line.strip().strip('"').strip("'")
        if not s:
            continue
        if s.lower().startswith("file:///"):
            s = s[8:].replace("/", "\\")
        if os.path.isdir(s):
            return s
        if not cand:
            cand = s
    return cand

class DirPicker(tk.Toplevel):
    """自绘目录选择器：顶部路径栏可直接粘贴/输入，下方双击浏览子目录"""
    def __init__(self, parent, initial=None, title="选择工程目录 / SDK 目录"):
        super().__init__(parent)
        self._root = parent
        self.title(title)
        self.geometry("780x520")
        self.minsize(640, 420)
        self.configure(bg=C_BG)
        self.transient(parent)
        self.result = None
        self.cur = ""

        start = initial if initial and os.path.isdir(initial) else (
            os.environ.get("USERPROFILE") or "C:\\")

        top = tk.Frame(self, bg=C_BG)
        top.pack(fill="x", padx=10, pady=10)
        tk.Label(top, text="路径", bg=C_BG).pack(side="left")
        self.var = tk.StringVar(value=start)
        self.ent = ttk.Entry(top, textvariable=self.var)
        self.ent.pack(side="left", fill="x", expand=True, padx=(6, 6))
        self.ent.bind("<Return>", lambda e: self.go(self.var.get()))
        self.ent.bind("<Button-3>", self._entry_menu)
        ttk.Button(top, text="转到", command=lambda: self.go(self.var.get())).pack(side="left")
        ttk.Button(top, text="↑ 上级", command=self.up).pack(side="left", padx=(6, 0))
        ttk.Button(top, text="📋 粘贴路径", command=self.paste).pack(side="left", padx=(6, 0))

        mid = tk.Frame(self, bg=C_BG)
        mid.pack(fill="both", expand=True, padx=10)
        self.lst = tk.Listbox(mid, activestyle="none", font=("Microsoft YaHei UI", 10),
                              bg="white", fg="#111827", selectbackground=C_ACCENT,
                              selectforeground="white", relief="flat",
                              highlightthickness=1, highlightbackground=C_BORDER)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.lst.yview)
        self.lst.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.lst.pack(side="left", fill="both", expand=True)
        self.lst.bind("<Double-1>", self._enter_sel)
        self.lst.bind("<Return>", self._enter_sel)

        bot = tk.Frame(self, bg=C_BG)
        bot.pack(fill="x", padx=10, pady=10)
        self.lbl = tk.Label(bot, text="", bg=C_BG, fg=C_MUTED, font=("Microsoft YaHei UI", 9))
        self.lbl.pack(side="left")
        ttk.Button(bot, text="取消", command=self.destroy).pack(side="right")
        tk.Button(bot, text="✔ 使用此目录", command=self.ok, bg=C_ACCENT, fg="white",
                  activebackground="#1d4ed8", activeforeground="white", relief="flat", bd=0,
                  font=("Microsoft YaHei UI", 10, "bold"), padx=14, pady=6,
                  cursor="hand2").pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.go(start)
        self.after(80, self._focus_entry)
        self.wait_visibility()
        self.grab_set()

    def _focus_entry(self):
        try:
            self.ent.focus_set()
            self.ent.selection_range(0, "end")
            self.ent.icursor("end")
        except Exception:
            pass

    @staticmethod
    def _clean(s):
        s = (s or "").strip().strip('"').strip("'")
        if s.lower().startswith("file:///"):
            s = s[8:].replace("/", "\\")
        if not s:
            return ""
        try:
            return os.path.normpath(os.path.expandvars(s))
        except Exception:
            return s

    def go(self, path):
        p = self._clean(path)
        if not p or not os.path.isdir(p):
            self.lbl.config(text="目录不存在：" + (p or str(path)), fg=C_ERR)
            return
        self.cur = p
        self.var.set(p)
        try:
            names = sorted([n for n in os.listdir(p) if os.path.isdir(os.path.join(p, n))],
                           key=str.lower)
        except Exception as e:
            names = []
            self.lbl.config(text="无法读取目录：" + str(e), fg=C_ERR)
            return
        self.lst.delete(0, "end")
        for n in names:
            self.lst.insert("end", n)
        self.lbl.config(text="%d 个子文件夹（双击进入；点“✔ 使用此目录”确认当前路径）" % len(names), fg=C_MUTED)

    def up(self):
        parent = os.path.dirname(self.cur)
        if parent and parent != self.cur:
            self.go(parent)

    def _enter_sel(self, event=None):
        sel = self.lst.curselection()
        if sel:
            self.go(os.path.join(self.cur, self.lst.get(sel[0])))

    def paste(self):
        p = dir_from_clipboard(self._root)
        if not p:
            self.lbl.config(text="剪贴板里没有路径文字（可在 Listary 里“复制路径”后再点粘贴）", fg=C_ERR)
            return
        self.go(p)

    def _entry_menu(self, event):
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="粘贴并转到", command=self.paste)
        m.add_command(label="全选", command=lambda: self.ent.selection_range(0, "end"))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def ok(self):
        p = self._clean(self.var.get())
        if not p or not os.path.isdir(p):
            self.lbl.config(text="目录不存在：" + (p or self.var.get()), fg=C_ERR)
            return
        self.result = p
        self.destroy()

class App:
    def __init__(self, root):
        self.root = root
        self.projects = []
        self.mode = "profile"      # profile | custom
        self.custom_path = ""
        self.proc = None
        self.q = queue.Queue()
        self.t0 = 0.0
        self.was_ok = False
        self.copyback = ""
        self.reader = None
        self.last_build_cfg = ""
        self._tree_meta = {}

        root.title(APP_TITLE)
        root.geometry("1000x760")
        root.minsize(900, 640)
        root.configure(bg=C_BG)
        try:
            root.option_add("*Font", ("Microsoft YaHei UI", 10))
        except Exception:
            pass
        try:
            st = ttk.Style()
            if "vista" in st.theme_names():
                st.theme_use("vista")
            st.configure("Treeview", rowheight=30)
            st.configure("Treeview.Heading", font=("Microsoft YaHei UI", 10, "bold"))
        except Exception:
            pass

        self.remote = remote_mode()
        self._build_home()
        self._build_page()
        self._update_backend_ui()
        self.load_projects(silent=True)
        self.refresh_home()
        self.show_home()
        self._poll_queue()

    # ================================================================ 首页
    def _build_home(self):
        self.page_home = tk.Frame(self.root, bg=C_BG)

        bar = tk.Frame(self.page_home, bg=C_DARK)
        bar.pack(fill="x")
        tk.Label(bar, text=APP_TITLE, bg=C_DARK, fg="white",
                 font=("Microsoft YaHei UI", 16, "bold")).pack(side="left", padx=18, pady=14)
        self.lbl_home_sub = tk.Label(bar, text="Windows IDE 写代码  →  WSL Ubuntu 编译  →  产物自动写回工程",
                 bg=C_DARK, fg="#9ca3af", font=("Microsoft YaHei UI", 10))
        self.lbl_home_sub.pack(side="left")
        self.btn_backend = tk.Button(bar, text="", command=self.toggle_backend, bg="#1e293b", fg="white",
                                     activebackground="#334155", activeforeground="white", relief="flat", bd=0,
                                     font=("Microsoft YaHei UI", 9), padx=10, pady=4, cursor="hand2")
        self.btn_backend.pack(side="right", padx=(0, 14), pady=10)

        wrap = tk.Frame(self.page_home, bg=C_BG)
        wrap.pack(fill="both", expand=True, padx=36, pady=(26, 16))

        tk.Label(wrap, text="开始", bg=C_BG, fg=C_DARK,
                 font=("Microsoft YaHei UI", 13, "bold")).pack(anchor="w")
        grid = tk.Frame(wrap, bg=C_BG)
        grid.pack(fill="x", pady=(10, 20))
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        if remote_mode():
            cards = [
                ("📁", "打开工程", "选择预设工程和配置，进入编译页面", self.goto_build_page),
                ("📂", "自定义工程目录…", "弹出目录选择器（顶部路径栏可直接粘贴路径，自动找 .project）", self.home_choose_custom),
                ("🔄", "刷新工程列表", "重新读取 PROFILES 里的预设工程", self.home_refresh),
                ("🌐", "检查远程服务器", "测试 SSH 连接与远端编译环境（远程服务器模式）", self.home_check_remote),
            ]
        else:
            cards = [
                ("📁", "打开工程", "选择预设工程和配置，进入编译页面", self.goto_build_page),
                ("📂", "自定义工程目录…", "弹出目录选择器（顶部路径栏可直接粘贴路径，自动找 .project）", self.home_choose_custom),
                ("🔄", "刷新工程列表", "重新读取 PROFILES 里的预设工程", self.home_refresh),
                ("🧹", "清理 WSL 旧缓存", "删除早期实验目录和 apt 缓存（不影响当前镜像）", self.home_cleanup),
            ]
        self.cards = cards
        for i, (icon, title, sub, cmd) in enumerate(cards):
            self._make_card(grid, i // 2, i % 2, icon, title, sub, cmd)

        row = tk.Frame(wrap, bg=C_BG)
        row.pack(fill="x")
        tk.Label(row, text="最近工程 / 预设工程", bg=C_BG, fg=C_DARK,
                 font=("Microsoft YaHei UI", 12, "bold")).pack(side="left")
        self.lbl_home_hint = tk.Label(row, text="双击打开", bg=C_BG, fg=C_MUTED,
                                      font=("Microsoft YaHei UI", 9))
        self.lbl_home_hint.pack(side="right")

        tf = tk.Frame(wrap, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        tf.pack(fill="both", expand=True, pady=(8, 12))
        self.tree = ttk.Treeview(tf, columns=("name", "path", "cfg", "last"),
                                 show="headings", selectmode="browse")
        for col, text, w, stretch in (
            ("name", "工程", 130, False),
            ("path", "路径", 430, True),
            ("cfg", "配置", 140, False),
            ("last", "最近编译", 170, False),
        ):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=w, anchor="w", stretch=stretch)
        self.tree.tag_configure("odd", background="#f9fafb")
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", self.open_tree_selection)
        self.tree.bind("<Return>", self.open_tree_selection)

        self.lbl_home_status = tk.Label(wrap, text="", bg=C_BG, fg=C_MUTED,
                                        font=("Microsoft YaHei UI", 9), anchor="w")
        self.lbl_home_status.pack(fill="x")

    def _make_card(self, parent, r, c, icon, title, sub, cmd):
        card = tk.Frame(parent, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        card.grid(row=r, column=c, sticky="nsew", padx=(0, 12) if c == 0 else (12, 0), pady=6)
        inner = tk.Frame(card, bg=C_CARD)
        inner.pack(fill="both", expand=True, padx=16, pady=12)
        l1 = tk.Label(inner, text=icon + "  " + title, bg=C_CARD, fg="#111827",
                      font=("Microsoft YaHei UI", 11, "bold"), anchor="w")
        l1.pack(anchor="w")
        l2 = tk.Label(inner, text=sub, bg=C_CARD, fg=C_MUTED,
                      font=("Microsoft YaHei UI", 9), anchor="w")
        l2.pack(anchor="w", pady=(4, 0))

        def on_enter(e):
            for w in (card, inner, l1, l2):
                w.configure(bg="#eff6ff")
        def on_leave(e):
            for w in (card, inner, l1, l2):
                w.configure(bg=C_CARD)
        def on_click(e):
            cmd()
        for w in (card, inner, l1, l2):
            w.configure(cursor="hand2")
            w.bind("<Button-1>", on_click)
            w.bind("<Enter>", on_enter)
            w.bind("<Leave>", on_leave)

    def refresh_home(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        self._tree_meta.clear()
        recents = load_recent()
        rmap = {(r.get("mode"), r.get("target")): r for r in recents}
        n = 0
        for p in self.projects:
            r = rmap.get(("profile", p["alias"]))
            cfg = (r or {}).get("cfg") or p["defcfg"]
            last = self._fmt_recent(r)
            iid = self.tree.insert("", "end", values=(p["alias"], p["path"], cfg, last),
                                   tags=("odd",) if n % 2 else ())
            self._tree_meta[iid] = {"mode": "profile", "alias": p["alias"], "cfg": cfg}
            n += 1
        seen = {("profile", p["alias"]) for p in self.projects}
        for r in recents:
            key = (r.get("mode"), r.get("target"))
            if key in seen:
                continue
            seen.add(key)
            cfg = r.get("cfg", "")
            iid = self.tree.insert("", "end", values=(
                r.get("name") or os.path.basename(r.get("target", "")),
                r.get("path") or r.get("target", ""),
                cfg, self._fmt_recent(r)), tags=("odd",) if n % 2 else ())
            self._tree_meta[iid] = {"mode": "custom", "path": r.get("target", ""), "cfg": cfg}
            n += 1
        if n == 0:
            self.lbl_home_hint.config(text="双击打开  ·  暂无可用工程（请确认 WSL 正常或使用“自定义工程目录”）")
        else:
            self.lbl_home_hint.config(text="双击打开")

    @staticmethod
    def _fmt_recent(r):
        if not r:
            return ""
        t = (r.get("time") or "")[5:]   # 去掉年份
        mark = "✔" if r.get("ok") else "✘"
        return "%s %s · %ss" % (mark, t, r.get("elapsed", "?"))

    def _update_backend_ui(self):
        try:
            if self.remote:
                self.lbl_home_sub.config(text="Windows IDE 写代码  →  远程 Linux 服务器编译（SSH）  →  产物自动写回工程")
                cfg = builtin_remote_cfg()
                self.btn_backend.config(text="远程服务器 %s@%s  ▾" % (cfg.get("user"), cfg.get("host")))
            else:
                self.lbl_home_sub.config(text="Windows IDE 写代码  →  WSL Ubuntu 编译  →  产物自动写回工程")
                self.btn_backend.config(text="本机 WSL  ▾")
        except Exception:
            pass

    def toggle_backend(self):
        r"""切换 本机 WSL / 远程服务器（持久化到 %APPDATA%\TelinkBuild\mode.txt）"""
        try:
            os.makedirs(RECENT_DIR, exist_ok=True)
            mf = os.path.join(RECENT_DIR, "mode.txt")
            if self.remote:
                open(mf, "w").write("wsl")
                self.remote = False
            else:
                open(mf, "w").write("remote")
                self.remote = True
            self._update_backend_ui()
            self.refresh_home()
            self.load_projects(silent=True)
            self.lbl_home_status.config(text=("已切换到远程服务器模式" if self.remote else "已切换到本机 WSL 模式"))
        except Exception as e:
            messagebox.showwarning(APP_TITLE, "切换失败：%s" % e)

    def home_check_remote(self):
        if not self.remote:
            return
        cfg = builtin_remote_cfg()
        self.lbl_home_status.config(text="正在检查远程服务器连接…")
        self.root.update_idletasks()
        try:
            import remote as _remote
            ok = _remote.check(cfg)
            self.lbl_home_status.config(text="远程服务器正常（已连接）" if ok else "远程服务器检查失败（可看编译日志/命令行）")
        except Exception as e:
            self.lbl_home_status.config(text="检查失败：%s" % e)

    # 首页按钮动作
    def goto_build_page(self):
        self.show_build()
        if not self.cb_proj.get() and self.projects:
            self.cb_proj.set(self.projects[0]["alias"])
            self.on_proj_select()

    def home_refresh(self):
        self.load_projects(silent=True)
        self.refresh_home()
        self.lbl_home_status.config(text="已刷新：%d 个预设工程" % len(self.projects))

    def home_cleanup(self):
        if not messagebox.askyesno(APP_TITLE, "清理 WSL 里早期的实验目录和 apt 缓存？\n（不会删当前工程镜像）"):
            return
        self.lbl_home_status.config(text="正在清理 WSL 缓存，请稍候…")
        self.root.update_idletasks()
        rc, out, err = run_wsl_script(CLEAN_WSL, [], timeout=120)
        tail = "\n".join([l for l in (out or "").strip().splitlines()[-8:]])
        self.lbl_home_status.config(text="清理完成" if rc == 0 else "清理失败（可看下方详情）")
        messagebox.showinfo(APP_TITLE, ("清理完成\n\n" + tail) if rc == 0 else ("清理失败\n\n" + (out or "") + "\n" + (err or "")))

    def open_tree_selection(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        meta = self._tree_meta.get(sel[0]) or {}
        self.show_build()
        if meta.get("mode") == "profile":
            alias = meta["alias"]
            self.cb_proj.set(alias)
            self.on_proj_select()
            if meta.get("cfg") in self.cb_cfg["values"]:
                self.cb_cfg.set(meta["cfg"])
        else:
            path = meta.get("path", "")
            self.ent_path.delete(0, "end")
            self.ent_path.insert(0, path)
            self.load_custom(prefer_cfg=meta.get("cfg"))

    # ============================================================== 编译页
    def _build_page(self):
        self.page_build = tk.Frame(self.root, bg=C_BG)

        bar = tk.Frame(self.page_build, bg=C_DARK)
        bar.pack(fill="x")
        tk.Button(bar, text="← 返回", command=self.show_home, bg="#1e293b", fg="white",
                  activebackground="#334155", activeforeground="white", relief="flat", bd=0,
                  font=("Microsoft YaHei UI", 10), padx=12, pady=6, cursor="hand2").pack(side="left", padx=(12, 8), pady=8)
        tk.Label(bar, text=APP_TITLE, bg=C_DARK, fg="white",
                 font=("Microsoft YaHei UI", 14, "bold")).pack(side="left", pady=10)
        self.lbl_build_sub = tk.Label(bar, text="  Windows IDE 写代码  →  Linux 编译  →  产物写回工程",
                 bg=C_DARK, fg="#9ca3af", font=("Microsoft YaHei UI", 9))
        self.lbl_build_sub.pack(side="left")

        body = tk.Frame(self.page_build, bg=C_BG)
        body.pack(fill="both", expand=True, padx=12, pady=10)

        card = tk.Frame(body, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        card.pack(fill="x")

        row1 = tk.Frame(card, bg=C_CARD)
        row1.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(row1, text="工程", bg=C_CARD, fg="#111827", width=6, anchor="w").pack(side="left")
        self.cb_proj = ttk.Combobox(row1, state="readonly", width=26)
        self.cb_proj.pack(side="left")
        self.cb_proj.bind("<<ComboboxSelected>>", self.on_proj_select)
        ttk.Button(row1, text="刷新列表", command=self.do_refresh_list).pack(side="left", padx=(8, 0))
        tk.Label(row1, text="（预设来自 build_telink.sh 的 PROFILES；其他工程用下方自定义）",
                 bg=C_CARD, fg=C_MUTED, font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(10, 0))

        self.lbl_path = tk.Label(card, text="", bg=C_CARD, fg=C_MUTED,
                                 font=("Microsoft YaHei UI", 9), anchor="w", justify="left", wraplength=900)
        self.lbl_path.pack(fill="x", padx=14, pady=(0, 8))

        row2 = tk.Frame(card, bg=C_CARD)
        row2.pack(fill="x", padx=14, pady=(2, 12))
        tk.Label(row2, text="配置", bg=C_CARD, fg="#111827", width=6, anchor="w").pack(side="left")
        self.cb_cfg = ttk.Combobox(row2, state="readonly", width=34)
        self.cb_cfg.pack(side="left")
        self.lbl_cfg = tk.Label(row2, text="", bg=C_CARD, fg=C_MUTED, font=("Microsoft YaHei UI", 9))
        self.lbl_cfg.pack(side="left", padx=(10, 0))

        row3 = tk.Frame(card, bg=C_CARD)
        row3.pack(fill="x", padx=14, pady=(0, 12))
        tk.Label(row3, text="自定义", bg=C_CARD, fg="#111827", width=6, anchor="w").pack(side="left")
        self.ent_path = ttk.Entry(row3, width=62)
        self.ent_path.pack(side="left")
        self.ent_path.bind("<Return>", lambda e: self.load_custom())
        self.ent_path.bind("<Button-3>", self._show_entry_menu)
        ttk.Button(row3, text="选择目录…", command=self.pick_dir).pack(side="left", padx=(8, 0))
        ttk.Button(row3, text="📋 粘贴路径", command=self.paste_path).pack(side="left", padx=(6, 0))
        ttk.Button(row3, text="加载配置", command=self.load_custom).pack(side="left", padx=(6, 0))
        tk.Label(row3, text="粘贴 SDK 目录或工程目录（自动找 .project）",
                 bg=C_CARD, fg=C_MUTED, font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(8, 0))

        act = tk.Frame(body, bg=C_BG)
        act.pack(fill="x", pady=10)
        self.btn_build = tk.Button(act, text="▶  开始编译", command=self.start_build,
                                   bg=C_ACCENT, fg="white", activebackground="#1d4ed8",
                                   activeforeground="white", relief="flat", bd=0,
                                   font=("Microsoft YaHei UI", 11, "bold"),
                                   padx=22, pady=9, cursor="hand2")
        self.btn_build.pack(side="left")
        self.btn_stop = tk.Button(act, text="■ 停止", command=self.stop_build,
                                  bg="#e5e7eb", fg="#374151", activebackground="#d1d5db",
                                  relief="flat", bd=0, font=("Microsoft YaHei UI", 10),
                                  padx=14, pady=9, state="disabled")
        self.btn_stop.pack(side="left", padx=(8, 0))
        self.btn_open = tk.Button(act, text="📂 打开产物目录", command=self.open_copyback,
                                  bg="#e5e7eb", fg="#374151", activebackground="#d1d5db",
                                  relief="flat", bd=0, font=("Microsoft YaHei UI", 10),
                                  padx=14, pady=9, state="disabled")
        self.btn_open.pack(side="left", padx=(8, 0))

        self.lbl_status = tk.Label(act, text="就绪", bg=C_BG, fg=C_MUTED,
                                   font=("Microsoft YaHei UI", 10, "bold"))
        self.lbl_status.pack(side="right", padx=(8, 4))
        self.pb = ttk.Progressbar(act, mode="indeterminate", length=130)
        self.pb.pack(side="right", padx=(0, 8))

        logwrap = tk.Frame(body, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        logwrap.pack(fill="both", expand=True)
        hdr = tk.Frame(logwrap, bg=C_CARD)
        hdr.pack(fill="x", padx=10, pady=(6, 4))
        tk.Label(hdr, text="编译日志", bg=C_CARD, fg="#111827",
                 font=("Microsoft YaHei UI", 10, "bold")).pack(side="left")
        tk.Label(hdr, text="（实时输出；完整日志在 WSL: /tmp/telink_build.log）",
                 bg=C_CARD, fg=C_MUTED, font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(8, 0))
        txt_frame = tk.Frame(logwrap, bg=C_CARD)
        txt_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.txt = tk.Text(txt_frame, bg="#0b1220", fg="#d1d5db", insertbackground="white",
                           relief="flat", bd=0, font=("Consolas", 10), wrap="word",
                           padx=10, pady=8, state="disabled")
        sb = ttk.Scrollbar(txt_frame, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(side="left", fill="both", expand=True)

        foot = tk.Label(body, text="提示：产物 .bin/.elf/.lst/.map 会覆盖写回工程对应的 <配置>/ 目录，用原本的 BDT 烧录即可。",
                        bg=C_BG, fg=C_MUTED, font=("Microsoft YaHei UI", 9))
        foot.pack(anchor="w", pady=(6, 0))

    def show_home(self):
        if self.proc is not None:
            messagebox.showinfo(APP_TITLE, "正在编译，请等待完成或先点“停止”。")
            return
        self.page_build.pack_forget()
        self.page_home.pack(fill="both", expand=True)
        self.refresh_home()

    def show_build(self):
        self.page_home.pack_forget()
        self.page_build.pack(fill="both", expand=True)

    def do_refresh_list(self):
        self.load_projects(silent=False)

    # ------------------------------------------------------------- 数据加载
    def load_projects(self, silent=False):
        if self.remote:
            return self._load_projects_remote(silent)
        rc, out, err = run_wsl(["--list"])
        items = []
        if rc == 0:
            for line in out.splitlines():
                parts = line.strip().split("|")
                if len(parts) >= 4:
                    items.append({
                        "alias": parts[0],
                        "path": parts[1],
                        "defcfg": parts[2],
                        "cfgs": [] if parts[3].startswith("(") else [c for c in parts[3].split(",") if c],
                    })
        self.projects = items
        names = [p["alias"] for p in items]
        self.cb_proj["values"] = names + ["<自定义路径…>"] if names else ["<自定义路径…>"]
        if names:
            if self.cb_proj.get() not in names and self.mode != "custom":
                self.cb_proj.set(names[0])
                self.on_proj_select()
        else:
            self.cb_proj.set("<自定义路径…>")
            self.cb_cfg.set("")
            self.cb_cfg["values"] = []
            self.lbl_path.config(text="读取工程列表失败。请确认 WSL 发行版 Ubuntu-24.04 正常，或使用下方自定义路径。")
            if not silent:
                messagebox.showwarning(APP_TITLE, "读取工程列表失败：\n" + (err.strip() or "未知错误"))

    def on_proj_select(self, event=None):
        name = self.cb_proj.get()
        if name == "<自定义路径…>":
            self.mode = "custom"
            self.cb_cfg.set("")
            self.cb_cfg["values"] = []
            self.lbl_cfg.config(text="")
            self.lbl_path.config(text="请在下方“自定义”里粘贴或选择工程目录，再点“加载配置”。")
            return
        p = next((x for x in self.projects if x["alias"] == name), None)
        if not p:
            return
        self.mode = "profile"
        self.custom_path = ""
        self.lbl_path.config(text="  " + p["path"])
        self.cb_cfg["values"] = p["cfgs"]
        if p["cfgs"]:
            d = p["defcfg"] if p["defcfg"] in p["cfgs"] else p["cfgs"][0]
            self.cb_cfg.set(d)
            self.lbl_cfg.config(text="默认: " + p["defcfg"] if p["defcfg"] in p["cfgs"] else "")
        else:
            self.cb_cfg.set("")
            self.lbl_cfg.config(text="未找到 .cproject / 配置（需先恢复 .cproject）")

    def _profile_path(self, alias):
        p = next((x for x in self.projects if x["alias"] == alias), None)
        return p["path"] if p else ""

    def pick_dir(self):
        base = self.ent_path.get().strip().strip('"')
        if not os.path.isdir(base):
            base = self.custom_path if os.path.isdir(self.custom_path) else None
        dlg = DirPicker(self.root, initial=base)
        self.root.wait_window(dlg)
        if dlg.result:
            self.ent_path.delete(0, "end")
            self.ent_path.insert(0, dlg.result)
            self.load_custom()

    def _show_entry_menu(self, event):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="粘贴路径并加载", command=self.paste_path)
        m.add_command(label="粘贴", command=lambda: self.ent_path.event_generate("<<Paste>>"))
        m.add_command(label="清空", command=lambda: self.ent_path.delete(0, "end"))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def paste_path(self):
        """从剪贴板取目录路径（Listary『复制路径』/ 资源管理器地址栏复制后点这里）"""
        path = dir_from_clipboard(self.root)
        if not path:
            messagebox.showinfo(APP_TITLE,
                                "剪贴板里没有可用的路径文字。\n\n"
                                "可在 Listary 里对文件夹用“复制路径”，或在资源管理器地址栏复制后点本按钮；"
                                "也可以直接把路径粘贴到左侧输入框后按回车。")
            return
        if not os.path.isdir(path):
            messagebox.showwarning(APP_TITLE, "剪贴板里的目录不存在：\n" + path)
            return
        self.show_build()
        self.ent_path.delete(0, "end")
        self.ent_path.insert(0, path)
        self.load_custom()

    def home_choose_custom(self):
        """首页『自定义工程目录…』：弹出目录选择器（支持粘贴路径/浏览），选定后进入编译页并加载配置"""
        base = self.custom_path if os.path.isdir(self.custom_path) else None
        dlg = DirPicker(self.root, initial=base, title="选择自定义工程目录 / SDK 目录")
        self.root.wait_window(dlg)
        if dlg.result:
            self.show_build()
            self.ent_path.delete(0, "end")
            self.ent_path.insert(0, dlg.result)
            self.load_custom()

    def _remote_ssh(self, script, timeout=60):
        """执行一段远程 shell，返回 (rc, 输出)"""
        import remote as _remote
        cfg = builtin_remote_cfg()
        rc, txt = _remote.run_stream(cfg, script, echo=False)
        return rc, txt

    def _load_projects_remote(self, silent=False):
        """远程模式：用本地 profiles.local 的预设 + 通过 SSH 读取远端工程配置（这里直接复用本地工程路径读取）"""
        items = []
        prof = os.path.join(APP_DIR, "profiles.local")
        if os.path.exists(prof):
            try:
                txt = open(prof, "r", encoding="utf-8", errors="replace").read()
                for m in re.finditer(r'"([^"|]+)\|([^"|]+)\|([^"|]+)"', txt):
                    alias, path, defcfg = m.group(1), m.group(2), m.group(3)
                    cfgs = []
                    win = path.replace("\\", "\\")
                    if os.path.isdir(win):
                        proj = self._find_project_dir(win)
                        if proj:
                            cp = os.path.join(proj, ".cproject")
                            if os.path.isfile(cp):
                                try:
                                    xs = open(cp, "r", encoding="utf-8", errors="replace").read()
                                    cfgs = sorted(set(re.findall(r'<configuration [^>]*name="([^"]+)"', xs)))
                                except Exception:
                                    pass
                    items.append({"alias": alias, "path": path, "defcfg": defcfg, "cfgs": cfgs})
            except Exception:
                pass
        self.projects = items
        names = [p["alias"] for p in items]
        self.cb_proj["values"] = names + ["<自定义路径…>"] if names else ["<自定义路径…>"]
        if names:
            if self.cb_proj.get() not in names and self.mode != "custom":
                self.cb_proj.set(names[0]); self.on_proj_select()
        else:
            self.cb_proj.set("<自定义路径…>"); self.cb_cfg.set(""); self.cb_cfg["values"] = []
            self.lbl_path.config(text="远程模式：没有读到 profiles.local 预设，可用下方“自定义”填工程目录（配置在本地读取）。")

    @staticmethod
    def _find_project_dir(path):
        if os.path.isfile(os.path.join(path, ".project")):
            return path
        for dp, dn, fn in os.walk(path):
            dn[:] = [d for d in dn if d not in (".git", ".metadata")]
            if ".project" in fn:
                return dp
            if dp.count(os.sep) - path.count(os.sep) >= 5:
                dn[:] = []
        return None

    def _cfgs_local_dir(self, path):
        proj = self._find_project_dir(path) if os.path.isdir(path) else None
        if not proj:
            return []
        cp = os.path.join(proj, ".cproject")
        if not os.path.isfile(cp):
            return []
        try:
            xs = open(cp, "r", encoding="utf-8", errors="replace").read()
            return sorted(set(re.findall(r'<configuration [^>]*name="([^"]+)"', xs)))
        except Exception:
            return []

    def load_custom(self, prefer_cfg=None):
        path = self.ent_path.get().strip().strip('"')
        if not path:
            return
        if not os.path.isdir(path):
            messagebox.showwarning(APP_TITLE, "目录不存在：\n" + path)
            return
        self.log_line("[加载] " + path)
        if self.remote:
            cfgs = self._cfgs_local_dir(path)
            rc = 0
        else:
            rc, out, err = run_wsl(["--configs-of", path])
            cfgs = [c.strip() for c in out.splitlines() if c.strip()] if rc == 0 else []
        self.mode = "custom"
        self.custom_path = path
        self.cb_proj.set("<自定义路径…>")
        self.lbl_path.config(text="  " + path)
        self.cb_cfg["values"] = cfgs
        if cfgs:
            d = ""
            if prefer_cfg and prefer_cfg in cfgs:
                d = prefer_cfg
            if not d:
                for pref in ("_TLKAPP_GENERAL_", "recording_card"):
                    if pref in cfgs:
                        d = pref
                        break
            d = d or cfgs[0]
            self.cb_cfg.set(d)
            self.lbl_cfg.config(text="默认: " + d)
        else:
            self.cb_cfg.set("")
            self.lbl_cfg.config(text="未读到配置（目录下可能没有 .project/.cproject）")

    # --------------------------------------------------------------- 日志
    def log_line(self, text, warn=False, ok=False, err=False):
        self.txt.configure(state="normal")
        if err:
            self.txt.tag_configure("err", foreground="#f87171")
            self.txt.insert("end", text + "\n", "err")
        elif ok:
            self.txt.tag_configure("ok", foreground="#4ade80")
            self.txt.insert("end", text + "\n", "ok")
        elif warn:
            self.txt.tag_configure("warn", foreground="#fbbf24")
            self.txt.insert("end", text + "\n", "warn")
        else:
            self.txt.insert("end", text + "\n")
        self.txt.see("end")
        self.txt.configure(state="disabled")

    # --------------------------------------------------------------- 编译
    def set_busy(self, busy):
        self.btn_build.config(state="disabled" if busy else "normal")
        self.cb_proj.config(state="disabled" if busy else "readonly")
        self.cb_cfg.config(state="disabled" if busy else "readonly")
        self.ent_path.config(state="disabled" if busy else "normal")
        self.btn_stop.config(state="normal" if busy else "disabled")
        if busy:
            self.btn_open.config(state="disabled")
            self.pb.start(12)
        else:
            self.pb.stop()

    def start_build(self):
        if self.proc is not None:
            return
        if self.mode == "custom":
            target = self.custom_path
        else:
            p = next((x for x in self.projects if x["alias"] == self.cb_proj.get()), None)
            target = p["alias"] if p else ""
            if not p:
                messagebox.showinfo(APP_TITLE, "请先选择一个工程，或使用下方自定义路径。")
                return
        cfg = self.cb_cfg.get().strip()
        if not cfg:
            messagebox.showwarning(APP_TITLE, "没有可用配置（缺少 .cproject）。\n请先恢复工程配置后再编译。")
            return
        if not target:
            messagebox.showwarning(APP_TITLE, "请先选择工程或填写自定义目录。")
            return

        self.was_ok = False
        self.copyback = ""
        self.last_build_cfg = cfg
        self.log_line("")
        self.log_line("═" * 76)
        self.log_line(time.strftime("▶ %Y-%m-%d %H:%M:%S") + "  开始编译  |  " + target + "  |  " + cfg)
        if self.remote:
            local_dir = self.custom_path if self.mode == "custom" else (p["path"] if self.mode != "custom" and p else (self._profile_path(target)))
            if not local_dir or not os.path.isdir(local_dir):
                self.log_line("[错误] 找不到本地工程目录：" + str(local_dir), err=True)
                return
            self.copyback = os.path.join(local_dir, cfg)
            args = [sys.executable, "-u", os.path.join(APP_DIR, "remote.py"), cfg, local_dir]
            if getattr(sys, "frozen", False):
                args = [sys.executable, "--remote-run", cfg, local_dir]
            env = dict(os.environ); env["PYTHONIOENCODING"] = "utf-8"
            try:
                self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                             text=True, encoding="utf-8", errors="replace",
                                             bufsize=1, creationflags=CMD_NO_WIN, env=env)
            except Exception as e:
                self.log_line("[错误] 无法启动远程编译：" + str(e), err=True)
                self.proc = None
                return
        else:
            args = ["wsl", "-d", DISTRO, "-u", "root", "-e", "bash", SH_WSL, target, cfg]
            try:
                self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                             text=True, encoding="utf-8", errors="replace",
                                             bufsize=1, creationflags=CMD_NO_WIN)
            except Exception as e:
                self.log_line("[错误] 无法启动 wsl：" + str(e), err=True)
                self.proc = None
                return

        self.t0 = time.time()
        self.set_busy(True)
        self.lbl_status.config(text="编译中… 0s", fg=C_WARN)
        self.reader = threading.Thread(target=self._reader, daemon=True)
        self.reader.start()

    def _reader(self):
        p = self.proc
        try:
            for line in p.stdout:
                self.q.put(("line", line.rstrip("\r\n")))
        except Exception as e:
            self.q.put(("line", "[读取异常] " + str(e)))
        p.wait()
        self.q.put(("done", p.returncode))

    def _poll_queue(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "line":
                    line = ANSI_RE.sub("", val)
                    if "localhost 代理配置" in line or "NAT 模式下的 WSL 不支持" in line:
                        continue
                    if "产物目录:" in line:
                        val = line.split("产物目录:", 1)[1].strip()
                        self.copyback = val if self.remote else wsl_to_win(val)
                    low = line.lower()
                    if "编译成功" in line:
                        self.was_ok = True
                        self.log_line(line, ok=True)
                    elif "编译失败" in line or "错误：" in line:
                        self.log_line(line, err=True)
                    elif "警告" in line or "warning" in low:
                        self.log_line(line, warn=True)
                    else:
                        self.log_line(line)
                elif kind == "done":
                    self._on_done(int(val))
        except queue.Empty:
            pass
        if self.proc is not None and self.t0:
            self.lbl_status.config(text="编译中… %ds" % int(time.time() - self.t0))
        self.root.after(60, self._poll_queue)

    def _on_done(self, rc):
        elapsed = time.time() - self.t0 if self.t0 else 0
        self.proc = None
        self.set_busy(False)
        ok = (rc == 0) or self.was_ok
        if ok:
            self.lbl_status.config(text="✔ 编译成功  %ds" % int(elapsed), fg=C_OK)
            self.log_line("✔ 编译完成，退出码=%d，耗时=%ds" % (rc, int(elapsed)), ok=True)
            if self.copyback and os.path.isdir(self.copyback):
                self.btn_open.config(state="normal")
        else:
            self.lbl_status.config(text="✘ 编译失败  %ds" % int(elapsed), fg=C_ERR)
            self.log_line("✘ 编译失败，退出码=%d，耗时=%ds" % (rc, int(elapsed)), err=True)
        self._record_result(ok, elapsed)

    def _record_result(self, ok, elapsed):
        if self.mode == "custom":
            target = self.custom_path
            path = target
            name = os.path.basename(target.rstrip("\\/")) or target
        else:
            alias = self.cb_proj.get()
            p = next((x for x in self.projects if x["alias"] == alias), None)
            target = alias
            path = p["path"] if p else ""
            name = alias
        lst = [r for r in load_recent()
               if not (r.get("mode") == self.mode and r.get("target") == target)]
        lst.insert(0, {
            "mode": self.mode, "target": target, "name": name, "path": path,
            "cfg": self.last_build_cfg,
            "time": time.strftime("%Y-%m-%d %H:%M"),
            "elapsed": int(elapsed), "ok": bool(ok),
        })
        save_recent(lst)

    def stop_build(self):
        if self.proc is None:
            return
        if not messagebox.askyesno(APP_TITLE, "确定要停止当前编译吗？"):
            return
        self.log_line("[停止] 正在终止编译进程…", warn=True)
        try:
            self.proc.terminate()
            threading.Timer(2.0, lambda: self.proc and self.proc.kill()).start()
        except Exception as e:
            self.log_line("[停止] 终止失败: " + str(e), err=True)

    def open_copyback(self):
        if self.copyback and os.path.isdir(self.copyback):
            try:
                os.startfile(self.copyback)
            except Exception as e:
                messagebox.showwarning(APP_TITLE, "无法打开目录：\n" + str(e))

    def on_close(self):
        if self.proc is not None:
            if not messagebox.askyesno(APP_TITLE, "编译仍在进行，确定退出吗？（会尝试停止编译）"):
                return
            try:
                self.proc.terminate()
            except Exception:
                pass
        self.root.destroy()

def selftest():
    rc, out, err = run_wsl(["--list"])
    print("rc=%s" % rc)
    print("stdout:\n" + out)
    if err.strip():
        print("stderr(first line):", err.strip().splitlines()[0])
    sys.exit(0 if rc == 0 else 1)

def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "--remote-run":
        # 打包后的 exe 自带 remote 模块：--remote-run <配置名> <本地目录>
        import remote as _remote
        sys.argv = [sys.argv[0]] + sys.argv[2:]
        sys.exit(_remote.main())
    if "--check" in sys.argv:
        selftest()
        return
    root = tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()

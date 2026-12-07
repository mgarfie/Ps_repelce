"""Batch replace Photoshop layer contents and export each result as PNG.

Choose source and output folders, select the target layer in Photoshop,
then click Start. Source files are processed alphabetically. PNG names use
source basenames; existing output names receive a numeric suffix.
"""
import threading
import ctypes
from ctypes import wintypes
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

DIALOG_DELAY = 1.5
REPLACE_DELAY = 2.0
EXPORT_DELAY = 1.5
stop_event = threading.Event()
progress_window = None
progress_bar = None
progress_text = None
pause_event = threading.Event()
pause_event.set()
batch_running = False
HOTKEY_ID = 2026
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
PM_REMOVE = 0x0001



def focus_photoshop(pyautogui):
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    matches = []
    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def inspect_window(hwnd, _lparam):
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        process = kernel32.OpenProcess(0x1000, False, process_id.value)  # QUERY_LIMITED_INFORMATION
        if not process:
            return True
        try:
            image_path = ctypes.create_unicode_buffer(1024)
            length = wintypes.DWORD(len(image_path))
            if kernel32.QueryFullProcessImageNameW(process, 0, image_path, ctypes.byref(length)):
                executable = Path(image_path.value).name.casefold()
                if "photoshop" in executable and user32.IsWindowVisible(hwnd):
                    matches.append(hwnd)
        finally:
            kernel32.CloseHandle(process)
        return True

    callback = enum_proc_type(inspect_window)
    user32.EnumWindows(callback, 0)
    if not matches:
        raise RuntimeError("未找到 Photoshop.exe 的可见窗口。请确认 Photoshop 已完全启动，并且主窗口未最小化。")

    hwnd = matches[0]
    process_id = wintypes.DWORD()
    target_thread = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
    current_thread = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(current_thread, target_thread, True)
    try:
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        user32.AttachThreadInput(current_thread, target_thread, False)
    time.sleep(0.6)

def wait_if_paused():
    while not pause_event.is_set():
        if stop_event.is_set():
            return
        time.sleep(0.15)


def poll_pause_hotkey():
    global batch_running
    msg = wintypes.MSG()
    user32 = ctypes.windll.user32
    while user32.PeekMessageW(ctypes.byref(msg), None, WM_HOTKEY, WM_HOTKEY, PM_REMOVE):
        if msg.wParam == HOTKEY_ID and batch_running:
            if pause_event.is_set():
                pause_event.clear()
                set_status("已暂停。按 Ctrl+Alt+P 继续，或点击停止。")
            else:
                pause_event.set()
                set_status("已继续处理…")
    root.after(100, poll_pause_hotkey)

def set_status(message):
    def update():
        status.set(message)
        if progress_text is not None:
            progress_text.set(message)
    root.after(0, update)

def set_clipboard(text):
    done = threading.Event()

    def update_clipboard():
        root.clipboard_clear()
        root.clipboard_append(str(text))
        root.update_idletasks()
        done.set()

    root.after(0, update_clipboard)
    if not done.wait(timeout=5):
        raise RuntimeError("无法更新剪贴板。")
def finish(message):
    def update():
        status.set(message)
        if progress_window is not None and progress_window.winfo_exists():
            progress_window.destroy()
        root.deiconify()
        start_button.config(state="normal")
    root.after(0, update)

def run_batch(files, output_folder, output_names, file_interval):
    global batch_running
    batch_running = True
    try:
        import pyautogui
    except ImportError:
        batch_running = False
        finish("缺少 pyautogui 依赖。")
        root.after(0, lambda: messagebox.showerror("缺少依赖", "请在命令提示符运行：\n\npython -m pip install pyautogui"))
        return

    try:
        completed = 0
        for index, source_file in enumerate(files, start=1):
            if stop_event.is_set():
                break
            wait_if_paused()
            if stop_event.is_set():
                break
            set_status(f"正在处理 {index}/{len(files)}：{source_file.name}")
            if index > 1:
                time.sleep(file_interval)
            root.after(0, lambda value=index - 1: progress_bar.config(value=value))
            focus_photoshop(pyautogui)
            wait_if_paused()
            if stop_event.is_set():
                break

            set_clipboard(source_file)
            pyautogui.press("f1")
            time.sleep(DIALOG_DELAY)
            pyautogui.hotkey("alt", "n")
            pyautogui.hotkey("ctrl", "v")
            pyautogui.press("enter")
            time.sleep(REPLACE_DELAY)

            output_file = output_folder / output_names[index - 1]
            focus_photoshop(pyautogui)
            wait_if_paused()
            set_clipboard(output_file)
            pyautogui.press("f2")
            time.sleep(DIALOG_DELAY)
            pyautogui.hotkey("alt", "n")
            pyautogui.hotkey("ctrl", "v")
            pyautogui.press("enter")
            time.sleep(EXPORT_DELAY)
            completed = index
            root.after(0, lambda value=completed: progress_bar.config(value=value))

        batch_running = False
        if stop_event.is_set():
            finish(f"已停止：完成 {completed}/{len(files)} 个文件。")
        else:
            finish(f"全部完成：共处理 {completed} 个文件。PNG 已保存到：{output_folder}")
    except Exception as exc:
        batch_running = False
        finish(f"处理中断：{exc}")
        root.after(0, lambda: messagebox.showerror("自动化失败", str(exc)))

def choose_source_folder():
    selected = filedialog.askdirectory(title="选择替换源文件夹")
    if selected:
        source_var.set(selected)


def choose_output_folder():
    selected = filedialog.askdirectory(title="选择 PNG 输出文件夹")
    if selected:
        output_var.set(selected)


def add_unique_name(source_file, output_folder, used_names):
    base = source_file.stem
    candidate = f"{base}.png"
    suffix = 2
    while candidate.casefold() in used_names or (output_folder / candidate).exists():
        candidate = f"{base}_{suffix}.png"
        suffix += 1
    used_names.add(candidate.casefold())
    return candidate



def confirm_batch(files, output_names, output_folder):
    dialog = tk.Toplevel(root)
    dialog.title("确认批量处理")
    dialog.resizable(False, False)
    dialog.transient(root)
    dialog.attributes("-topmost", True)

    outer = tk.Frame(dialog, padx=16, pady=14)
    outer.pack(fill="both", expand=True)
    tk.Label(
        outer,
        text=f"共 {len(files)} 个文件，按文件名顺序处理。\nPNG 输出位置：{output_folder}",
        justify="left",
        wraplength=590,
    ).pack(anchor="w", pady=(0, 10))
    tk.Label(outer, text="文件清单（可滚动查看）：").pack(anchor="w")

    list_frame = tk.Frame(outer)
    list_frame.pack(fill="both", expand=True, pady=(4, 10))
    scrollbar = tk.Scrollbar(list_frame)
    scrollbar.pack(side="right", fill="y")
    listing = tk.Listbox(list_frame, width=78, height=14, yscrollcommand=scrollbar.set)
    listing.pack(side="left", fill="both", expand=True)
    scrollbar.config(command=listing.yview)
    for index, (source, output_name) in enumerate(zip(files, output_names), start=1):
        listing.insert("end", f"{index:>3}. {source.name}  →  {output_name}")

    tk.Label(
        outer,
        text="请确认 Photoshop 已打开并选中目标图层。",
        justify="left",
    ).pack(anchor="w", pady=(0, 8))
    result = {"ok": False}
    buttons = tk.Frame(outer)
    buttons.pack(fill="x")

    def close(confirmed):
        result["ok"] = confirmed
        dialog.destroy()

    tk.Button(buttons, text="取消", width=12, command=lambda: close(False)).pack(side="right")
    tk.Button(buttons, text="开始处理", width=12, command=lambda: close(True)).pack(side="right", padx=(0, 8))
    dialog.protocol("WM_DELETE_WINDOW", lambda: close(False))
    dialog.geometry("700x470")
    dialog.update_idletasks()
    x = max(0, (dialog.winfo_screenwidth() - 700) // 2)
    y = max(0, (dialog.winfo_screenheight() - 470) // 2)
    dialog.geometry(f"700x470+{x}+{y}")
    dialog.grab_set()
    root.wait_window(dialog)
    return result["ok"]
def request_stop():
    stop_event.set()
    if progress_text is not None:
        progress_text.set("停止请求已收到，将完成当前文件后停止…")

def show_progress(total):
    global progress_window, progress_bar, progress_text
    progress_window = tk.Toplevel(root)
    progress_window.title("批量处理进度")
    progress_window.resizable(False, False)
    progress_text = tk.StringVar(value="准备开始…")
    panel = tk.Frame(progress_window, padx=18, pady=14)
    panel.pack(fill="both", expand=True)
    tk.Label(panel, textvariable=progress_text, wraplength=440, justify="left").pack(anchor="w", pady=(0, 10))
    progress_bar = ttk.Progressbar(panel, maximum=total, length=440, mode="determinate")
    progress_bar.pack(fill="x", pady=(0, 12))
    tk.Button(panel, text="停止（完成当前文件后）", command=request_stop).pack(anchor="e")
    progress_window.protocol("WM_DELETE_WINDOW", request_stop)
    progress_window.geometry("500x145")
    progress_window.update_idletasks()
    x = max(0, (progress_window.winfo_screenwidth() - 500) // 2)
    y = max(0, (progress_window.winfo_screenheight() - 145) // 2)
    progress_window.geometry(f"500x145+{x}+{y}")

def start():
    source_text = source_var.get().strip()
    output_text = output_var.get().strip()
    source_folder = Path(source_text) if source_text else None
    output_folder = Path(output_text) if output_text else None

    if source_folder is None or not source_folder.is_dir():
        messagebox.showerror("未选择源文件夹", "请先选择替换源文件所在文件夹。")
        return
    if output_folder is None or not output_folder.is_dir():
        messagebox.showerror("未选择输出文件夹", "请先选择 PNG 输出文件夹。")
        return

    try:
        file_interval = float(interval_var.get())
        if file_interval < 0:
            raise ValueError
    except ValueError:
        messagebox.showerror("间隔无效", "请输入大于或等于 0 的秒数。")
        return

    files = sorted(
        (p for p in source_folder.iterdir() if p.is_file() and not p.name.startswith("~$")),
        key=lambda p: p.name.casefold(),
    )
    if not files:
        messagebox.showerror("文件夹为空", "源文件夹中没有可处理文件。")
        return

    used_names = set()
    output_names = [add_unique_name(p, output_folder, used_names) for p in files]
    if not confirm_batch(files, output_names, output_folder):
        return

    start_button.config(state="disabled")
    stop_event.clear()
    pause_event.set()
    status.set("正在启动批量处理…")
    show_progress(len(files))
    root.withdraw()
    threading.Thread(target=run_batch, args=(files, output_folder, output_names, file_interval), daemon=True).start()


root = tk.Tk()
root.title("Photoshop 批量替换并导出 PNG")
messagebox.showinfo(
    "运行前提示",
    "请先在 Photoshop 的“编辑 → 键盘快捷键”中设置：\n\n"
    "替换内容：F1\n快速导出为 PNG：F2\n\n"
    "设置完成后再开始运行。暂停或停止程序可直接从任务栏关闭。",
)
root.resizable(False, False)
root.attributes("-topmost", True)
frame = tk.Frame(root, padx=22, pady=18)
frame.pack()

source_var = tk.StringVar()
output_var = tk.StringVar()

def folder_row(label, variable, command):
    tk.Label(frame, text=label).pack(anchor="w")
    row = tk.Frame(frame)
    row.pack(fill="x", pady=(5, 12))
    tk.Entry(row, textvariable=variable, width=48, state="readonly").pack(side="left", fill="x", expand=True)
    tk.Button(row, text="选择文件夹…", command=command).pack(side="left", padx=(8, 0))

folder_row("替换源文件夹：", source_var, choose_source_folder)
folder_row("PNG 输出文件夹：", output_var, choose_output_folder)
interval_row = tk.Frame(frame)
interval_row.pack(fill="x", pady=(0, 12))
tk.Label(interval_row, text="文件处理间隔（秒）：").pack(side="left")
interval_var = tk.StringVar(value="0.8")
tk.Entry(interval_row, textvariable=interval_var, width=8).pack(side="left", padx=(8, 0))
tk.Label(frame, text="在 Photoshop 选中目标图层后点击开始。\n文件按名称排序；PNG 使用源文件名，遇到重名会自动加序号。", justify="left").pack(anchor="w")
status = tk.StringVar(value="等待选择文件夹")
start_button = tk.Button(frame, text="开始", width=18, command=start)
start_button.pack(pady=(14, 8))
tk.Label(frame, textvariable=status, fg="#555", wraplength=520, justify="left").pack(anchor="w")

user32 = ctypes.windll.user32
if not user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_ALT, ord("P")):
    messagebox.showwarning("快捷键提示", "无法注册 Ctrl+Alt+P，可能与其他程序冲突。")
poll_pause_hotkey()
root.mainloop()
user32.UnregisterHotKey(None, HOTKEY_ID)


















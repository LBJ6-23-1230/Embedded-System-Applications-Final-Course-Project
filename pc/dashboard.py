"""Live PC dashboard. The Cortex-M4F guest performs filtering, KNN and alarm decisions."""

from collections import deque
import csv
import ctypes
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic, sleep
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .checks import CSV_FIELDS, sample_row
from .model import LABELS
from .scenarios import SCENARIOS, flag_names
from .transport import Guest, Health, Sample


BG, PANEL, TEXT, SOFT, BORDER = "#0c1420", "#152233", "#eef4fa", "#a4b5c9", "#31475d"
BLUE, TEAL, YELLOW, RED = "#80b6ff", "#5ee4bb", "#ffc46b", "#ff737c"
FONT = "Microsoft YaHei UI"
FIELDS = (("温度", "°C", 10, 32, YELLOW), ("相对湿度", "%", 10, 30, BLUE), ("光照", "lx", 1, 100, TEAL))


def worker(qemu, firmware, evidence, commands, events, stop, display):
    reading = SCENARIOS[0].reading
    paused = False
    sequence = 0

    def incoming(line):
        events.put(("line", "RX  " + line))
        if line.startswith("M,"):
            events.put(("health", Health.decode(line)))
        elif line.startswith("R,"):
            events.put(("sample", Sample.decode(line)))

    try:
        log_name = f"live-uart-{datetime.now():%Y%m%d-%H%M%S-%f}.log"
        with Guest(qemu, firmware, evidence / log_name, display=display) as guest:
            guest.wait_for("READY,", on_message=incoming)
            events.put(("ready", log_name))
            next_frame = monotonic()
            while not stop.is_set():
                try:
                    action, value = commands.get_nowait()
                    if action == "reading":
                        reading = value
                        paused = False
                        next_frame = monotonic()
                    elif action == "pause":
                        paused = value
                    elif action == "matrix":
                        guest.capture_matrix(value)
                        events.put(("matrix", value))
                except Empty:
                    pass

                if not paused and monotonic() >= next_frame:
                    sequence += 1
                    line = "S," + ",".join(map(str, (sequence, *reading)))
                    events.put(("line", "TX  " + line))
                    guest.send(line)
                    guest.wait_for(f"R,{sequence},", on_message=incoming, timeout=3)
                    next_frame = monotonic() + 0.65
                try:
                    incoming(guest.read(0.03))
                except Empty:
                    pass
    except (OSError, ValueError, RuntimeError) as error:
        events.put(("error", str(error)))


def screenshot(window, path):
    from PIL import ImageGrab

    window.lift()
    window.attributes("-topmost", True)
    window.update()
    sleep(0.28)
    ctypes.windll.dwmapi.DwmFlush()
    x, y = window.winfo_rootx(), window.winfo_rooty()
    box = (x, y, x + window.winfo_width(), y + window.winfo_height())
    ImageGrab.grab(bbox=box, all_screens=True).save(path)
    window.attributes("-topmost", False)


def text(parent, value, size=11, color=TEXT, background=PANEL, bold=False):
    return tk.Label(parent, text=value, font=(FONT, size, "bold" if bold else "normal"),
                    fg=color, bg=background, anchor="w", justify="left")


class Dashboard:
    def __init__(self, root, qemu, firmware, evidence, capture, display="none"):
        self.root, self.evidence, self.capture = root, evidence, capture
        self.events, self.commands, self.stop = Queue(), Queue(), Event()
        self.samples, self.lines = [], deque(maxlen=200)
        self.latest_health = None
        self.terminal = None
        self.matrix_window = None
        self.paused = False
        self.capture_step = 0
        self.stage_count = 0
        self.auto = tk.BooleanVar(value=False)
        self.scenario = 0
        self.status = 0
        self.error = None

        root.title("智能环境监测与异常预警 · STM32L475")
        root.geometry("1120x750+45+35")
        root.minsize(963, 700)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Dark.TButton", background="#20354a", foreground=TEXT, bordercolor=BORDER,
                        lightcolor=BORDER, darkcolor=BORDER, font=(FONT, 9), padding=(6, 3))
        style.map("Dark.TButton", background=[("active", "#345471"), ("pressed", "#2c5877")])
        style.configure("Tasks.Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=31)
        style.configure("Tasks.Treeview.Heading", background="#20354a", foreground=TEXT, font=(FONT, 10, "bold"))
        self.make_layout()
        self.thread = Thread(
            target=worker,
            args=(qemu, firmware, evidence, self.commands, self.events, self.stop, display),
            daemon=True,
        )
        self.thread.start()
        root.after(50, self.update)
        if capture:
            root.after(35_000, self.capture_timeout)

    def button(self, parent, title, command):
        return ttk.Button(parent, text=title, style="Dark.TButton", command=command)

    def make_layout(self):
        root = self.root
        mast = tk.Frame(root, bg=BG)
        mast.pack(fill="x", padx=24, pady=(18, 13))
        text(mast, "智能环境监测与异常预警", 22, background=BG, bold=True).pack(anchor="w")
        text(mast, "STM32L475  /  FreeRTOS  /  QEMU  /  USART1", 10, color=SOFT, background=BG).pack(anchor="w", pady=(2, 0))
        self.connection = text(mast, "正在连接仿真…", 11, BLUE, BG, True)
        self.connection.place(relx=1, x=-4, y=8, anchor="ne")

        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        left = tk.Frame(body, bg=PANEL, width=250, highlightbackground=BORDER, highlightthickness=1)
        left.pack(side="left", fill="y", padx=(0, 14))
        left.pack_propagate(False)
        text(left, "虚拟传感器", 13, bold=True).pack(fill="x", padx=14, pady=(12, 3))
        self.selected = text(left, "T01  正常环境", 10, BLUE)
        self.selected.pack(fill="x", padx=15, pady=(0, 8))
        scenarios = tk.Frame(left, bg=PANEL)
        scenarios.pack(fill="x", padx=12)
        short_names = ("正常", "高温", "干燥", "低光照", "复合异常", "恢复", "潮湿")
        for i, (option, name) in enumerate(zip(SCENARIOS, short_names)):
            self.button(scenarios, f"{option.code}  {name}", lambda i=i: self.select(i)).grid(
                row=i // 2, column=i % 2, sticky="ew", padx=2, pady=3)
        scenarios.grid_columnconfigure((0, 1), weight=1, uniform="scenario")
        chooser = tk.Checkbutton(left, text="循环演示场景", variable=self.auto, font=(FONT, 10),
                                 fg=TEXT, bg=PANEL, activeforeground=TEXT, activebackground=PANEL,
                                 selectcolor=BG, anchor="w", command=self.reset_stage)
        chooser.pack(fill="x", padx=13, pady=5)

        text(left, "自定义输入", 11, bold=True).pack(fill="x", padx=14, pady=(7, 4))
        inputs = tk.Frame(left, bg=PANEL)
        inputs.pack(fill="x", padx=14)
        self.entries = []
        for i, (name, unit, _, _, _) in enumerate(FIELDS):
            text(inputs, f"{name}  {unit}", 9, SOFT).grid(row=i, column=0, sticky="w", pady=2)
            entry = tk.Entry(inputs, bg=BG, fg=TEXT, insertbackground=TEXT, relief="flat", font=(FONT, 10), width=9)
            entry.grid(row=i, column=1, sticky="e", padx=(10, 0), pady=3, ipady=2)
            self.entries.append(entry)
        inputs.grid_columnconfigure(1, weight=1)
        self.fill_inputs(SCENARIOS[0].reading)
        controls = tk.Frame(left, bg=PANEL)
        controls.pack(fill="x", padx=12, pady=7)
        self.button(controls, "应用输入", self.apply_inputs).pack(side="left", expand=True, fill="x", padx=2)
        self.pause = self.button(controls, "暂停发送", self.toggle_pause)
        self.pause.pack(side="left", expand=True, fill="x", padx=2)

        text(left, "记录与取证", 11, bold=True).pack(fill="x", padx=14, pady=(8, 4))
        tools = tk.Frame(left, bg=PANEL)
        tools.pack(fill="x", padx=12)
        actions = (("串口日志", self.open_terminal), ("任务状态", self.open_tasks),
                   ("点阵截图", self.request_matrix), ("导出 CSV", self.export_csv))
        for index, (title, action) in enumerate(actions):
            self.button(tools, title, action).grid(row=index // 2, column=index % 2, sticky="ew", padx=2, pady=3)
        tools.grid_columnconfigure((0, 1), weight=1, uniform="action")

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        state = tk.Frame(right, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        state.pack(fill="x", pady=(0, 12))
        self.alarm = text(state, "等待采样", 17, SOFT, bold=True)
        self.alarm.pack(anchor="w", padx=16, pady=(10, 2))
        self.detail = text(state, "正在启动 FreeRTOS 任务", 10, SOFT)
        self.detail.pack(anchor="w", padx=16, pady=(0, 10))

        self.cards = []
        for name, unit, _, _, _ in FIELDS:
            section = tk.Frame(right, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
            section.pack(fill="both", expand=True, pady=(0, 8))
            heading = tk.Frame(section, bg=PANEL)
            heading.pack(fill="x", padx=14, pady=(6, 2))
            text(heading, name, 11, bold=True).pack(side="left")
            value = text(heading, f"— {unit}", 12, bold=True)
            value.pack(side="right")
            canvas = tk.Canvas(section, bg=PANEL, bd=0, highlightthickness=0, height=62)
            canvas.pack(fill="both", expand=True, padx=12, pady=(0, 5))
            index = len(self.cards)
            canvas.bind("<Configure>", lambda _e, i=index: self.draw_chart(i))
            self.cards.append((value, canvas))

        self.health_text = text(right, "监控任务等待首条心跳", 10, SOFT, BG)
        self.health_text.pack(fill="x", pady=(4, 0))

    def fill_inputs(self, reading):
        for entry, raw, (_, _, scale, _, _) in zip(self.entries, reading, FIELDS):
            entry.delete(0, "end")
            entry.insert(0, f"{raw / scale:.1f}" if scale != 1 else str(raw))

    def select(self, index):
        self.scenario = index
        scenario = SCENARIOS[index]
        self.selected.config(text=f"{scenario.code}  {scenario.name}")
        self.fill_inputs(scenario.reading)
        self.commands.put(("reading", scenario.reading))
        self.paused = False
        self.pause.configure(text="暂停发送")
        self.reset_stage()

    def reset_stage(self):
        self.stage_count = 0

    def apply_inputs(self):
        try:
            reading = tuple(round(float(entry.get()) * spec[2]) for entry, spec in zip(self.entries, FIELDS))
            if not all(low <= value <= high for value, (low, high) in zip(reading, ((-200, 800), (0, 1000), (0, 5000)))):
                raise ValueError
        except (OverflowError, ValueError):
            messagebox.showerror("输入范围", "温度 -20～80 °C，湿度 0～100%，光照 0～5000 lx。", parent=self.root)
            return
        self.auto.set(False)
        self.selected.config(text="自定义采样")
        self.commands.put(("reading", reading))
        self.paused = False
        self.pause.configure(text="暂停发送")

    def toggle_pause(self):
        self.paused = not self.paused
        self.commands.put(("pause", self.paused))
        self.pause.configure(text="恢复发送" if self.paused else "暂停发送")

    def draw_chart(self, index):
        if index >= len(self.cards):
            return
        _, canvas = self.cards[index]
        _, unit, scale, threshold, color = FIELDS[index]
        series = self.samples[-45:]
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 60 or height < 36:
            return
        start, end = 45, width - 110
        top, bottom = 8, height - 13
        thresholds = ((threshold, "≤" if index else "≥"), (85, "≥")) if index == 1 else ((threshold, "≤" if index else "≥"),)
        values = [limit for limit, _ in thresholds] + [s.filtered[index] / scale for s in series]
        low, high = min(values), max(values)
        margin = max(1.0, (high - low) * 0.10)
        low, high = low - margin, high + margin

        def y(value):
            return bottom - (value - low) * (bottom - top) / (high - low)

        for point in (top, (top + bottom) / 2, bottom):
            canvas.create_line(start, point, end, point, fill=BORDER)
        canvas.create_text(start - 9, top, text=f"{high:g}", fill=SOFT, anchor="e", font=(FONT, 8))
        canvas.create_text(start - 9, bottom, text=f"{low:g}", fill=SOFT, anchor="e", font=(FONT, 8))
        for limit, operator in thresholds:
            canvas.create_line(start, y(limit), end, y(limit), fill=SOFT, dash=(4, 4))
            canvas.create_text(end + 9, y(limit), anchor="w", text=f"{operator} {limit} {unit}", fill=SOFT, font=(FONT, 8))
        if not series:
            return
        coords = []
        for j, sample in enumerate(series):
            coords.extend((start + j * (end - start) / max(1, len(series) - 1), y(sample.filtered[index] / scale)))
        if len(coords) >= 4:
            canvas.create_line(*coords, fill=color, width=2.4)
        x, point = coords[-2:]
        canvas.create_oval(x - 3, point - 3, x + 3, point + 3, fill=color, outline="")

    def update(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            if kind == "line":
                self.lines.append(value)
                if self.terminal is not None and self.terminal.winfo_exists():
                    self.add_terminal(value)
            elif kind == "ready":
                self.connection.config(text="●  USART1 已连接", fg=TEAL)
            elif kind == "sample":
                self.show_sample(value)
            elif kind == "health":
                self.show_health(value)
            elif kind == "matrix":
                self.show_matrix(value)
            elif kind == "error":
                self.connection.config(text="仿真连接中断", fg=RED)
                self.detail.config(text=value)
                self.error = value
                if self.capture:
                    self.close()
        if not self.stop.is_set():
            self.root.after(50, self.update)

    def show_sample(self, sample):
        self.samples.append(sample)
        self.status = sample.level
        title, color = (("正常", TEAL), ("预警", YELLOW), ("严重异常", RED))[sample.level]
        self.alarm.config(text=f"{title}  ·  {flag_names(sample.active)}" if sample.level else title, fg=color)
        self.detail.config(text=f"KNN 分类 {LABELS[sample.label]}   当前规则 {flag_names(sample.requested)}   样本 #{sample.sequence}   tick {sample.tick}")
        for i, (_, unit, scale, _, color) in enumerate(FIELDS):
            current = sample.filtered[i] / scale
            self.cards[i][0].config(text=f"{current:g} {unit}", fg=color)
            self.draw_chart(i)
        self.stage_count += 1
        if self.capture:
            self.capture_progress(sample)
        elif self.auto.get() and self.stage_count >= 8 and not self.paused:
            self.select((self.scenario + 1) % len(SCENARIOS))

    def show_health(self, value):
        self.latest_health = value
        self.connection.config(text="●  数据断流" if value.stale else "●  USART1 已连接", fg=YELLOW if value.stale else TEAL)
        self.health_text.config(text=f"FreeRTOS 5 个任务   │   接收 {value.received}   处理 {value.completed}   "
                                     f"拒绝 {value.rejected}   │   最小空闲栈 {value.stack_words} words   │   tick {value.tick}")
        if value.stale and self.samples:
            self.alarm.config(text="数据断流  ·  保留上次确认状态", fg=YELLOW)

    def open_terminal(self):
        if self.terminal is not None and self.terminal.winfo_exists():
            self.terminal.lift()
            return self.terminal
        terminal = tk.Toplevel(self.root)
        self.terminal = terminal
        terminal.title("USART1 串口采集日志")
        terminal.geometry("950x420+100+135")
        terminal.configure(bg=BG)
        text(terminal, "USART1 串口采集日志", 17, background=BG, bold=True).pack(fill="x", padx=17, pady=(12, 3))
        text(terminal, "TX 为上位机采样帧，RX 为 STM32 返回的处理结果和运行心跳。", 10, SOFT, BG).pack(fill="x", padx=18)
        self.terminal_text = tk.Text(terminal, bg="#070f18", fg=TEXT, relief="flat", wrap="none",
                                     font=("Consolas", 11), padx=13, pady=10, state="disabled")
        self.terminal_text.pack(fill="both", expand=True, padx=17, pady=(10, 15))
        self.terminal_text.tag_configure("TX", foreground=BLUE)
        self.terminal_text.tag_configure("RX", foreground=TEAL)
        for line in self.lines:
            self.add_terminal(line)
        return terminal

    def add_terminal(self, value):
        self.terminal_text.configure(state="normal")
        self.terminal_text.insert("end", value + "\n", value[:2])
        if int(self.terminal_text.index("end-1c").split(".")[0]) > 201:
            self.terminal_text.delete("1.0", "2.0")
        self.terminal_text.see("end")
        self.terminal_text.configure(state="disabled")

    def open_tasks(self):
        window = tk.Toplevel(self.root, bg=BG)
        window.title("FreeRTOS 任务运行数据")
        window.geometry("760x418+170+150")
        text(window, "FreeRTOS 任务运行数据", 17, background=BG, bold=True).pack(fill="x", padx=19, pady=(14, 8))
        table = ttk.Treeview(window, columns=("name", "priority", "interface"), show="headings", height=5, style="Tasks.Treeview")
        for name, title, width in (("name", "任务", 155), ("priority", "优先级", 80), ("interface", "运行职责", 465)):
            table.heading(name, text=title)
            table.column(name, width=width, anchor="center" if name == "priority" else "w")
        for row in (("CommTask", 4, "USART1 收发与帧校验"), ("SensorTask", 3, "三点中值滤波"),
                    ("AnalysisTask", 2, "归一化 KNN 和阈值位掩码"), ("AlarmTask", 3, "三次连续确认与 DM163 扫描"),
                    ("MonitorTask", 1, "软件定时器通知与队列处理统计")):
            table.insert("", "end", values=row)
        table.pack(fill="x", padx=19, pady=5)
        text(window, "实际心跳快照", 12, background=BG, bold=True).pack(fill="x", padx=19, pady=(10, 3))
        value = self.latest_health
        status = (f"tick {value.tick}    已接收 {value.received}    已处理 {value.completed}    拒绝 {value.rejected}\n"
                  f"应用任务最小空闲栈 {value.stack_words} words    断流标志 {value.stale}") if value else "等待首条心跳"
        text(window, status, 11, TEAL, BG).pack(fill="x", padx=19, pady=6)
        return window

    def request_matrix(self):
        now = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.commands.put(("matrix", self.evidence / f"live-matrix-{now}.png"))

    def show_matrix(self, path):
        if self.matrix_window is not None and self.matrix_window.winfo_exists():
            self.matrix_window.destroy()
        window = tk.Toplevel(self.root, bg=BG)
        self.matrix_window = window
        window.title("QEMU DM163 点阵")
        text(window, "QEMU DM163 点阵帧缓冲", 14, background=BG, bold=True).pack(fill="x", padx=13, pady=8)
        window.preview = tk.PhotoImage(file=path).subsample(2, 2)
        tk.Label(window, image=window.preview, bg=BG).pack(padx=10, pady=8)
        text(window, path.name, 9, SOFT, BG).pack(padx=10, pady=(0, 8))

    def export_csv(self):
        if not self.samples:
            messagebox.showinfo("采样记录", "收到采样后即可导出。", parent=self.root)
            return
        path = filedialog.asksaveasfilename(parent=self.root, initialdir=self.evidence,
                                            initialfile="live-samples.csv", defaultextension=".csv",
                                            filetypes=[("CSV", "*.csv")])
        if path:
            with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(CSV_FIELDS)
                writer.writerows(sample_row(sample) for sample in self.samples)

    def capture_progress(self, sample):
        if self.stage_count < 6:
            return
        if (self.capture_step, sample.active) == (0, 0):
            screenshot(self.root, self.evidence / "dashboard-normal.png")
            terminal = self.open_terminal()
            screenshot(terminal, self.evidence / "uart-acquisition.png")
            terminal.destroy()
            self.capture_step = 1
            self.select(1)
        elif (self.capture_step, sample.active) == (1, 1):
            screenshot(self.root, self.evidence / "dashboard-warning.png")
            self.capture_step = 2
            self.select(4)
        elif (self.capture_step, sample.active) == (2, 3):
            screenshot(self.root, self.evidence / "dashboard-critical.png")
            tasks = self.open_tasks()
            screenshot(tasks, self.evidence / "freertos-tasks.png")
            tasks.destroy()
            self.capture_step = 3
            self.close()

    def capture_timeout(self):
        if self.capture_step < 3:
            self.error = self.error or "Timed out capturing live dashboard evidence."
            self.close()

    def close(self):
        self.stop.set()
        if self.thread.is_alive():
            self.root.after(80, self.close)
        else:
            self.root.destroy()


def launch(qemu, firmware, evidence, capture=False, display="none"):
    ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    app = Dashboard(root, qemu, firmware, evidence, capture, display)
    root.mainloop()
    if capture and (app.error or app.capture_step < 3):
        raise RuntimeError(app.error or "The live capture did not finish.")

"""Windows desktop interface for the SZU campus keepalive client."""
from __future__ import annotations

import sys

if __name__ == '__main__' and sys.argv[1:2] == ['--network-probe']:
    import campus_network
    raise SystemExit(campus_network.probe_entrypoint(sys.argv[2:]))

import argparse
import ctypes
from dataclasses import asdict
from datetime import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
from pathlib import Path
import queue
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
import webbrowser

import campus_core as core
import campus_tray
from campus_background import ASSET_DIR, BackgroundSlideshow
from campus_theme import GlassSurface, GlassTabs
from campus_controls import NumberStepper

MODE_LABELS = {'自动兼容两区': 'auto', '仅教学区': 'teaching', '仅宿舍区': 'dorm'}


class CampusApp:
    def __init__(self, root, autostart=False, initial_probe=True, start_immediately=False):
        self.root = root
        self.autostart = autostart
        self.worker = None
        self.stopping = False
        self.pending_start = False
        self.events = queue.Queue()
        self.next_check = None
        self.last_result = None
        self.closed = False
        self.tray = None
        self.hidden_to_tray = False
        self.hide_notice_shown = False
        self.background = None
        self.background_resize_token = None
        self.background_layout = None
        self.background_preferences = core.DATA_DIR / 'appearance.json'
        self.background_paused = False
        background_interval = 15.0
        try:
            appearance = json.loads(self.background_preferences.read_text(encoding='utf-8'))
            background_interval = BackgroundSlideshow.valid_interval(appearance.get('interval_seconds', 15))
            self.background_paused = bool(appearance.get('paused', False))
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        self.background_seconds = background_interval
        self.store = core.SettingsStore()
        self.run_store = core.RunStateStore()
        self.startup = core.AutoStart()
        self.config_error = ''
        self.run_state_error = ''
        try:
            settings = self.store.load()
        except ValueError as exc:
            settings = core.Settings()
            self.config_error = str(exc)
        self.settings = settings
        try:
            self.desired_running = self.run_store.load()
        except ValueError as exc:
            self.desired_running = False
            self.run_state_error = str(exc)
        if start_immediately:
            self.desired_running = True
        core.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger('campus_gui')
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        self.handler = RotatingFileHandler(core.DATA_DIR / 'keepalive.log', maxBytes=150_000,
                                            backupCount=2, encoding='utf-8')
        self.handler.setFormatter(logging.Formatter('%(asctime)s %(message)s', '%Y-%m-%d %H:%M:%S %z'))
        self.logger.addHandler(self.handler)
        self._build_ui()
        self.root.protocol('WM_DELETE_WINDOW', self.hide_window)
        self.root.report_callback_exception = self.callback_error
        self.create_tray()
        self.refresh_startup()
        launch_text = '随 Windows 登录自动启动。' if autostart else (
            '手动启动；立即开始保活。' if start_immediately else '手动启动；恢复上次的保活开关。')
        self.log('启动方式：' + launch_text)
        if self.config_error:
            self.log(self.config_error)
            self.login_state.set('配置需要重新填写')
        if self.run_state_error:
            self.log(self.run_state_error)
        self.root.after(100, self.poll)
        self.root.after(200, self.tick)
        # The GUI smoke test disables all automatic work with initial_probe=False.
        if initial_probe or autostart or start_immediately:
            self.root.after(300, self.resume_keepalive)

    def _build_ui(self):
        root = self.root
        root.title(core.APP_TITLE)
        # Tk font sizes scale with Windows DPI; fixed pixel dimensions hid the logs.
        scale = max(1.0, root.winfo_fpixels('1i') / 96)
        width = min(round(720 * scale), root.winfo_screenwidth() - 60)
        height = min(round(760 * scale), root.winfo_screenheight() - 100)
        root.geometry(f'{width}x{height}')
        root.minsize(min(width, round(660 * scale)), min(height, round(690 * scale)))
        root.configure(bg='#f5f7fa')
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', font=('Microsoft YaHei UI', 10), background='#ffffff', foreground='#243047')
        style.configure('TButton', padding=(12, 8), background='white', bordercolor='#a8afbb',
                        lightcolor='white', darkcolor='#a8afbb', focusthickness=2, focuscolor='#994b65')
        style.map('TButton', background=[('active', '#f6edf1'), ('pressed', '#ead8e0')],
                  foreground=[('disabled', '#767e8a')])
        style.configure('Accent.TButton', background='#f5e9ee', foreground='#71354b',
                        font=('Microsoft YaHei UI', 10, 'bold'), bordercolor='#ad778c')
        style.map('Accent.TButton', background=[('active', '#ead5df'), ('disabled', '#eeeef1')])
        style.configure('TNotebook', background='#f5f7fa', borderwidth=0)
        style.configure('TNotebook.Tab', padding=(18, 9), background='#f1f3f6')
        style.map('TNotebook.Tab', background=[('selected', 'white')],
                  foreground=[('selected', '#71354b')])
        style.configure('Startup.TCheckbutton', font=('Microsoft YaHei UI', 10, 'bold'),
                        background='white', padding=(round(12 * scale), round(10 * scale)),
                        indicatorsize=round(24 * scale), indicatormargin=(0, 0, round(10 * scale), 0),
                        indicatorbackground='white', indicatorforeground='white',
                        upperbordercolor='#64748b', lowerbordercolor='#64748b',
                        focuscolor='#245eda', focusthickness=2)
        style.map('Startup.TCheckbutton',
                  background=[('selected', '#e5edff'), ('active', '#e5edff')],
                  foreground=[('selected', '#174fc6')],
                  indicatorbackground=[('selected', '#245eda')],
                  upperbordercolor=[('selected', '#245eda')],
                  lowerbordercolor=[('selected', '#245eda')])
        style.configure('Page.TFrame', background='white')
        style.configure('Page.TLabel', background='white')
        style.configure('Status.TLabel', background='white', font=('Microsoft YaHei UI', 16, 'bold'))
        style.configure('Small.TLabel', foreground='#53657b', font=('Microsoft YaHei UI', 9))
        style.configure('Hint.TLabel', background='white', foreground='#53657b', font=('Microsoft YaHei UI', 9))
        for input_style in ('TEntry', 'TSpinbox', 'TCombobox'):
            style.configure(input_style, fieldbackground='white', padding=6, foreground='#243047',
                            bordercolor='#9ba7b9', lightcolor='white', darkcolor='#9ba7b9')
            style.map(input_style, bordercolor=[('focus', '#994b65')],
                      fieldbackground=[('readonly', 'white')], foreground=[('readonly', '#243047')])
        style.configure('Stepper.TButton', font=('Microsoft YaHei UI', 13, 'bold'), padding=(8, 4))
        style.configure('Wallpaper.TButton', padding=(8, 4), font=('Microsoft YaHei UI', 9))
        outer = ttk.Frame(root, padding=round(16 * scale))
        outer.pack(fill='both', expand=True)
        header = ttk.Frame(outer, padding=(10, 10))
        header.pack(fill='x', pady=(round(16 * scale), round(18 * scale)))
        ttk.Label(header, text='校园网保活 · 版本2', font=('Microsoft YaHei UI', 19, 'bold')).pack(anchor='w')
        self.clock = tk.StringVar(value='系统时间：—')
        ttk.Label(header, textvariable=self.clock, style='Small.TLabel').pack(anchor='w', pady=(4, 0))

        # Keep shared controls outside the notebook so actions use the same form
        # values even when the account page is hidden.
        wallpaper_bar = ttk.Frame(outer, padding=(8, 6))
        wallpaper_bar.pack(side='bottom', fill='x', pady=(round(10 * scale), 0))
        self.background_caption = tk.StringVar(value='背景图片')
        ttk.Label(wallpaper_bar, textvariable=self.background_caption, style='Small.TLabel').pack(side='left')
        self.next_background_button = ttk.Button(wallpaper_bar, text='下一张', style='Wallpaper.TButton',
                                                 command=lambda: self.background.next())
        self.next_background_button.pack(side='right', padx=(4, 0))
        self.previous_background_button = ttk.Button(wallpaper_bar, text='上一张', style='Wallpaper.TButton',
                                                     command=lambda: self.background.previous())
        self.previous_background_button.pack(side='right', padx=(4, 0))
        self.pause_background_button = ttk.Button(wallpaper_bar,
                text='继续轮换' if self.background_paused else '暂停轮换', style='Wallpaper.TButton',
                command=self.toggle_background)
        self.pause_background_button.pack(side='right', padx=(4, 0))
        footer = ttk.Frame(outer, padding=6)
        footer.pack(side='bottom', fill='x', pady=(round(12 * scale), 0))
        for column in range(3):
            footer.columnconfigure(column, weight=1)
        self.start_button = ttk.Button(footer, text='开始保活', style='Accent.TButton', command=self.start)
        self.start_button.grid(row=0, column=0, sticky='ew', padx=(0, 6))
        self.check_button = ttk.Button(footer, text='立即检查 / 登录', command=self.check_now)
        self.check_button.grid(row=0, column=1, sticky='ew', padx=3)
        self.stop_button = ttk.Button(footer, text='停止保活', command=self.stop, state='disabled')
        self.stop_button.grid(row=0, column=2, sticky='ew', padx=(6, 0))
        self.save_button = ttk.Button(footer, text='保存设置', command=self.save)
        self.save_button.grid(row=1, column=0, sticky='ew', padx=(0, 6), pady=(6, 0))
        ttk.Button(footer, text='打开认证网页', command=self.open_portal).grid(
            row=1, column=1, sticky='ew', padx=3, pady=(6, 0))
        ttk.Button(footer, text='隐藏到托盘', command=self.hide_window).grid(
            row=1, column=2, sticky='ew', padx=(6, 0), pady=(6, 0))

        self.notebook = ttk.Notebook(outer, takefocus=True)
        self.notebook.pack(fill='both', expand=True)
        self.overview_tab = ttk.Frame(self.notebook, style='Page.TFrame', padding=round(12 * scale))
        self.settings_tab = ttk.Frame(self.notebook, style='Page.TFrame', padding=round(20 * scale))
        self.logs_tab = ttk.Frame(self.notebook, style='Page.TFrame', padding=round(12 * scale))
        for page, title in ((self.overview_tab, '概览'), (self.settings_tab, '账号与设置'),
                            (self.logs_tab, '日志')):
            self.notebook.add(page, text=title)
        self.notebook.enable_traversal()
        tabs = GlassTabs(outer, self.notebook)
        tabs.pack(fill='x', before=self.notebook)
        for number, page in enumerate((self.overview_tab, self.settings_tab, self.logs_tab), 1):
            root.bind(f'<Alt-Key-{number}>', lambda event, target=page: self.notebook.select(target))
        root.bind('<Control-s>', lambda event: self.save())

        overview = self.overview_tab
        overview.columnconfigure(1, weight=1)
        overview.rowconfigure(8, weight=1)
        ttk.Label(overview, text='校园网认证', style='Page.TLabel').grid(row=0, column=0, sticky='nw', padx=(0, 22), pady=(5, 0))
        self.login_state = tk.StringVar(value='尚未检查')
        self.status_label = ttk.Label(overview, textvariable=self.login_state, style='Status.TLabel')
        self.status_label.grid(row=0, column=1, sticky='ew')
        self.account_status = tk.StringVar(value='等待认证检查')
        overview.rowconfigure(1, minsize=round(10 * scale))

        ttk.Label(overview, text='外网连接', style='Page.TLabel').grid(row=2, column=0, sticky='nw', pady=(5, 0))
        self.internet_state = tk.StringVar(value='未知')
        self.internet_label = ttk.Label(overview, textvariable=self.internet_state, style='Status.TLabel')
        self.internet_label.grid(row=2, column=1, sticky='ew')
        self.internet_status = tk.StringVar(value='尚未检测')
        internet_hint = ttk.Label(overview, textvariable=self.internet_status, style='Hint.TLabel')
        internet_hint.grid(row=3, column=1, sticky='ew', pady=(3, 8))

        ttk.Label(overview, text='保活状态', style='Page.TLabel').grid(row=4, column=0, sticky='nw')
        self.running_state = tk.StringVar(value='保活：未启动')
        running_label = ttk.Label(overview, textvariable=self.running_state, style='Page.TLabel')
        running_label.grid(row=4, column=1, sticky='ew')
        times = ttk.Frame(overview, style='Page.TFrame')
        times.grid(row=5, column=1, sticky='ew', pady=(4, 8))
        self.last_check_text = tk.StringVar(value='最近检查：—')
        self.next_check_text = tk.StringVar(value='下次检查：—')
        self.check_time = tk.StringVar(value='最近检查：—    下次检查：—')
        ttk.Label(times, textvariable=self.last_check_text, style='Hint.TLabel').pack(anchor='w')
        ttk.Label(times, textvariable=self.next_check_text, style='Hint.TLabel').pack(anchor='w', pady=(3, 0))

        startup_row = ttk.Frame(overview, style='Page.TFrame')
        startup_row.grid(row=6, column=0, columnspan=2, sticky='ew', pady=(0, 8))
        self.startup_text = tk.StringVar(value='正在检查…')
        self.startup_checked = tk.BooleanVar(value=False)
        self.startup_label = tk.StringVar(value='开机自动保活：正在检查…')
        self.startup_check = ttk.Checkbutton(startup_row, textvariable=self.startup_label,
                                            variable=self.startup_checked, command=self.toggle_startup,
                                            style='Startup.TCheckbutton', takefocus=True, cursor='hand2')
        self.startup_check.pack(anchor='w')

        self.details_button = ttk.Button(overview, text='展开连接详情', command=self.toggle_details, takefocus=True)
        self.details_button.grid(row=7, column=0, columnspan=2, sticky='w')
        self.details_frame = ttk.Frame(overview, style='Page.TFrame')
        self.details_frame.grid(row=8, column=0, columnspan=2, sticky='nsew', pady=(8, 0))
        self.details_frame.rowconfigure(0, weight=1)
        self.details_frame.columnconfigure(0, weight=1)
        self.connection_details = tk.StringVar(value='尚无连接记录')
        self.details_text = scrolledtext.ScrolledText(self.details_frame, height=3, wrap='word',
                                                      font=('Microsoft YaHei UI', 9), bg='#f5f7fa',
                                                      fg='#53657b', relief='flat', state='disabled', padx=8, pady=6)
        self.details_text.grid(row=0, column=0, sticky='nsew')
        self.details_frame.grid_remove()
        self.details_expanded = False
        wrap_labels = (self.status_label, self.internet_label, internet_hint, running_label)
        overview.bind('<Configure>', lambda event: [label.configure(
            wraplength=max(150, event.width - round(155 * scale))) for label in wrap_labels])

        config = self.settings_tab
        config.columnconfigure(1, weight=1)
        self.username = tk.StringVar(value=self.settings.username)
        self.password = tk.StringVar(value=self.settings.password)
        self.interval = tk.StringVar(value=f'{self.settings.interval_minutes:g}')
        self.mode = tk.StringVar(value=next(k for k, v in MODE_LABELS.items() if v == self.settings.mode))
        ttk.Label(config, text='账号', style='Page.TLabel').grid(row=0, column=0, sticky='w', padx=(0, 18), pady=8)
        self.username_entry = ttk.Entry(config, textvariable=self.username)
        self.username_entry.grid(row=0, column=1, sticky='ew', pady=8)
        ttk.Label(config, text='密码', style='Page.TLabel').grid(row=1, column=0, sticky='w', pady=8)
        self.password_entry = ttk.Entry(config, textvariable=self.password, show='●')
        self.password_entry.grid(row=1, column=1, sticky='ew', pady=8)
        ttk.Label(config, text='保活间隔 / 分钟', style='Page.TLabel').grid(row=2, column=0, sticky='w', pady=8)
        self.keepalive_stepper = NumberStepper(config, self.interval, .5, 1440, .5)
        self.keepalive_stepper.grid(row=2, column=1, sticky='ew', pady=8)
        ttk.Label(config, text='认证区域', style='Page.TLabel').grid(row=3, column=0, sticky='w', pady=8)
        ttk.Combobox(config, textvariable=self.mode, values=list(MODE_LABELS), state='readonly').grid(
            row=3, column=1, sticky='ew', pady=8)
        self.settings_notice = tk.StringVar(value='填写账号和密码后，点击“开始保活”。' if not (
            self.settings.username and self.settings.password) else '')
        ttk.Label(config, textvariable=self.settings_notice, style='Hint.TLabel', wraplength=round(460 * scale)).grid(
            row=4, column=0, columnspan=2, sticky='w', pady=(16, 0))
        ttk.Separator(config).grid(row=5, column=0, columnspan=2, sticky='ew', pady=(16, 8))
        ttk.Label(config, text='换图间隔 / 秒', style='Page.TLabel').grid(row=6, column=0, sticky='w', pady=8)
        background_options = ttk.Frame(config, style='Page.TFrame')
        background_options.grid(row=6, column=1, sticky='ew', pady=8)
        background_options.columnconfigure(0, weight=1)
        self.background_interval = tk.StringVar(value=f'{self.background_seconds:g}')
        self.background_stepper = NumberStepper(background_options, self.background_interval, 5, 3600, 5)
        self.background_interval_entry = self.background_stepper.entry
        self.background_stepper.grid(row=0, column=0, sticky='ew')
        ttk.Button(background_options, text='应用', command=self.apply_background_settings).grid(row=0, column=1, padx=(8, 0))
        self.background_notice = tk.StringVar(value='')
        ttk.Label(config, textvariable=self.background_notice, style='Hint.TLabel',
                  wraplength=round(460 * scale)).grid(row=7, column=0, columnspan=2, sticky='w', pady=(4, 0))

        self.log_text = scrolledtext.ScrolledText(self.logs_tab, height=8, wrap='word', font=('Microsoft YaHei UI', 9),
                                                bg='white', fg='#26394f', relief='flat', state='disabled')
        self.log_text.pack(fill='both', expand=True)
        if self.config_error or not (self.settings.username and self.settings.password):
            self.notebook.select(self.settings_tab)
        # Separate from the window's close button: this actually terminates the app.
        menu = tk.Menu(root)
        program = tk.Menu(menu, tearoff=False)
        program.add_command(label='隐藏到托盘', command=self.hide_window)
        program.add_separator()
        program.add_command(label='退出程序（保留保活状态）', command=self.close)
        menu.add_cascade(label='程序', menu=program)
        root.configure(menu=menu)
        self.glass = GlassSurface(root, outer, ((header, .70), (tabs, .70), (self.notebook, .70),
                                                (footer, .70), (wallpaper_bar, .70)))
        self.background = BackgroundSlideshow(root, ASSET_DIR, self.paint_background,
                                               interval_seconds=self.background_seconds)
        if self.background_paused or root.state() in ('withdrawn', 'iconic'):
            self.background.pause()
        root.bind('<Configure>', self.schedule_background_resize, add='+')
        root.bind('<FocusIn>', self.schedule_background_resize, add='+')
        root.bind('<FocusOut>', self.schedule_background_resize, add='+')
        root.bind('<Map>', self.background_visibility, add='+')
        root.bind('<Unmap>', self.background_visibility, add='+')
        self.notebook.bind('<<NotebookTabChanged>>', self.schedule_background_resize, add='+')
        self.schedule_background_resize()

    def paint_background(self, frame):
        if not self.closed and frame.size == (self.root.winfo_width(), self.root.winfo_height()):
            self.glass.paint(frame)
            if self.background_caption.get() != self.background.title:
                self.background_caption.set(self.background.title)

    def schedule_background_resize(self, event=None):
        if self.closed:
            return
        if self.background_resize_token is not None:
            self.root.after_cancel(self.background_resize_token)
        self.background_resize_token = self.root.after(100, self.resize_background)

    def resize_background(self):
        self.background_resize_token = None
        if not self.closed and self.background and self.root.state() not in ('withdrawn', 'iconic'):
            layout = (self.root.winfo_width(), self.root.winfo_height(), self.glass.layout_signature())
            if layout == self.background_layout:
                return
            self.background_layout = layout
            self.background.resize(self.root.winfo_width(), self.root.winfo_height())

    def background_visibility(self, event=None):
        if self.closed or not self.background or (event is not None and event.widget != self.root):
            return
        if self.root.state() in ('withdrawn', 'iconic') or self.hidden_to_tray or self.background_paused:
            self.background.pause()
        else:
            self.background.resume()
            self.schedule_background_resize()

    def save_background_preferences(self):
        data = {'interval_seconds': self.background_seconds, 'paused': self.background_paused}
        try:
            temporary = self.background_preferences.with_suffix('.tmp')
            temporary.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
            temporary.replace(self.background_preferences)
        except OSError as exc:
            self.log('背景设置未保存：' + str(exc))
            self.background_notice.set('背景设置未保存，请检查程序目录是否可写。')

    def toggle_background(self):
        self.background_paused = not self.background_paused
        self.pause_background_button.configure(text='继续轮换' if self.background_paused else '暂停轮换')
        self.background_visibility()
        self.save_background_preferences()

    def apply_background_settings(self):
        try:
            seconds = BackgroundSlideshow.valid_interval(self.background_interval.get())
        except ValueError as exc:
            self.background_notice.set(str(exc))
            return
        self.background_seconds = seconds
        self.background_interval.set(f'{seconds:g}')
        self.background.set_interval(seconds)
        self.background_notice.set('')
        self.save_background_preferences()

    def toggle_details(self):
        self.details_expanded = not self.details_expanded
        if self.details_expanded:
            self.details_frame.grid()
            self.details_button.configure(text='收起连接详情')
        else:
            self.details_frame.grid_remove()
            self.details_button.configure(text='展开连接详情')

    def create_tray(self):
        try:
            self.tray = campus_tray.TrayIcon(lambda action: self.events.put(('tray', action)))
        except Exception as exc:
            self.tray = None
            self.log(f'托盘暂不可用（{type(exc).__name__}）；窗口将保持可见，可通过“程序”菜单退出。')

    def hide_window(self):
        if self.closed:
            return
        if self.tray is None:
            self.create_tray()
        if self.tray is None or not self.tray.ensure_visible():
            self.show_window()
            messagebox.showwarning('暂时无法隐藏到托盘',
                                   '未能创建托盘图标，窗口会保持可见。\n可先最小化；要停止并退出，请用“程序 → 退出程序”。',
                                   parent=self.root)
            return
        self.root.withdraw()
        self.hidden_to_tray = True
        self.background.pause()
        running = self.worker is not None and not self.worker.once
        status = '定时保活继续运行。' if running else '窗口已隐藏；未开启定时保活。'
        self.log('已隐藏到右下角托盘；' + status)
        if not self.hide_notice_shown:
            self.tray.notify(status + '\n点击蓝色 N 图标恢复窗口；右键可退出程序。')
            self.hide_notice_shown = True

    def show_window(self):
        if self.closed:
            return
        hidden = self.hidden_to_tray
        self.hidden_to_tray = False
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.background_visibility()
        if hidden:
            self.log('窗口已从托盘恢复。')

    def tray_action(self, action):
        if action == 'show':
            self.show_window()
        elif action == 'start':
            # Surface validation dialogs if the saved credentials/settings need attention.
            self.show_window()
            self.start()
        elif action == 'stop':
            self.stop()
        elif action == 'exit':
            self.close()
        elif action == 'shutdown':
            self.close(force=True)
        elif action == 'unavailable':
            self.show_window()
            self.log('托盘图标暂不可用，已恢复窗口。')

    def log(self, text):
        text = core.Redactor([self.password.get()]).clean(str(text))
        self.logger.info(text)
        self.log_text.configure(state='normal')
        self.log_text.insert('end', f'[{core.system_time()}] {text}\n')
        lines = int(self.log_text.index('end-1c').split('.')[0])
        if lines > 300:
            self.log_text.delete('1.0', f'{lines-300}.0')
        self.log_text.see('end')
        self.log_text.configure(state='disabled')

    def read_form(self):
        value = core.Settings(self.username.get(), self.password.get(),
                              core.validate_interval(self.interval.get()), MODE_LABELS[self.mode.get()])
        value.validate()
        return value

    def save(self, quiet=False):
        try:
            settings = self.read_form()
            self.store.save(settings)
            self.settings = settings
            self.config_error = ''
            self.settings_notice.set(f'已保存，保活间隔 {settings.interval_minutes:g} 分钟。')
            if self.worker and not self.worker.once:
                self.worker.update(settings)
            if not quiet:
                self.log(f'设置已保存；正常保活间隔 {settings.interval_minutes:g} 分钟。')
            return True
        except (OSError, ValueError, KeyError) as exc:
            self.log('设置未保存：' + str(exc))
            self.settings_notice.set(str(exc))
            self.notebook.select(self.settings_tab)
            messagebox.showerror('设置未保存', str(exc), parent=self.root)
            return False

    def remember_running(self, enabled):
        self.desired_running = enabled
        try:
            self.run_store.save(enabled)
            self.run_state_error = ''
        except OSError:
            self.run_state_error = '保活开关未能保存；本次操作已生效，但下次启动可能无法恢复，请检查文件权限和磁盘空间。'
            self.log(self.run_state_error)

    def resume_keepalive(self):
        if self.closed:
            return
        if not self.settings.username or not self.settings.password:
            self.notebook.select(self.settings_tab)
            self.log('尚未保存账号或密码，未自动开启保活；请填写后点击“开始保活”。')
            if not self.config_error:
                self.login_state.set('等待填写账号密码')
            return
        if self.desired_running:
            self.start(automatic=True)
        else:
            self.running_state.set('保活：已停止（可点击开始）')
            self.log('上次保活为关闭状态，本次保持停止。')

    def refresh_startup(self):
        state = self.startup.state()
        self.startup_checked.set(state == 'enabled')
        self.startup_text.set({'enabled': '已开启', 'disabled': '未开启', 'different': '启动项指向其他位置', 'error': '无法读取状态'}[state])
        self.startup_label.set('开机自动保活：' + {
            'enabled': '已开启', 'disabled': '已关闭',
            'different': '需更新启动项', 'error': '无法读取状态',
        }[state])

    def toggle_startup(self):
        enabled = self.startup_checked.get()
        if enabled and not self.save(quiet=True):
            self.refresh_startup()
            return
        if enabled and self.startup.state() == 'different':
            if not messagebox.askyesno('更新启动项', '现有校园网启动项指向其他文件。改为启动本窗口吗？', parent=self.root):
                self.refresh_startup()
                return
        try:
            self.startup.set_enabled(enabled)
            self.log('开机启动已' + ('开启。' if enabled else '关闭。'))
        except OSError as exc:
            messagebox.showerror('开机启动设置失败', str(exc), parent=self.root)
            self.refresh_startup()
            return
        self.refresh_startup()
        if enabled:
            self.remember_running(True)
            self.start(automatic=True)

    def launch_worker(self, once=False, allow_login=True):
        if self.worker:
            return
        self.stopping = False
        self.next_check = None
        self.worker = core.KeepaliveWorker(self.settings, lambda name, data: self.events.put((name, data)), once, allow_login)
        self.running_state.set('正在单次检查（未开启定时保活）' if once else '保活：运行中')
        self.start_button.configure(state='disabled')
        self.stop_button.configure(state='normal')
        self.worker.start()

    def start(self, automatic=False):
        if self.closed or (self.worker and not self.worker.once and not self.stopping):
            return
        # Automatic launch uses the configuration already loaded or saved by the checkbox.
        if not automatic and not self.save(quiet=True):
            return
        if self.config_error:
            self.notebook.select(self.settings_tab)
            self.log('配置尚未恢复，未自动开启保活；请重新填写并保存账号密码。')
            return
        if not self.settings.username or not self.settings.password:
            self.notebook.select(self.settings_tab)
            self.log('尚未保存账号或密码，未开启保活；请填写后点击“开始保活”。')
            self.login_state.set('等待填写账号密码')
            return
        self.remember_running(True)
        if self.worker:
            self.pending_start = True
            self.log('已开启保活；当前检查结束后自动开始定时保活。')
            return
        self.log(f'开始保活：间隔 {self.settings.interval_minutes:g} 分钟；先立即检查。')
        try:
            self.launch_worker()
        except Exception as exc:
            self.worker = None
            self.remember_running(False)
            self.running_state.set('保活：启动失败（可点击开始重试）')
            self.start_button.configure(state='normal')
            self.stop_button.configure(state='disabled')
            self.log(f'保活任务启动失败（{type(exc).__name__}）。')

    def check_now(self):
        if self.worker:
            if not self.worker.once:
                self.worker.check_now()
                self.log('已请求立即检查。')
            return
        if self.save(quiet=True):
            self.launch_worker(once=True)

    def stop(self):
        self.pending_start = False
        self.remember_running(False)
        if self.worker:
            self.stopping = True
            self.worker.stop()
            self.next_check = None
            self.running_state.set('正在停止（等待当前网络请求结束）…')
            self.stop_button.configure(state='disabled')
            self.log('已发出停止指令。')
        else:
            self.running_state.set('保活：已停止（可点击开始）')
            self.log('保活已关闭，下次启动保持停止。')

    def show_result(self, result):
        self.last_result = result
        state_text = {'online': '已成功登录 / 在线', 'offline': '尚未登录', 'unreachable': '无法连接认证站点',
                      'needs_attention': '需要处理', 'other_account': '其他账号在线'}
        self.login_state.set(state_text.get(result.state, '状态未知'))
        self.status_label.configure(foreground='#16814a' if result.online else '#a95814')
        safe = core.Redactor([self.password.get()])
        if result.portal:
            self.account_status.set(safe.clean(f'{core.PORTAL_NAMES.get(result.portal, result.portal)}  {result.ip}'))
        else:
            self.account_status.set('未取得可验证的在线记录')
        internet = getattr(result, 'internet_state', 'unknown')
        self.internet_state.set({'online': '可用', 'offline': '检查未通过'}.get(internet, '未知'))
        self.internet_label.configure(foreground={'online': '#16814a', 'offline': '#a95814'}.get(internet, '#53657b'))
        internet_message = safe.clean(getattr(result, 'internet_message', '') or '尚无外网检测结果')
        internet_time = getattr(result, 'internet_checked_at', '')
        self.internet_status.set(internet_message + (f'\n检测时间：{internet_time}' if internet_time else ''))
        self.last_check_text.set('最近检查：' + result.checked_at)
        details = [f'在线账号：{result.account or "未取得"}    IP：{result.ip or "未取得"}']
        if result.portal:
            details.append('认证区域：' + core.PORTAL_NAMES.get(result.portal, result.portal))
        values = getattr(result, 'details', {}) or {}
        for title, fields in (('流量（接口值）', ('sum_bytes', 'flow')),
                              ('时长（接口值）', ('sum_seconds', 'time'))):
            # The portals do not share units; retain their field names and values.
            parts = [f'{key}={str(values[key])[:120]}' for key in fields
                     if key in values and isinstance(values[key], (str, int, float)) and values[key] != '']
            if parts:
                details.append(title + '：' + '，'.join(parts))
        self.connection_details.set(safe.clean('\n'.join(details)))
        self.details_text.configure(state='normal')
        self.details_text.delete('1.0', 'end')
        self.details_text.insert('1.0', self.connection_details.get())
        self.details_text.configure(state='disabled')
        if self.worker and not self.worker.once and not self.stopping:
            self.running_state.set('保活：运行中，等待当前账号下线' if result.state == 'other_account'
                                   else '保活：运行中')
        self.log(result.message)
        self.log('本轮操作完成，系统时间：' + result.checked_at)

    def poll(self):
        if self.closed:
            return
        try:
            while True:
                event, value = self.events.get_nowait()
                if event == 'tray':
                    self.tray_action(value)
                    if self.closed:
                        return
                elif event == 'log':
                    self.log(value)
                elif event == 'checking':
                    self.next_check = None
                    self.login_state.set('正在检查…')
                    self.status_label.configure(foreground='#245eda')
                    self.internet_state.set('正在检测…')
                    self.internet_label.configure(foreground='#245eda')
                    self.internet_status.set('正在检测外网连接')
                elif event == 'result':
                    self.show_result(value)
                elif event == 'next':
                    if not self.stopping:
                        self.next_check = value
                        self.log('下次检查：' + datetime.fromtimestamp(value[0]).strftime('%Y-%m-%d %H:%M:%S'))
                elif event == 'error':
                    self.login_state.set('检查异常，已停止')
                    self.internet_state.set('未知')
                    self.internet_label.configure(foreground='#53657b')
                    self.internet_status.set('本次检测未完成')
                    self.log(value)
                elif event == 'done':
                    completed = self.worker
                    self.worker = None
                    self.stopping = False
                    self.next_check = None
                    if self.login_state.get() == '正在检查…':
                        self.login_state.set('已停止检查')
                        self.status_label.configure(foreground='#53657b')
                    if self.internet_state.get() == '正在检测…':
                        self.internet_state.set('未知')
                        self.internet_status.set('检测已停止')
                        self.internet_label.configure(foreground='#53657b')
                    self.start_button.configure(state='normal')
                    self.stop_button.configure(state='disabled')
                    self.running_state.set('保活：已停止（可点击开始）')
                    if self.pending_start:
                        self.pending_start = False
                        self.start(automatic=True)
                    elif completed and not completed.once:
                        self.remember_running(False)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def tick(self):
        if self.closed:
            return
        self.clock.set('系统时间：' + core.system_time())
        previous = self.last_result.checked_at if self.last_result else '—'
        upcoming = '—'
        if self.next_check:
            seconds_left = self.next_check[1] - time.monotonic()
            remaining = max(0, math.ceil(seconds_left))
            upcoming = datetime.fromtimestamp(self.next_check[0]).strftime('%H:%M:%S') + f'（约 {remaining//60:02d}:{remaining%60:02d} 后）'
            if seconds_left <= 0 and self.worker and not self.worker.once:
                self.worker.check_now()  # Also catches overdue checks after Windows resumes.
        self.check_time.set(f'最近检查：{previous}    下次检查：{upcoming}')
        self.last_check_text.set(f'最近检查：{previous}')
        self.next_check_text.set(f'下次检查：{upcoming}')
        self.refresh_startup()
        if self.tray and not self.tray.update_tooltip(
                f'校园网保活 · {self.running_state.get()}\n{self.login_state.get()}'):
            if self.hidden_to_tray:
                self.tray_action('unavailable')
        self.root.after(1000, self.tick)

    def open_portal(self):
        mode = MODE_LABELS[self.mode.get()]
        if mode == 'auto':
            mode = self.last_result.portal if self.last_result and self.last_result.portal else 'teaching'
        webbrowser.open(core.DORM_BASE + '/a79.htm' if mode == 'dorm' else core.TEACHING_BASE + '/')

    def callback_error(self, exc_type, exc_value, traceback):
        self.show_window()
        self.log(f'界面操作失败（{exc_type.__name__}）；请检查设置后重试。')
        messagebox.showerror('操作失败', f'发生 {exc_type.__name__}，请检查日志后重试。', parent=self.root)

    def close(self, force=False):
        if self.closed:
            return
        # Shutting down the process must not act like clicking "Stop keepalive".
        # Start/stop persist the intended switch immediately, including during shutdown.
        if self.worker:
            self.worker.stop()
        self.closed = True
        if self.background:
            self.background.close()
            self.glass.close()
        if self.run_state_error:
            self.log('程序退出；' + self.run_state_error)
        else:
            self.log('程序退出；保活开关保持' + ('开启，下次启动自动恢复。' if self.desired_running
                                                else '关闭，下次启动保持停止。'))
        if self.tray:
            self.tray.close()
        self.logger.removeHandler(self.handler)
        self.handler.close()
        for callback in self.root.tk.call('after', 'info'):
            self.root.after_cancel(callback)
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=core.APP_TITLE)
    parser.add_argument('--data-dir', type=Path, help='使用独立的配置和日志目录')
    parser.add_argument('--autostart', action='store_true', help='Windows 登录启动项使用')
    parser.add_argument('--start', action='store_true', help='手动打开并立即开始保活，不修改开机启动项')
    parser.add_argument('--status', action='store_true', help='只检查在线状态，不登录')
    parser.add_argument('--once', action='store_true', help='命令行单次检查，必要时登录')
    parser.add_argument('--output', type=Path, help='将 --status / --once 结果保存为 JSON；无控制台时默认保存到 data/status.json')
    parser.add_argument('--smoke-gui', action='store_true', help='界面自检：不联网，1.5 秒后关闭')
    args = parser.parse_args()
    core.configure_data_dir(args.data_dir)
    campus_tray.configure_profile(core.DATA_DIR)
    if args.output and not (args.status or args.once):
        parser.error('--output 需要同时使用 --status 或 --once')
    if args.status or args.once:
        def report(value):
            text = json.dumps(value, ensure_ascii=False, indent=2)
            destination = args.output or (core.DATA_DIR / 'status.json' if sys.stdout is None else None)
            if destination:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(text + '\n', encoding='utf-8')
            if sys.stdout:
                print(text)
        lock = core.SingleInstance() if args.once else None
        try:
            if lock and lock.already_running:
                report({'state': 'busy', 'message': '已有保活窗口在运行，请在窗口中点击“立即检查 / 登录”。'})
                return 2
            try:
                settings = core.SettingsStore().load()
            except ValueError as error:
                report({'state': 'error', 'message': str(error)})
                return 2
            engine = core.Engine(notify=lambda text: print(core.system_time(), text) if sys.stdout else None)
            result = engine.check(settings, allow_login=args.once)
            report(asdict(result))
            return 0 if result.online else 1
        finally:
            if lock:
                lock.close()
    instance = core.SingleInstance()
    try:
        if instance.already_running:
            if not args.autostart:
                if campus_tray.restore_existing_window():
                    return 0
                # Fallback for a visible/minimized app whose tray could not be created.
                user32 = ctypes.WinDLL('user32', use_last_error=True)
                user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
                user32.FindWindowW.restype = ctypes.c_void_p
                window = user32.FindWindowW(None, core.APP_TITLE)
                if window:
                    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
                    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
                    user32.ShowWindow(window, 9)
                    user32.SetForegroundWindow(window)
            return 0
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (OSError, AttributeError):
            pass
        root = tk.Tk()
        app = CampusApp(root, args.autostart and not args.smoke_gui,
                        initial_probe=not args.smoke_gui,
                        start_immediately=args.start and not args.smoke_gui)
        if args.smoke_gui:
            root.after(1500, lambda: app.close(force=True))
        root.mainloop()
        return 0
    finally:
        instance.close()


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as error:
        # pythonw has no console: ensure launch errors are visible.
        text = f'启动失败（{type(error).__name__}）。请确认程序已完整解压、_internal 文件夹仍在，并检查 data/settings.json。'
        if sys.stderr:
            import traceback
            traceback.print_exc()
        elif not any(flag in sys.argv for flag in ('--status', '--once', '--output')):
            ctypes.windll.user32.MessageBoxW(None, text, core.APP_TITLE, 16)
        raise SystemExit(1)

"""GUI behavior tests use a hidden test window and fake settings/startup stores."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'outputs'))
import campus_core as core
import campus_keepalive as gui


class GuiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Mock()
        self.store.load.return_value = core.Settings(username='test', password='test-password')
        self.startup = Mock()
        self.startup.state.return_value = 'disabled'
        self.tray = Mock()
        self.tray.ensure_visible.return_value = True
        self.tray.update_tooltip.return_value = True
        self.workers = []
        def make_worker(settings, emit, once=False, allow_login=True):
            worker = Mock(once=once, allow_login=allow_login, settings=settings, emit=emit)
            self.workers.append(worker)
            return worker
        self.worker_factory = Mock(side_effect=make_worker)
        self.patches = [patch.object(core, 'DATA_DIR', Path(self.temp.name)),
                        patch.object(core, 'SettingsStore', return_value=self.store),
                        patch.object(core, 'AutoStart', return_value=self.startup),
                        patch.object(core, 'KeepaliveWorker', self.worker_factory),
                        patch.object(gui.campus_tray, 'TrayIcon', return_value=self.tray)]
        for p in self.patches:
            p.start()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.tk.call('tk', 'scaling', 2.0)  # Reproduce the user's 144-DPI fonts.
        # Pair the high-DPI fixture with a fixed desktop size. CI may expose a
        # 768-pixel desktop, which tests screen clipping instead of DPI sizing.
        self.root.maxsize(1920, 1080)
        self.root.winfo_screenwidth = Mock(return_value=1920)
        self.root.winfo_screenheight = Mock(return_value=1080)
        self.app = gui.CampusApp(self.root, initial_probe=False)
        self.root.update_idletasks()

    def tearDown(self):
        if not self.app.closed:
            self.root.update_idletasks()
            for callback in self.root.tk.call('after', 'info'):
                self.root.after_cancel(callback)
            self.app.close(force=True)
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def reopen(self, **options):
        self.app.close(force=True)
        self.root = tk.Tk()
        self.root.withdraw()
        with patch.object(self.root, 'after') as schedule:
            self.app = gui.CampusApp(self.root, **options)
        for call in schedule.call_args_list:
            if call.args[0] == 300:
                call.args[1]()
        self.root.update_idletasks()

    def logs(self):
        return self.app.log_text.get('1.0', 'end')

    def test_large_interval_buttons_work_at_minimum_window_size(self):
        self.app.notebook.select(self.app.settings_tab)
        width, height = self.root.minsize()
        self.root.geometry(f'{width}x{height}')
        self.root.deiconify()
        self.root.update()
        minus, plus = self.app.keepalive_stepper.minus, self.app.keepalive_stepper.plus
        for button in (minus, plus, self.app.background_stepper.minus, self.app.background_stepper.plus):
            self.assertGreaterEqual(button.winfo_height(), 32)
            self.assertGreaterEqual(button.winfo_width(), 40)
            self.assertLessEqual(button.winfo_rootx() + button.winfo_width(),
                                 self.root.winfo_rootx() + self.root.winfo_width())
        self.app.interval.set('15')
        plus.invoke()
        self.assertEqual(self.app.interval.get(), '15.5')
        minus.invoke()
        self.assertEqual(self.app.interval.get(), '15')
        self.app.interval.set('0.5')
        minus.invoke()
        self.assertEqual(self.app.interval.get(), '0.5')
        self.app.interval.set('1440')
        plus.invoke()
        self.assertEqual(self.app.interval.get(), '1440')

    def test_translucent_tabs_work_with_mouse_and_keyboard(self):
        self.root.deiconify()
        self.root.update()
        pending, navigation = [self.root], {}
        while pending:
            widget = pending.pop()
            pending.extend(widget.winfo_children())
            if isinstance(widget, gui.ttk.Button) and str(widget.cget('text')) in ('概览', '账号与设置', '日志'):
                navigation[str(widget.cget('text'))] = widget
        self.assertEqual(set(navigation), {'概览', '账号与设置', '日志'},
                         'The tab bar should use the same translucent controls as the panels')
        navigation['日志'].invoke()
        self.root.update()
        self.assertEqual(self.app.notebook.select(), str(self.app.logs_tab))
        navigation['账号与设置'].invoke()
        self.root.update()
        self.app.username_entry.focus_force()
        self.root.update()
        self.root.event_generate('<Control-Tab>')
        self.root.update()
        self.assertEqual(self.app.notebook.select(), str(self.app.logs_tab))
        self.assertTrue(navigation['日志'].instate(['selected']))

    def test_startup_checkbox_reads_real_store_not_saved_preference(self):
        self.assertFalse(self.app.startup_checked.get())
        self.assertEqual(self.app.startup_text.get(), '未开启')
        self.startup.state.return_value = 'enabled'
        self.app.refresh_startup()
        self.assertTrue(self.app.startup_checked.get())
        self.assertEqual(self.app.startup_text.get(), '已开启')

    def test_high_dpi_window_reserves_readable_log_space(self):
        self.app.notebook.select(self.app.logs_tab)
        self.root.deiconify()
        self.root.update()
        self.assertGreaterEqual(self.app.log_text.winfo_height(), 140)

    def test_interval_adjust_buttons_are_large_and_change_the_value(self):
        self.app.notebook.select(self.app.settings_tab)
        self.root.deiconify()
        self.root.update()
        plus = self.app.background_stepper.plus
        self.assertGreaterEqual(plus.winfo_width(), 32)
        self.assertGreaterEqual(plus.winfo_height(), 28)
        plus.invoke()
        self.assertEqual(self.app.background_interval.get(), '20')
        self.app.background_stepper.minus.invoke()
        self.assertEqual(self.app.background_interval.get(), '15')

    def test_maximized_window_does_not_pause_background(self):
        self.root.deiconify()
        self.root.state('zoomed')
        self.root.update()
        self.app.background_visibility()
        self.assertIsNone(self.app.background.paused_at)

    def test_authentication_dropdown_remains_usable_during_background_redraw(self):
        callback_errors = []
        self.root.report_callback_exception = lambda kind, exc, trace: callback_errors.append(exc)
        self.app.notebook.select(self.app.settings_tab)
        self.root.deiconify()
        self.root.update()
        pending = [self.app.settings_tab]
        while pending:
            widget = pending.pop()
            if widget.winfo_class() == 'TCombobox':
                combo = widget
                break
            pending.extend(widget.winfo_children())
        else:
            self.fail('Authentication area selector is missing')
        self.root.tk.call('ttk::combobox::Post', str(combo))
        popup = str(self.root.tk.call('ttk::combobox::PopdownWindow', str(combo)))
        listbox = popup + '.f.l'
        try:
            self.root.tk.call('focus', '-force', listbox)
            self.root.update()
            self.assertEqual(callback_errors, [], 'Opening the selector must not raise callback errors')
            try:
                self.app.resize_background()
                self.app.background.next()
            except (KeyError, tk.TclError) as exc:
                self.fail(f'Background redraw broke the open authentication selector: {exc}')
            self.root.tk.call(listbox, 'selection', 'clear', 0, 'end')
            self.root.tk.call(listbox, 'selection', 'set', 1)
            self.root.tk.call(listbox, 'activate', 1)
            self.root.tk.call('event', 'generate', listbox, '<KeyPress-Return>')
            self.root.update()
            self.assertEqual(self.app.mode.get(), '仅教学区')
            self.assertEqual(callback_errors, [], 'Opening the selector must not raise callback errors')
        finally:
            self.root.tk.call('ttk::combobox::Unpost', str(combo))

    def test_unchanged_layout_does_not_repeat_background_rendering(self):
        self.app.background_paused = True
        self.root.deiconify()
        self.root.update()
        self.app.resize_background()
        frames = []
        draw = self.app.background.on_frame
        def record(frame):
            frames.append(frame.size)
            draw(frame)
        self.app.background.on_frame = record
        for _ in range(6):
            self.app.resize_background()
        self.assertEqual(frames, [], 'Unchanged layout must not trigger image work')
        self.root.geometry(f'{self.root.winfo_width() + 40}x{self.root.winfo_height()}')
        self.root.update_idletasks()
        self.app.resize_background()
        self.assertTrue(frames, 'A real resize must still repaint')

    def test_startup_control_is_large_and_keyboard_focusable(self):
        scale = max(1.0, self.root.winfo_fpixels('1i') / 96)
        control = self.app.startup_check
        style = gui.ttk.Style(self.root)
        self.assertGreaterEqual(int(style.lookup(control.cget('style'), 'indicatorsize')), round(24 * scale))
        self.assertGreaterEqual(control.winfo_reqheight(), round(44 * scale) - 1)
        self.assertEqual(str(control.cget('takefocus')), '1')

    def test_startup_control_displays_actual_state_in_words(self):
        for state, text in (('disabled', '已关闭'), ('enabled', '已开启'),
                            ('different', '需更新启动项'), ('error', '无法读取状态')):
            with self.subTest(state=state):
                self.startup.state.return_value = state
                self.app.refresh_startup()
                self.assertEqual(self.app.startup_label.get(), '开机自动保活：' + text)
                self.assertEqual(self.app.startup_check.instate(['selected']), state == 'enabled')
        self.startup.set_enabled.assert_not_called()

    def test_startup_control_padding_click_and_space_toggle(self):
        def store_enabled(enabled):
            self.startup.state.return_value = 'enabled' if enabled else 'disabled'
        self.startup.set_enabled.side_effect = store_enabled
        self.root.deiconify()
        self.root.update()
        control = self.app.startup_check
        x, y = control.winfo_width() - 4, control.winfo_height() // 2
        control.event_generate('<ButtonPress-1>', x=x, y=y)
        control.event_generate('<ButtonRelease-1>', x=x, y=y)
        self.root.update()
        self.startup.set_enabled.assert_called_once_with(True)
        self.assertEqual(self.app.startup_label.get(), '开机自动保活：已开启')
        control.focus_force()
        self.root.update()
        control.event_generate('<KeyPress-space>')
        control.event_generate('<KeyRelease-space>')
        self.root.update()
        self.assertEqual(self.startup.set_enabled.call_count, 2)
        self.startup.set_enabled.assert_called_with(False)
        self.assertEqual(self.app.startup_label.get(), '开机自动保活：已关闭')

    def test_startup_control_restores_actual_state_if_write_fails(self):
        self.startup.set_enabled.side_effect = OSError('test write failure')
        with patch.object(gui.messagebox, 'showerror') as error:
            self.app.startup_check.invoke()
        error.assert_called_once()
        self.assertFalse(self.app.startup_check.instate(['selected']))
        self.assertEqual(self.app.startup_label.get(), '开机自动保活：已关闭')

    def test_window_omits_explanatory_labels(self):
        pending, labels = [self.root], []
        while pending:
            widget = pending.pop()
            pending.extend(widget.winfo_children())
            if isinstance(widget, gui.ttk.Label):
                labels.append(str(widget.cget('text')))
        text = '\n'.join(labels)
        for phrase in ('以认证接口的在线记录为准', '密码使用 Windows 当前用户',
                       '点右上角 × 隐藏到托盘', '睡眠、关机时无法保活'):
            self.assertNotIn(phrase, text)

    def test_startup_checkbox_can_enable_and_disable(self):
        self.app.startup_checked.set(True)
        self.app.toggle_startup()
        self.startup.set_enabled.assert_called_with(True)
        self.app.startup_checked.set(False)
        self.app.toggle_startup()
        self.startup.set_enabled.assert_called_with(False)

    def test_autostart_launch_starts_continuous_keepalive_with_saved_settings(self):
        self.app.close(force=True)
        self.root = tk.Tk()
        self.root.withdraw()
        worker = Mock(once=False)
        with patch.object(self.root, 'after') as schedule, \
                patch.object(core, 'KeepaliveWorker', return_value=worker) as factory:
            self.app = gui.CampusApp(self.root, autostart=True)
            callbacks = [call.args[1] for call in schedule.call_args_list if call.args[0] == 300]
            self.assertEqual(callbacks, [self.app.resume_keepalive])
            callbacks[0]()
        worker.start.assert_called_once()
        self.assertEqual(factory.call_args.args[2:], (False, True))
        self.assertEqual(factory.call_args.args[0], self.store.load.return_value)
        self.assertTrue(self.app.autostart)
        self.assertIn('随 Windows 登录自动启动', self.app.log_text.get('1.0', 'end'))
        self.startup.set_enabled.assert_not_called()

    def test_manual_launch_automatically_uses_saved_credentials(self):
        self.reopen()
        self.app.worker.start.assert_called_once()
        self.assertFalse(self.app.worker.once)
        self.assertTrue(self.app.worker.allow_login)
        self.assertEqual(self.app.worker.settings, self.store.load.return_value)
        self.assertTrue(self.app.run_store.load())
        self.store.save.assert_not_called()
        self.startup.set_enabled.assert_not_called()

    def test_exit_while_running_preserves_switch_and_next_launch_resumes(self):
        self.app.start()
        previous = self.app.worker
        with patch.object(gui.messagebox, 'askyesno') as confirm:
            self.reopen()
        confirm.assert_not_called()
        previous.stop.assert_called_once()
        self.assertTrue(self.app.desired_running)
        self.assertTrue(self.app.run_store.load())
        self.assertIsNot(self.app.worker, previous)
        self.app.worker.start.assert_called_once()

    def test_explicit_stop_remains_paused_after_manual_and_autostart_launch(self):
        self.app.start()
        self.app.stop()
        # Exit before the stopped worker's asynchronous 'done' event arrives.
        self.reopen()
        self.assertIsNone(self.app.worker)
        self.assertFalse(self.app.desired_running)
        self.reopen(autostart=True)
        self.assertIsNone(self.app.worker)
        self.assertFalse(self.app.run_store.load())
        self.assertIn('上次保活为关闭状态', self.logs())

    def test_explicit_start_argument_overrides_remembered_pause(self):
        self.app.stop()
        self.reopen(start_immediately=True)
        self.assertIsNotNone(self.app.worker)
        self.assertTrue(self.app.run_store.load())

    def test_startup_missing_credentials_logs_without_dialog_or_worker(self):
        for autostart in (False, True):
            for username, password in (('', 'test-password'), ('test', ''), ('', '')):
                with self.subTest(autostart=autostart, username=username, has_password=bool(password)):
                    self.store.load.return_value = core.Settings(username, password)
                    with patch.object(gui.messagebox, 'showwarning') as warning, \
                            patch.object(gui.messagebox, 'showerror') as error:
                        self.reopen(autostart=autostart)
                    warning.assert_not_called()
                    error.assert_not_called()
                    self.assertIsNone(self.app.worker)
                    self.assertIn('尚未保存账号或密码', self.logs())

    def test_autostart_checkbox_starts_with_saved_form_and_disable_keeps_running(self):
        self.app.stop()
        self.app.username.set('updated-user')
        self.app.password.set('updated-password')
        self.app.startup_checked.set(True)
        self.app.toggle_startup()
        worker = self.app.worker
        self.assertIsNotNone(worker)
        self.assertEqual(worker.settings.username, 'updated-user')
        self.assertEqual(worker.settings.password, 'updated-password')
        worker.start.assert_called_once()
        self.assertTrue(self.app.run_store.load())
        self.app.startup_checked.set(False)
        self.app.toggle_startup()
        worker.stop.assert_not_called()
        self.assertTrue(self.app.run_store.load())

    def test_enabling_autostart_without_credentials_only_logs_and_saves_intent(self):
        self.app.stop()
        self.app.password.set('')
        self.app.startup_checked.set(True)
        with patch.object(gui.messagebox, 'showwarning') as warning:
            self.app.toggle_startup()
        warning.assert_not_called()
        self.startup.set_enabled.assert_called_once_with(True)
        self.assertIsNone(self.app.worker)
        self.assertTrue(self.app.run_store.load())
        self.assertIn('尚未保存账号或密码', self.logs())

    def test_failed_autostart_registration_does_not_start_or_enable_keepalive(self):
        self.app.stop()
        self.startup.set_enabled.side_effect = OSError('registry failure')
        self.app.startup_checked.set(True)
        with patch.object(gui.messagebox, 'showerror'):
            self.app.toggle_startup()
        self.assertIsNone(self.app.worker)
        self.assertFalse(self.app.run_store.load())

    def test_enabling_autostart_during_one_shot_waits_then_starts_once(self):
        self.app.stop()
        self.app.check_now()
        one_shot = self.app.worker
        self.app.startup_checked.set(True)
        self.app.toggle_startup()
        self.assertIs(self.app.worker, one_shot)
        self.assertTrue(self.app.pending_start)
        self.assertEqual(len(self.workers), 1)
        self.app.events.put(('done', None))
        self.app.poll()
        self.assertFalse(self.app.worker.once)
        self.assertEqual(len(self.workers), 2)
        self.app.worker.start.assert_called_once()
        self.assertTrue(self.app.run_store.load())

    def test_stop_cancels_a_queued_continuous_start(self):
        self.app.check_now()
        self.app.startup_checked.set(True)
        self.app.toggle_startup()
        self.app.stop()
        self.app.events.put(('next', (10180.0, 1180.0)))
        self.app.poll()
        self.assertIsNone(self.app.next_check)
        self.app.events.put(('done', None))
        self.app.poll()
        self.assertIsNone(self.app.worker)
        self.assertFalse(self.app.run_store.load())
        self.assertEqual(len(self.workers), 1)

    def test_enable_during_stop_resumes_only_after_old_worker_finishes(self):
        self.app.start()
        previous = self.app.worker
        self.app.stop()
        self.app.startup_checked.set(True)
        self.app.toggle_startup()
        self.assertIs(self.app.worker, previous)
        self.app.events.put(('done', None))
        self.app.poll()
        self.assertIsNot(self.app.worker, previous)
        self.assertTrue(self.app.run_store.load())
        self.assertEqual(len(self.workers), 2)

    def test_one_shot_completion_does_not_change_saved_pause(self):
        self.app.stop()
        self.app.check_now()
        self.app.events.put(('done', None))
        self.app.poll()
        self.reopen()
        self.assertIsNone(self.app.worker)
        self.assertFalse(self.app.run_store.load())

    def test_authentication_failure_remembers_pause_for_next_launch(self):
        self.app.start()
        self.app.events.put(('result', core.CheckResult(False, 'needs_attention', '账号需要处理')))
        self.app.events.put(('done', None))
        self.app.poll()
        self.assertFalse(self.app.run_store.load())
        self.reopen(autostart=True)
        self.assertIsNone(self.app.worker)

    def test_duplicate_start_and_launch_callback_do_not_duplicate_workers(self):
        self.app.start()
        self.app.resume_keepalive()
        self.app.startup_checked.set(True)
        self.app.toggle_startup()
        self.assertEqual(len(self.workers), 1)
        self.app.worker.start.assert_called_once()

    def test_stop_before_delayed_launch_callback_is_respected(self):
        self.app.stop()
        self.app.resume_keepalive()
        self.assertIsNone(self.app.worker)
        self.assertFalse(self.app.run_store.load())

    def test_bad_config_is_logged_without_startup_dialog_or_overwrite(self):
        self.store.load.side_effect = ValueError('读取配置失败')
        with patch.object(gui.messagebox, 'showerror') as error:
            self.reopen(autostart=True)
        error.assert_not_called()
        self.store.save.assert_not_called()
        self.assertIsNone(self.app.worker)
        self.assertIn('读取配置失败', self.logs())

    def test_corrupt_switch_is_preserved_until_explicit_start(self):
        path = Path(self.temp.name) / 'run_state.json'
        path.write_text('{broken', encoding='utf-8')
        self.reopen()
        self.assertIsNone(self.app.worker)
        self.assertIn('保活开关记录无法读取', self.logs())
        self.assertEqual(path.read_text(), '{broken')
        self.app.start()
        self.assertTrue(self.app.run_store.load())

    def test_failed_state_write_is_logged_without_preventing_stop(self):
        self.app.start()
        with patch.object(self.app.run_store, 'save', side_effect=OSError('disk failure')):
            self.app.stop()
        self.app.worker.stop.assert_called_once()
        self.assertFalse(self.app.desired_running)
        self.assertIn('保活开关未能保存', self.logs())

    def test_failed_worker_start_clears_running_switch_and_allows_retry(self):
        worker = Mock(once=False)
        worker.start.side_effect = RuntimeError('thread creation failed')
        with patch.object(core, 'KeepaliveWorker', return_value=worker):
            self.app.start()
        self.assertIsNone(self.app.worker)
        self.assertFalse(self.app.run_store.load())
        self.assertEqual(str(self.app.start_button.cget('state')), 'normal')
        self.app.start()
        self.assertIsNotNone(self.app.worker)

    def test_smoke_gui_initialization_does_not_start_worker_or_write_switch(self):
        self.reopen(initial_probe=False)
        self.assertIsNone(self.app.worker)
        self.assertFalse((Path(self.temp.name) / 'run_state.json').exists())
        self.assertEqual(len(self.workers), 0)

    def test_other_account_keeps_running_and_shows_next_check(self):
        worker = Mock(once=False)
        with patch.object(core, 'KeepaliveWorker', return_value=worker):
            self.app.start()
        self.app.events.put(('result', core.CheckResult(False, 'other_account', 'other')))
        self.app.events.put(('next', (10180.0, 1180.0)))
        self.app.poll()
        self.assertIs(self.app.worker, worker)
        self.assertIn('运行中', self.app.running_state.get())
        self.assertEqual(self.app.login_state.get(), '其他账号在线')
        self.assertEqual(self.app.next_check, (10180.0, 1180.0))
        self.assertEqual(str(self.app.stop_button.cget('state')), 'normal')
        worker.stop.assert_not_called()

    def test_waiting_for_other_account_clears_after_saved_account_returns(self):
        self.app.start()
        self.app.show_result(core.CheckResult(False, 'other_account', '其他账号在线'))
        self.assertIn('等待', self.app.running_state.get())
        self.app.show_result(core.CheckResult(True, 'online', '当前账号在线'))
        self.assertIn('运行中', self.app.running_state.get())
        self.assertNotIn('等待当前账号下线', self.app.running_state.get())

    def test_interval_save_updates_worker(self):
        self.app.interval.set('2.5')
        worker = Mock(once=False)
        self.app.worker = worker
        self.assertTrue(self.app.save(quiet=True))
        self.assertEqual(self.store.save.call_args.args[0].interval_minutes, 2.5)
        self.assertEqual(worker.update.call_args.args[0].interval_minutes, 2.5)

    def test_bad_interval_does_not_overwrite_settings(self):
        self.app.interval.set('nan')
        with patch.object(gui.messagebox, 'showerror'):
            self.assertFalse(self.app.save(quiet=True))
        self.store.save.assert_not_called()

    def test_stop_updates_controls_and_clears_checking_status(self):
        worker = Mock(once=False)
        self.app.worker = worker
        self.app.login_state.set('正在检查…')
        self.app.stop()
        worker.stop.assert_called_once()
        self.app.events.put(('done', None))
        self.app.poll()
        self.assertIsNone(self.app.worker)
        self.assertEqual(self.app.login_state.get(), '已停止检查')
        self.assertIn('已停止', self.app.running_state.get())

    def test_online_status_and_logs_are_kept_without_saved_response(self):
        result = core.CheckResult(True, 'online', '已确认在线', 'teaching', 'test', '172.31.1.2',
                                  {'error':'raw-response-detail'}, checked_at='2026-10-10 15:00:00 +0800')
        self.app.show_result(result)
        self.assertIn('成功登录', self.app.login_state.get())
        self.assertIn('172.31.1.2', self.app.account_status.get())
        self.assertFalse(hasattr(self.app, 'capture_text'))
        logs = self.app.log_text.get('1.0', 'end')
        self.assertIn('已确认在线', logs)
        self.assertIn('2026-10-10 15:00:00 +0800', logs)
        self.assertNotIn('raw-response-detail', logs)
        self.assertFalse((Path(self.temp.name) / 'last_response.json').exists())

    def test_tabs_switch_between_status_settings_and_logs(self):
        self.assertTrue(hasattr(self.app, 'notebook'), 'The main pages need a shared notebook')
        self.root.deiconify()
        self.root.update()
        pages = [(self.app.overview_tab, '概览', self.app.startup_check),
                 (self.app.settings_tab, '账号与设置', self.app.username_entry),
                 (self.app.logs_tab, '日志', self.app.log_text)]
        for page, title, content in pages:
            with self.subTest(page=title):
                self.app.notebook.select(page)
                self.root.update()
                self.assertEqual(self.app.notebook.tab(page, 'text'), title)
                self.assertTrue(content.winfo_viewable())
                self.assertTrue(self.app.start_button.winfo_viewable())
                self.assertTrue(self.app.save_button.winfo_viewable())

    def test_background_controls_keep_form_and_pages_usable(self):
        self.assertTrue(hasattr(self.app, 'background'), 'The full-window background is missing')
        self.root.deiconify()
        self.root.update()
        self.app.notebook.select(self.app.settings_tab)
        self.app.username_entry.delete(0, 'end')
        self.app.username_entry.insert(0, 'local-test-user')
        self.app.pause_background_button.invoke()
        before = self.app.background.frame.tobytes()
        self.app.next_background_button.invoke()
        self.root.update()
        self.assertNotEqual(self.app.background.frame.tobytes(), before)
        self.assertEqual(self.app.username_entry.get(), 'local-test-user')
        self.app.notebook.select(self.app.logs_tab)
        self.root.update()
        self.assertTrue(self.app.log_text.winfo_viewable())
        self.assertTrue(self.app.start_button.winfo_viewable())
        self.assertEqual(float(self.root.attributes('-alpha')), 1.0)

    def test_background_pause_survives_hide_and_restore(self):
        self.assertTrue(hasattr(self.app, 'background'), 'The slideshow is missing')
        self.root.deiconify()
        self.root.update()
        self.app.pause_background_button.invoke()
        self.app.hide_window()
        self.app.show_window()
        self.root.update()
        self.assertEqual(self.app.pause_background_button.cget('text'), '继续轮换')
        self.assertIsNotNone(self.app.background.paused_at)
        self.app.pause_background_button.invoke()
        self.assertIsNone(self.app.background.paused_at)

    def test_background_settings_persist_independently_of_credentials(self):
        self.assertTrue(hasattr(self.app, 'background_interval'), 'Separate picture timing is missing')
        self.app.background_interval.set('30')
        self.app.apply_background_settings()
        self.app.pause_background_button.invoke()
        self.reopen(initial_probe=False)
        self.assertEqual(self.app.background_interval.get(), '30')
        self.assertEqual(self.app.pause_background_button.cget('text'), '继续轮换')
        self.assertEqual(self.app.interval.get(), '15')

    def test_missing_credentials_opens_settings_without_automatic_work(self):
        self.store.load.return_value = core.Settings()
        self.reopen(initial_probe=False)
        self.assertTrue(hasattr(self.app, 'notebook'), 'Missing credentials need a settings page')
        self.assertEqual(self.app.notebook.select(), str(self.app.settings_tab))
        self.assertIsNone(self.app.worker)

    def test_start_and_save_use_form_values_after_leaving_settings(self):
        self.assertTrue(hasattr(self.app, 'notebook'), 'Settings must remain usable across tabs')
        self.app.notebook.select(self.app.settings_tab)
        self.app.username.set('updated-user')
        self.app.password.set('updated-password')
        self.app.interval.set('2.5')
        self.app.notebook.select(self.app.overview_tab)
        self.app.save_button.invoke()
        self.assertEqual(self.app.settings.interval_minutes, 2.5)
        self.app.start_button.invoke()
        self.assertEqual(self.app.worker.settings.username, 'updated-user')
        self.assertEqual(self.app.worker.settings.password, 'updated-password')
        self.assertEqual(self.app.worker.settings.interval_minutes, 2.5)

    def test_authentication_and_internet_status_are_independent(self):
        for auth_state, auth_online, internet, auth_text, internet_text in (
                ('online', True, 'offline', '成功登录', '检查未通过'),
                ('unreachable', False, 'online', '无法连接认证站点', '可用'),
                ('other_account', False, 'online', '其他账号在线', '可用')):
            with self.subTest(auth=auth_state, internet=internet):
                result = core.CheckResult(auth_online, auth_state, '认证结果')
                result.internet_state = internet
                result.internet_message = '外网检测结果'
                result.internet_checked_at = '2026-12-02 15:03:00 +0800'
                self.app.show_result(result)
                self.assertTrue(hasattr(self.app, 'internet_state'), 'External connectivity needs its own status')
                self.assertIn(auth_text, self.app.login_state.get())
                self.assertIn(internet_text, self.app.internet_state.get())
                self.assertIn('15:03:00', self.app.internet_status.get())

    def test_legacy_result_without_internet_fields_stays_unknown(self):
        result = core.CheckResult(True, 'online', '认证在线')
        for name in ('internet_state', 'internet_message', 'internet_checked_at'):
            result.__dict__.pop(name, None)
        self.app.show_result(result)
        self.assertTrue(hasattr(self.app, 'internet_state'), 'Legacy results need an unknown external state')
        self.assertIn('未知', self.app.internet_state.get())

    def test_connection_details_expand_without_exposing_raw_response(self):
        result = core.CheckResult(True, 'online', '认证在线', 'teaching', 'test', '172.31.1.2',
                                  {'sum_bytes': 1024, 'sum_seconds': 60,
                                   'error': 'raw-response-detail', 'flow': '12', 'time': '3'})
        self.app.show_result(result)
        self.assertTrue(hasattr(self.app, 'details_button'), 'Connection details need an expandable control')
        self.root.deiconify()
        self.root.update()
        self.assertFalse(self.app.details_frame.winfo_viewable())
        self.app.details_button.invoke()
        self.root.update()
        self.assertTrue(self.app.details_frame.winfo_viewable())
        text = self.app.connection_details.get()
        self.assertIn('test', text)
        self.assertIn('172.31.1.2', text)
        self.assertIn('1024', text)
        self.assertIn('60', text)
        self.assertNotIn('raw-response-detail', text)
        self.assertNotIn('MB', text)
        self.assertNotIn('分钟', text)
        self.app.details_button.invoke()
        self.root.update()
        self.assertFalse(self.app.details_frame.winfo_viewable())

    def test_overview_controls_fit_at_minimum_high_dpi_size(self):
        self.assertTrue(hasattr(self.app, 'notebook'), 'Overview needs a dedicated page')
        width, height = self.root.minsize()
        self.root.geometry(f'{width}x{height}')
        self.root.deiconify()
        self.root.update()
        for widget in (self.app.startup_check, self.app.start_button, self.app.check_button,
                       self.app.stop_button, self.app.save_button, self.app.details_button):
            with self.subTest(control=str(widget)):
                self.assertTrue(widget.winfo_viewable())
                self.assertGreaterEqual(widget.winfo_rootx(), self.root.winfo_rootx())
                self.assertGreaterEqual(widget.winfo_rooty(), self.root.winfo_rooty())
                self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(),
                                     self.root.winfo_rootx() + self.root.winfo_width())
                self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                     self.root.winfo_rooty() + self.root.winfo_height())

    def test_expanded_result_fits_in_minimum_standard_dpi_overview(self):
        self.app.close(force=True)
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.tk.call('tk', 'scaling', 96 / 72)
        self.root.winfo_screenwidth = Mock(return_value=1920)
        self.root.winfo_screenheight = Mock(return_value=1080)
        self.app = gui.CampusApp(self.root, initial_probe=False)
        result = core.CheckResult(False, 'unreachable', '无法连接认证站点')
        result.internet_state = 'offline'
        result.internet_message = '互联网探测未通过，请检查网络连接。'
        result.internet_checked_at = '2026-12-02 15:03:00 +0800'
        self.app.show_result(result)
        self.app.toggle_details()
        width, height = self.root.minsize()
        self.root.geometry(f'{width}x{height}')
        self.root.deiconify()
        self.root.update()
        overview_bottom = self.app.overview_tab.winfo_rooty() + self.app.overview_tab.winfo_height()
        self.assertGreaterEqual(self.app.details_text.winfo_height(), 35)
        self.assertLessEqual(self.app.details_button.winfo_rooty() + self.app.details_button.winfo_height(),
                             overview_bottom)
        self.assertLessEqual(self.app.details_text.winfo_rooty() + self.app.details_text.winfo_height(),
                             overview_bottom)

    def test_clock_uses_system_time_and_running_worker_can_be_woken(self):
        with patch.object(core, 'system_time', return_value='2026-10-10 16:00:00 +0800'):
            self.app.tick()
        self.assertIn('16:00:00', self.app.clock.get())
        worker = Mock(once=False)
        self.app.worker = worker
        self.app.check_now()
        worker.check_now.assert_called_once()

    def test_countdown_does_not_wake_before_deadline(self):
        worker = Mock(once=False)
        self.app.worker = worker
        self.app.next_check = (1000, 100.5)
        with patch.object(gui.time, 'monotonic', return_value=100.0):
            self.app.tick()
        worker.check_now.assert_not_called()
        with patch.object(gui.time, 'monotonic', return_value=100.5):
            self.app.tick()
        worker.check_now.assert_called_once()

    def test_ui_log_redacts_current_password(self):
        self.app.log('error: test-password')
        self.assertNotIn('test-password', self.app.log_text.get('1.0', 'end'))

    def test_titlebar_close_keeps_keepalive_worker_running(self):
        worker = Mock(once=False)
        self.app.worker = worker
        self.root.deiconify()
        self.root.update()
        with patch.object(gui.messagebox, 'askyesno', return_value=True) as confirm:
            self.root.tk.call(self.root.protocol('WM_DELETE_WINDOW'))
        confirm.assert_not_called()
        self.assertFalse(self.app.closed)
        self.assertEqual(self.root.state(), 'withdrawn')
        worker.stop.assert_not_called()
        self.tray.close.assert_not_called()
        self.assertTrue(self.app.hidden_to_tray)

    def test_hiding_does_not_start_an_idle_worker_or_change_startup(self):
        with patch.object(self.app, 'launch_worker') as launch:
            self.app.hide_window()
        launch.assert_not_called()
        self.startup.set_enabled.assert_not_called()
        self.assertIsNone(self.app.worker)

    def test_tray_show_event_restores_window(self):
        self.app.hide_window()
        self.app.events.put(('tray', 'show'))
        self.app.poll()
        self.root.update_idletasks()
        self.assertEqual(self.root.state(), 'normal')
        self.assertFalse(self.app.hidden_to_tray)

    def test_hidden_window_still_processes_results_and_deadlines(self):
        worker = Mock(once=False)
        self.app.worker = worker
        self.app.hide_window()
        result = core.CheckResult(True, 'online', 'online', 'teaching', 'test', '172.31.1.2')
        self.app.events.put(('result', result))
        self.app.events.put(('next', (1100, 101.0)))
        self.app.poll()
        with patch.object(gui.time, 'monotonic', return_value=102.0):
            self.app.tick()
        self.assertEqual(self.root.state(), 'withdrawn')
        self.assertIs(self.app.last_result, result)
        worker.check_now.assert_called_once()
        worker.stop.assert_not_called()

    def test_explicit_exit_stops_worker_and_removes_tray(self):
        worker = Mock(once=False)
        self.app.worker = worker
        self.app.hide_window()
        with patch.object(gui.messagebox, 'askyesno', return_value=True):
            self.app.events.put(('tray', 'exit'))
            self.app.poll()
        self.assertTrue(self.app.closed)
        worker.stop.assert_called_once()
        self.tray.close.assert_called_once()
        self.app.close(force=True)  # Idempotent even after Tk was destroyed.
        worker.stop.assert_called_once()

    def test_exit_does_not_ask_to_turn_off_the_remembered_switch(self):
        self.app.start()
        worker = self.app.worker
        self.app.hide_window()
        with patch.object(gui.messagebox, 'askyesno') as confirm:
            self.app.tray_action('exit')
        confirm.assert_not_called()
        self.assertTrue(self.app.closed)
        worker.stop.assert_called_once()
        self.tray.close.assert_called_once()
        self.assertTrue(self.app.run_store.load())

    def test_missing_tray_never_leaves_window_unreachable(self):
        self.tray.ensure_visible.return_value = False
        with patch.object(gui.messagebox, 'showwarning') as warning:
            self.app.hide_window()
        self.assertEqual(self.root.state(), 'normal')
        self.assertFalse(self.app.hidden_to_tray)
        warning.assert_called_once()

    def test_failed_tray_initialization_keeps_window_usable(self):
        self.app.tray = None
        with patch.object(gui.campus_tray, 'TrayIcon', side_effect=OSError('not available')):
            with patch.object(gui.messagebox, 'showwarning'):
                self.app.hide_window()
        self.assertEqual(self.root.state(), 'normal')
        self.assertFalse(self.app.closed)

    def test_tray_failure_restores_hidden_window_without_stopping_worker(self):
        worker = Mock(once=False)
        self.app.worker = worker
        self.app.hide_window()
        self.app.events.put(('tray', 'unavailable'))
        self.app.poll()
        self.assertEqual(self.root.state(), 'normal')
        worker.stop.assert_not_called()

    def test_tray_stop_does_not_close_window_or_tray(self):
        worker = Mock(once=False)
        self.app.worker = worker
        self.app.hide_window()
        self.app.tray_action('stop')
        worker.stop.assert_called_once()
        self.tray.close.assert_not_called()
        self.assertFalse(self.app.closed)
        self.assertEqual(self.root.state(), 'withdrawn')

    def test_windows_shutdown_exits_without_confirmation(self):
        self.app.start()
        worker = self.app.worker
        with patch.object(gui.messagebox, 'askyesno') as confirm:
            self.app.tray_action('shutdown')
        confirm.assert_not_called()
        worker.stop.assert_called_once()
        self.assertTrue(self.app.closed)
        self.assertTrue(self.app.run_store.load())


if __name__ == '__main__':
    unittest.main()

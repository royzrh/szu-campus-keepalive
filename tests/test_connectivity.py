"""Offline connectivity tests; only a loopback HTTP server receives requests."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import types
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / name) for name in ('windows', 'common')]
import campus_core as core


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append((self.path, dict(self.headers)))
        if self.path == '/broken':
            self.wfile.write(b'not an HTTP response\r\n\r\n')
            return
        if self.path == '/slow':
            self.server.entered.set()
            self.server.release.wait(3)
        status, body = {
            '/ok': (200, b'Microsoft Connect Test'),
            '/redirect': (302, b''),
            '/html': (200, b'<html>Sign in</html>'),
            '/slow': (200, b'Microsoft Connect Test'),
            '/newline': (200, b'Microsoft Connect Test\n'),
            '/empty': (204, b''),
        }.get(self.path, (404, b''))
        self.send_response(status)
        if status == 302:
            self.send_header('Location', '/ok')
        self.send_header('Content-Length', str(len(body)))
        try:
            self.end_headers()
            self.wfile.write(body)
        except (OSError, ConnectionError):
            pass

    def log_message(self, *args):
        pass


@contextmanager
def local_server():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.requests, server.entered, server.release = [], threading.Event(), threading.Event()
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
    thread.start()
    try:
        yield server, f'http://127.0.0.1:{server.server_port}'
    finally:
        server.release.set()
        server.shutdown()
        server.server_close()
        thread.join(1)


class NetworkTestCase(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('campus_network'),
                             'independent bounded connectivity probe is missing')
        import campus_network
        self.network = campus_network

    def endpoint(self, url, status=200, body=b'Microsoft Connect Test'):
        return self.network.ProbeEndpoint(url, status, body)


class ConnectivityTests(NetworkTestCase):
    @unittest.skipUnless(os.name == 'nt', 'Windows windowed Python')
    def test_windowed_python_returns_probe_result_without_standard_streams(self):
        executable = Path(sys.executable).with_name('pythonw.exe')
        if not executable.is_file():
            self.skipTest('windowed Python is unavailable')
        with local_server() as (_, base), patch.object(self.network.sys, 'executable', str(executable)):
            result = self.network.probe_internet(threading.Event(),
                endpoints=[self.endpoint(base + '/ok')], timeout=2)
        self.assertEqual(result.state, 'online')

    def test_blocked_dns_is_bounded_and_reaped(self):
        processes, launch = [], subprocess.Popen
        def blocked_resolver(command, **kwargs):
            code = ('import sys,time,socket; sys.path.insert(0,' + repr(str(Path(core.__file__).parent)) + '); '
                    'import campus_network; socket.getaddrinfo=lambda *a,**k: time.sleep(30); '
                    'raise SystemExit(campus_network.probe_entrypoint(sys.argv[1:]))')
            process = launch([sys.executable, '-I', '-S', '-c', code, command[-1]], **kwargs)
            processes.append(process)
            return process
        with patch.object(self.network.subprocess, 'Popen', side_effect=blocked_resolver):
            start = time.monotonic()
            result = self.network.probe_internet(threading.Event(),
                endpoints=[self.endpoint('http://resolver.invalid/check')], timeout=.3)
        self.assertEqual(result.state, 'offline')
        self.assertLess(time.monotonic() - start, 1.5)
        self.assertTrue(all(process.poll() is not None for process in processes))

    def test_exact_response_is_online_without_proxy_or_credentials(self):
        with local_server() as (server, base), patch.dict(os.environ, {
            'HTTP_PROXY': 'http://127.0.0.1:1', 'HTTPS_PROXY': 'http://127.0.0.1:1',
            'ALL_PROXY': 'http://127.0.0.1:1', 'NO_PROXY': '',
        }):
            result = self.network.probe_internet(threading.Event(),
                endpoints=[self.endpoint(base + '/ok')], timeout=2)
        self.assertEqual(result.state, 'online')
        self.assertTrue(result.checked_at)
        self.assertEqual([path for path, _ in server.requests], ['/ok'])
        self.assertFalse({'Cookie', 'Authorization', 'Proxy-Authorization'} & server.requests[0][1].keys())

    def test_redirect_is_not_followed(self):
        with local_server() as (server, base):
            result = self.network.probe_internet(threading.Event(),
                endpoints=[self.endpoint(base + '/redirect')], timeout=2)
        self.assertEqual(result.state, 'offline')
        self.assertEqual([path for path, _ in server.requests], ['/redirect'])

    def test_malformed_http_response_does_not_block_fallback(self):
        with local_server() as (server, base):
            result = self.network.probe_internet(threading.Event(), endpoints=[
                self.endpoint(base + '/broken'), self.endpoint(base + '/ok')], timeout=2)
        self.assertEqual(result.state, 'online')
        self.assertEqual([path for path, _ in server.requests], ['/broken', '/ok'])

    def test_html_or_extra_bytes_are_not_success(self):
        with local_server() as (_, base):
            for path in ('/html', '/newline'):
                with self.subTest(path=path):
                    result = self.network.probe_internet(threading.Event(),
                        endpoints=[self.endpoint(base + path)], timeout=2)
                    self.assertEqual(result.state, 'offline')

    def test_second_endpoint_can_confirm_connection(self):
        with local_server() as (server, base):
            result = self.network.probe_internet(threading.Event(), endpoints=[
                self.endpoint(base + '/html'), self.endpoint(base + '/empty', 204, b'')], timeout=2)
        self.assertEqual(result.state, 'online')
        self.assertEqual([path for path, _ in server.requests], ['/html', '/empty'])

    def test_timeout_reaps_probe_process(self):
        processes, launch = [], subprocess.Popen
        def record(*args, **kwargs):
            process = launch(*args, **kwargs)
            processes.append(process)
            return process
        with local_server() as (_, base), patch.object(self.network.subprocess, 'Popen', side_effect=record):
            start = time.monotonic()
            result = self.network.probe_internet(threading.Event(),
                endpoints=[self.endpoint(base + '/slow')], timeout=.3)
            elapsed = time.monotonic() - start
        self.assertEqual(result.state, 'offline')
        self.assertLess(elapsed, 1.5)
        self.assertTrue(processes)
        self.assertTrue(all(process.poll() is not None for process in processes))

    def test_cancel_interrupts_active_request_and_reaps_process(self):
        processes, launch, results = [], subprocess.Popen, []
        stop = threading.Event()
        def record(*args, **kwargs):
            process = launch(*args, **kwargs)
            processes.append(process)
            return process
        with local_server() as (server, base), patch.object(self.network.subprocess, 'Popen', side_effect=record):
            worker = threading.Thread(target=lambda: results.append(self.network.probe_internet(stop,
                endpoints=[self.endpoint(base + '/slow')], timeout=3)))
            worker.start()
            self.assertTrue(server.entered.wait(2))
            stop.set()
            worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results[0].state, 'unknown')
        self.assertTrue(all(process.poll() is not None for process in processes))

    def test_cancellation_before_launch_does_not_start_process(self):
        stop = threading.Event()
        stop.set()
        with patch.object(self.network.subprocess, 'Popen', side_effect=AssertionError('must not launch')):
            result = self.network.probe_internet(stop)
        self.assertEqual(result.state, 'unknown')

    def test_unavailable_process_is_unknown_not_proven_offline(self):
        with patch.object(self.network.subprocess, 'Popen', side_effect=OSError('private-detail')):
            result = self.network.probe_internet(threading.Event())
        self.assertEqual(result.state, 'unknown')
        self.assertNotIn('private-detail', result.message)

    def test_probe_arguments_reject_credentials_and_unbounded_work(self):
        for endpoint in (self.endpoint('http://user:secret@127.0.0.1/ok'),
                         self.endpoint('file:///etc/passwd'), self.endpoint('http://127.0.0.1/\r\n')):
            with self.subTest(url=endpoint.url), self.assertRaises(ValueError):
                self.network.probe_internet(threading.Event(), endpoints=[endpoint])


class FakeClock:
    def __init__(self):
        self.now = 100.0
    def monotonic(self):
        return self.now
    def wall(self):
        return self.now + 10000


class NetworkWaitTests(NetworkTestCase):
    def test_linux_route_signature_tracks_gateway_but_ignores_packet_counters(self):
        self.assertTrue(hasattr(self.network, '_linux_routes'))
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            route = directory / 'route'
            route.write_text('Iface Destination Gateway Flags RefCnt Use Metric Mask\n'
                             'eth0 00000000 0100000A 0003 0 4 100 00000000\n', encoding='ascii')
            first = self.network._linux_routes(directory)
            route.write_text('Iface Destination Gateway Flags RefCnt Use Metric Mask\n'
                             'eth0 00000000 0100000A 0003 0 99 100 00000000\n', encoding='ascii')
            self.assertEqual(self.network._linux_routes(directory), first)
            route.write_text('Iface Destination Gateway Flags RefCnt Use Metric Mask\n'
                             'eth0 00000000 0200000A 0003 0 99 100 00000000\n', encoding='ascii')
            self.assertNotEqual(self.network._linux_routes(directory), first)

    @unittest.skipUnless(os.name == 'nt', 'Windows IP Helper API')
    def test_windows_route_signature_tracks_gateway_without_route_age(self):
        self.assertTrue(hasattr(self.network, '_windows_best_route'))
        import ctypes
        values = iter([(12, 10, 1), (12, 10, 99), (12, 20, 99)])
        def get_route(destination, source, pointer):
            self.assertEqual(destination, 0x01010101)
            self.assertEqual(source, 0)
            row = pointer._obj
            row.dwForwardIfIndex, row.dwForwardNextHop, row.dwForwardAge = next(values)
            return 0
        with patch.object(ctypes, 'WinDLL', return_value=types.SimpleNamespace(GetBestRoute=get_route)):
            first = self.network._windows_best_route()
            self.assertEqual(self.network._windows_best_route(), first)
            self.assertNotEqual(self.network._windows_best_route(), first)

    def test_stable_route_change_wakes_without_http(self):
        clock, stop, wake = FakeClock(), threading.Event(), threading.Event()
        signatures = iter([('old',), ('new',), ('new',)])
        waiter = self.network.NetworkWaiter(signature=lambda: next(signatures),
            monotonic=clock.monotonic, wall_time=clock.wall, poll_seconds=5)
        waiter.reset()
        def tick(seconds):
            clock.now += seconds
            return False
        with patch.object(wake, 'wait', side_effect=tick), \
                patch.object(self.network, 'probe_internet', side_effect=AssertionError('no HTTP while waiting')):
            reason = waiter.wait(900, stop, wake)
        self.assertEqual(reason, 'network_changed')
        self.assertEqual(clock.now, 110)

    def test_brief_route_change_does_not_trigger_check(self):
        clock, stop, wake = FakeClock(), threading.Event(), threading.Event()
        signatures = iter([('old',), ('new',), ('old',), ('old',)])
        waiter = self.network.NetworkWaiter(signature=lambda: next(signatures),
            monotonic=clock.monotonic, wall_time=clock.wall, poll_seconds=5)
        waiter.reset()
        with patch.object(wake, 'wait', side_effect=lambda seconds: setattr(clock, 'now', clock.now + seconds)):
            reason = waiter.wait(15, stop, wake)
        self.assertEqual(reason, 'scheduled')

    def test_resume_wakes_even_when_source_address_stays_same(self):
        clock, stop, wake = FakeClock(), threading.Event(), threading.Event()
        waiter = self.network.NetworkWaiter(signature=lambda: ('same',),
            monotonic=clock.monotonic, wall_time=clock.wall, poll_seconds=5)
        waiter.reset()
        def resume(seconds):
            clock.now += seconds + 60
        with patch.object(wake, 'wait', side_effect=resume):
            self.assertEqual(waiter.wait(900, stop, wake), 'resume')

    def test_pending_manual_check_is_not_lost(self):
        stop, wake = threading.Event(), threading.Event()
        wake.set()
        waiter = self.network.NetworkWaiter(signature=lambda: ('same',))
        waiter.reset()
        self.assertEqual(waiter.wait(900, stop, wake), 'requested')

    def test_stop_takes_precedence_over_manual_wake(self):
        stop, wake = threading.Event(), threading.Event()
        stop.set()
        wake.set()
        waiter = self.network.NetworkWaiter(signature=lambda: ('same',))
        self.assertEqual(waiter.wait(900, stop, wake), 'stopped')


class WorkerConnectivityTests(unittest.TestCase):
    def worker_types(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'linux'))
        import auth_linux
        return (core.KeepaliveWorker, auth_linux.Worker)

    def test_stop_during_process_launch_reaps_before_returning(self):
        import campus_network as network
        entered, release = threading.Event(), threading.Event()
        children, launch = [], subprocess.Popen
        worker = core.KeepaliveWorker(core.Settings(), lambda *args: None)
        def delayed_launch(command, **kwargs):
            child = launch([sys.executable, '-I', '-S', '-c', 'import time; time.sleep(30)'], **kwargs)
            children.append(child)
            entered.set()
            release.wait(3)
            return child
        probe = threading.Thread(target=lambda: network.probe_internet(worker.stop_event))
        stopper = threading.Thread(target=worker.stop)
        with patch.object(network.subprocess, 'Popen', side_effect=delayed_launch):
            try:
                probe.start()
                self.assertTrue(entered.wait(3))
                stopper.start()
                self.assertTrue(worker.stop_event.wait(1))
                release.set()
                stopper.join(2)
                self.assertFalse(stopper.is_alive())
                self.assertIsNotNone(children[0].poll(), 'stop returned with a probe still running')
            finally:
                release.set()
                if stopper.ident is not None:
                    stopper.join(3)
                probe.join(3)
                for child in children:
                    if child.poll() is None:
                        child.kill()
                    child.wait(3)

    def test_normal_exit_reaps_probe_even_when_worker_cannot_resume(self):
        # Model a resolver that cannot return before the parent exits. Only the
        # external DNS call is replaced; child ownership and shutdown are real.
        source = textwrap.dedent('''
            import pathlib, subprocess, sys, threading, time
            from unittest.mock import patch
            sys.path.insert(0, sys.argv[1])
            import campus_core as core
            import campus_network as network
            pid_file = pathlib.Path(sys.argv[2])
            launch = subprocess.Popen
            class Engine:
                def __init__(self, **kwargs): pass
                def check(self, *args, **kwargs):
                    return core.CheckResult(True, 'online', 'fixture')
            def blocked_dns(command, **kwargs):
                code = ('import os,pathlib,socket,sys,time; '
                        'sys.path.insert(0,sys.argv[1]); import campus_network; '
                        'socket.getaddrinfo=lambda *a,**k: '
                        '(pathlib.Path(sys.argv[2]).write_text(str(os.getpid())),time.sleep(30))[1]; '
                        'raise SystemExit(campus_network.probe_entrypoint(sys.argv[3:]))')
                return launch([sys.executable, '-I', '-S', '-c', code,
                               sys.argv[1], str(pid_file), command[-1]], **kwargs)
            worker = core.KeepaliveWorker(core.Settings(), lambda *args: None,
                                           engine_factory=Engine)
            # Once in the probe loop, prevent its daemon thread from executing
            # finally. stop() must finish child cleanup on the caller's thread.
            worker.stop_event.wait = lambda timeout=None: time.sleep(30)
            with patch.object(network.subprocess, 'Popen', side_effect=blocked_dns):
                worker.start()
                deadline = time.monotonic() + 5
                while not pid_file.exists() and time.monotonic() < deadline:
                    time.sleep(.01)
                assert pid_file.exists(), 'probe never started'
                worker.stop()
        ''')
        with tempfile.TemporaryDirectory() as temporary:
            pid_file = Path(temporary) / 'probe.pid'
            try:
                parent = subprocess.run([sys.executable, '-I', '-B', '-c', source,
                    str(Path(core.__file__).parent), str(pid_file)],
                    capture_output=True, text=True, timeout=10)
                self.assertEqual(parent.returncode, 0, parent.stderr)
                probe_pid = int(pid_file.read_text())
                self.assertFalse(self.process_alive(probe_pid),
                                 'network probe survived normal application exit')
            finally:
                if pid_file.exists():
                    probe_pid = int(pid_file.read_text())
                    if self.process_alive(probe_pid):
                        os.kill(probe_pid, signal.SIGTERM)

    @staticmethod
    def process_alive(pid):
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel.OpenProcess(0x100000, False, pid)
            if not handle:
                return False
            try:
                return kernel.WaitForSingleObject(handle, 0) == 258
            finally:
                kernel.CloseHandle(handle)
        try:
            os.kill(pid, 0)
            stat = Path(f'/proc/{pid}/stat')
            return not (stat.exists() and stat.read_text().rsplit(')', 1)[1].split()[0] == 'Z')
        except ProcessLookupError:
            return False

    def test_result_callback_does_not_block_concurrent_settings_update(self):
        import campus_network as network
        for worker_type in self.worker_types():
            with self.subTest(worker=worker_type.__name__):
                updated, observations, editors = threading.Event(), [], []
                class Engine:
                    def __init__(self, **kwargs): pass
                    def check(self, config, **kwargs):
                        return core.CheckResult(True, 'online', '已确认在线')
                def edit():
                    worker.update(core.Settings('new', 'new-secret'))
                    updated.set()
                def emit(name, value):
                    if name == 'result':
                        editor = threading.Thread(target=edit, daemon=True)
                        editors.append(editor)
                        editor.start()
                        observations.append(updated.wait(.5))
                        worker.stop()
                worker = worker_type(core.Settings('old', 'old-secret'), emit,
                    engine_factory=Engine, internet_probe=lambda stop: network.InternetResult('online'))
                worker.run()
                for editor in editors:
                    editor.join(1)
                self.assertEqual(observations, [True])

    def test_authentication_and_internet_results_stay_independent(self):
        self.assertIn('internet_state', core.CheckResult.__dataclass_fields__)
        import campus_network as network
        from test_campus_keepalive import FakePortal, online
        for worker_type in self.worker_types():
            for account, state, authenticated in [('test', 'online', True), ('someone', 'other_account', False)]:
                with self.subTest(worker=worker_type.__name__, account=account):
                    portal, events = FakePortal('teaching', [online(account=account)]), []
                    worker = worker_type(core.Settings('test', 'fake-secret'),
                        lambda name, value: events.append((name, value)), once=True,
                        engine_factory=lambda **kwargs: core.Engine(portals=[portal], **kwargs),
                        internet_probe=lambda stop: network.InternetResult('offline', '探测未通过', 'probe-time'))
                    worker.run()
                    result = next(value for name, value in events if name == 'result')
                    self.assertEqual((result.online, result.state), (authenticated, state))
                    self.assertEqual((result.internet_state, result.internet_checked_at), ('offline', 'probe-time'))
                    self.assertEqual(portal.logins, 0)

    def test_offline_retry_keeps_user_interval(self):
        self.assertIn('internet_state', core.CheckResult.__dataclass_fields__)
        import campus_network as network
        for worker_type in self.worker_types():
            events = []
            class Engine:
                def __init__(self, **kwargs): pass
                def check(self, config, **kwargs):
                    return core.CheckResult(False, 'unreachable', '连接失败')
            def emit(name, value):
                events.append((name, value))
                if name == 'next': worker.stop()
            worker = worker_type(core.Settings('test', 'fake-secret', 7), emit,
                engine_factory=Engine, internet_probe=lambda stop: network.InternetResult('offline'))
            with patch.object(core.time, 'time', return_value=10000), \
                    patch.object(core.time, 'monotonic', return_value=1000):
                worker.run()
            self.assertIn(('next', (10420, 1420)), events)

    def test_update_during_check_is_used_immediately(self):
        self.assertIn('internet_state', core.CheckResult.__dataclass_fields__)
        import campus_network as network
        for worker_type in self.worker_types():
            checked, results = [], []
            class Engine:
                def __init__(self, **kwargs): pass
                def check(self, config, **kwargs):
                    checked.append(config.username)
                    if len(checked) == 1:
                        worker.update(core.Settings('new', 'new-secret', 7))
                    return core.CheckResult(True, 'online', '已确认在线', account=config.username)
            def emit(name, value):
                if name == 'result':
                    results.append(value.account)
                    if value.account == 'new': worker.stop()
            worker = worker_type(core.Settings('old', 'old-secret'), emit,
                engine_factory=Engine, internet_probe=lambda stop: network.InternetResult('online'))
            worker.start()
            worker.thread.join(1)
            worker.stop()
            self.assertFalse(worker.thread.is_alive())
            self.assertEqual(checked, ['old', 'new'])
            self.assertEqual(results, ['new'])

    def test_manual_check_during_probe_is_not_lost(self):
        self.assertIn('internet_state', core.CheckResult.__dataclass_fields__)
        import campus_network as network
        for worker_type in self.worker_types():
            results, probes = [], []
            class Engine:
                def __init__(self, **kwargs): pass
                def check(self, config, **kwargs): return core.CheckResult(True, 'online', '已确认在线')
            def probe(stop):
                probes.append(1)
                if len(probes) == 1: worker.check_now()
                return network.InternetResult('online')
            def emit(name, value):
                if name == 'result':
                    results.append(value)
                    if len(results) == 2: worker.stop()
            worker = worker_type(core.Settings('test', 'fake-secret'), emit,
                engine_factory=Engine, internet_probe=probe)
            worker.start()
            worker.thread.join(1)
            worker.stop()
            self.assertFalse(worker.thread.is_alive())
            self.assertEqual(len(results), 2)

    def test_stop_during_probe_does_not_publish_late_result(self):
        self.assertIn('internet_state', core.CheckResult.__dataclass_fields__)
        import campus_network as network
        for worker_type in self.worker_types():
            events = []
            class Engine:
                def __init__(self, **kwargs): pass
                def check(self, config, **kwargs): return core.CheckResult(True, 'online', '已确认在线')
            def probe(stop):
                worker.stop()
                return network.InternetResult('unknown')
            worker = worker_type(core.Settings('test', 'fake-secret'),
                lambda name, value: events.append(name), engine_factory=Engine, internet_probe=probe)
            worker.run()
            self.assertNotIn('result', events)
            self.assertEqual(events[-1], 'done')


if __name__ == '__main__':
    unittest.main()

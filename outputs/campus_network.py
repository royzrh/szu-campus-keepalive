"""Independent Internet checks and local route-change scheduling, stdlib only.

No campus credentials, cookie jars, proxy settings or authentication state enter
this module. DNS and HTTP run in a disposable subprocess so even an OS resolver
that ignores socket timeouts cannot pin the keepalive worker indefinitely.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


@dataclass(frozen=True)
class ProbeEndpoint:
    url: str
    status: int
    body: bytes


@dataclass(frozen=True)
class InternetResult:
    state: str = 'unknown'
    message: str = '尚未检查互联网连接。'
    checked_at: str = ''


# Official NCSI and Firefox captive-portal contracts. Exact status/body checks
# deliberately reject login pages and redirects instead of interpreting any 200
# as Internet access. An endpoint outage still does not imply failed campus auth.
DEFAULT_ENDPOINTS = (
    ProbeEndpoint('http://www.msftconnecttest.com/connecttest.txt', 200, b'Microsoft Connect Test'),
    ProbeEndpoint('http://firefox-portal-detection.com/generate_204', 204, b''),
)


def _now():
    return datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %z')


def _result(state):
    return InternetResult(state, {
        'online': '互联网探测已通过。',
        'offline': '互联网探测未通过，请检查网络连接。',
        'unknown': '本次未能完成互联网检查。',
    }[state], _now())


def _validate(endpoints, timeout):
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or not 0 < timeout <= 15:
        raise ValueError('互联网检查超时时间无效。')
    if not 1 <= len(endpoints) <= 2:
        raise ValueError('互联网检查入口数量无效。')
    for endpoint in endpoints:
        try:
            part = urllib.parse.urlsplit(endpoint.url)
            port = part.port
            if (part.scheme not in ('http', 'https') or not part.hostname or
                    part.username is not None or part.password is not None or part.fragment or
                    any(ord(c) <= 32 or ord(c) == 127 for c in endpoint.url) or
                    len(endpoint.url) > 512 or type(endpoint.status) is not int or
                    not 200 <= endpoint.status < 300 or not isinstance(endpoint.body, bytes) or
                    len(endpoint.body) > 256):
                raise ValueError()
        except (AttributeError, TypeError, ValueError):
            raise ValueError('互联网检查入口无效。') from None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _probe_http(endpoints, timeout):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    deadline = time.monotonic() + timeout
    for index, endpoint in enumerate(endpoints):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        request = urllib.request.Request(endpoint.url, method='GET', headers={
            'User-Agent': 'SZUCampusConnectivity/1.0', 'Cache-Control': 'no-cache',
            'Accept': '*/*', 'Connection': 'close',
        })
        try:
            with opener.open(request, timeout=remaining / (len(endpoints) - index)) as response:
                if response.status == endpoint.status and response.read(len(endpoint.body) + 1) == endpoint.body:
                    return 'online'
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
            pass
    return 'offline'


def probe_entrypoint(args):
    """Private executable entry point, before importing/creating any GUI.

    Exit status is the complete protocol: 0 online, 1 offline, 2 invalid/unknown.
    A windowed frozen application has no standard streams. No URL, response,
    error detail, or environment value is returned or written to a log.
    """
    try:
        if len(args) != 1 or len(args[0]) > 4096:
            return 2
        payload = json.loads(args[0])
        endpoints = tuple(ProbeEndpoint(item['url'], item['status'], bytes.fromhex(item['body']))
                          for item in payload['endpoints'])
        _validate(endpoints, payload['timeout'])
        state = _probe_http(endpoints, payload['timeout'])
        return 0 if state == 'online' else 1
    except (KeyError, TypeError, ValueError, OSError):
        return 2


def _reap(process):
    if process.poll() is None:
        process.kill()
    process.wait(timeout=1)


class ProbeStop(threading.Event):
    """Cancellation owns the probe child, including during interpreter exit."""
    def __init__(self):
        super().__init__()
        self._process_lock = threading.Lock()
        self._process = None

    def launch(self, command, **kwargs):
        # Stop and launch share a lock: a late launch cannot escape shutdown.
        with self._process_lock:
            if self.is_set():
                return None
            self._process = subprocess.Popen(command, **kwargs)
            return self._process

    def reap(self, process):
        with self._process_lock:
            if self._process is process:
                _reap(process)
                self._process = None

    def set(self):
        super().set()
        # Do not depend on the daemon worker getting another timeslice before
        # Tk closes or the service exits. Cancel and reap on the stopping thread.
        with self._process_lock:
            if self._process is not None:
                _reap(self._process)
                self._process = None


def probe_internet(stop, *, endpoints=None, timeout=5.0):
    """Return independent connectivity evidence within one total deadline.

    The only child process is reaped on success, timeout and cancellation.
    The 50 ms event wait makes manual stop responsive without background threads.
    """
    endpoints = tuple(DEFAULT_ENDPOINTS if endpoints is None else endpoints)
    _validate(endpoints, timeout)
    if stop.is_set():
        return _result('unknown')
    payload = json.dumps({'timeout': timeout, 'endpoints': [
        {'url': endpoint.url, 'status': endpoint.status, 'body': endpoint.body.hex()}
        for endpoint in endpoints]}, separators=(',', ':'))
    if getattr(sys, 'frozen', False):
        command = [sys.executable, '--network-probe', payload]
    else:
        command = [sys.executable, '-I', '-S', str(Path(__file__).resolve()), '--network-probe', payload]
    process = None
    deadline = time.monotonic() + timeout
    try:
        launch = stop.launch if isinstance(stop, ProbeStop) else subprocess.Popen
        process = launch(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if process is None:
            return _result('unknown')
        while process.poll() is None:
            if stop.is_set():
                return _result('unknown')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return _result('offline')
            stop.wait(min(.05, remaining))
        if stop.is_set():
            return _result('unknown')
        return _result({0: 'online', 1: 'offline'}.get(process.returncode, 'unknown'))
    except (OSError, ValueError, TypeError):
        return _result('unknown')
    finally:
        if process is not None:
            if isinstance(stop, ProbeStop):
                stop.reap(process)
            else:
                _reap(process)


def _linux_routes(directory=Path('/proc/net')):
    routes = []
    for name in ('route', 'ipv6_route'):
        try:
            with (directory / name).open(encoding='ascii', errors='replace') as source:
                rows = source.read(262144).splitlines()
            for line in rows:
                fields = line.split()
                if name == 'route' and len(fields) >= 8 and fields[1] == '00000000':
                    routes.append(('v4', fields[0], fields[2], fields[3], fields[6], fields[7]))
                elif name == 'ipv6_route' and len(fields) >= 10 and fields[0] == '0' * 32 and fields[1] == '00':
                    # IPv6 columns 6/7 are counters and must not trigger wakeups.
                    routes.append(('v6', fields[9], fields[4], fields[5], fields[8]))
        except OSError:
            pass
    return tuple(sorted(routes))


def _windows_best_route():
    import ctypes
    from ctypes import wintypes

    class Route(ctypes.Structure):
        _fields_ = [(name, wintypes.DWORD) for name in (
            'dwForwardDest', 'dwForwardMask', 'dwForwardPolicy', 'dwForwardNextHop',
            'dwForwardIfIndex', 'dwForwardType', 'dwForwardProto', 'dwForwardAge',
            'dwForwardNextHopAS', 'dwForwardMetric1', 'dwForwardMetric2',
            'dwForwardMetric3', 'dwForwardMetric4', 'dwForwardMetric5')]

    try:
        function = ctypes.WinDLL('iphlpapi').GetBestRoute
        function.argtypes = [wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(Route)]
        function.restype = wintypes.DWORD
        route = Route()
        if function(0x01010101, 0, ctypes.byref(route)) == 0:
            return (route.dwForwardIfIndex, route.dwForwardNextHop,
                    route.dwForwardDest, route.dwForwardMask, route.dwForwardMetric1)
    except (OSError, AttributeError):
        pass
    return ()


def route_signature():
    """Read OS-selected source addresses without DNS or transmitting packets."""
    signature = []
    for family, destination in ((socket.AF_INET, ('1.1.1.1', 80)),
                                (socket.AF_INET6, ('2606:4700:4700::1111', 80))):
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as connection:
                connection.settimeout(.1)
                connection.connect(destination)
                address = connection.getsockname()[0]
                signature.append((family, str(ipaddress.ip_address(address))))
        except (OSError, ValueError):
            signature.append((family, ''))
    routes = _windows_best_route() if os.name == 'nt' else _linux_routes()
    return tuple(signature), routes


class NetworkWaiter:
    """A single worker's interruptible wait; no watcher thread or HTTP polling."""
    def __init__(self, *, signature=route_signature, monotonic=time.monotonic,
                 wall_time=time.time, poll_seconds=5):
        self.signature = signature
        self.monotonic, self.wall_time = monotonic, wall_time
        self.poll_seconds = poll_seconds
        self.current, self.candidate = None, None

    def reset(self):
        self.current, self.candidate = self.signature(), None

    def wait(self, seconds, stop, wake):
        deadline = self.monotonic() + seconds
        previous_mono, previous_wall = self.monotonic(), self.wall_time()
        while True:
            if stop.is_set():
                return 'stopped'
            if wake.is_set():
                return 'requested'
            remaining = deadline - self.monotonic()
            if remaining <= 0:
                return 'scheduled'
            period = min(self.poll_seconds, remaining)
            wake.wait(period)
            if stop.is_set():
                return 'stopped'
            if wake.is_set():
                return 'requested'
            mono, wall = self.monotonic(), self.wall_time()
            # Linux monotonic excludes suspend; Windows may include it. Test
            # both clocks so either behavior triggers a prompt check on resume.
            if mono - previous_mono > period + 10 or wall - previous_wall > period + 10:
                return 'resume'
            previous_mono, previous_wall = mono, wall
            observed = self.signature()
            if observed != self.current:
                if observed == self.candidate:
                    self.current, self.candidate = observed, None
                    return 'network_changed'
                self.candidate = observed
            else:
                self.candidate = None


if __name__ == '__main__':
    raise SystemExit(probe_entrypoint(sys.argv[2:]) if sys.argv[1:2] == ['--network-probe'] else 2)

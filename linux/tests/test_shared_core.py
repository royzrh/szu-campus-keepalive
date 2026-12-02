"""Reuse the existing protocol tests, without Windows registry/mutex/GUI tests."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tests'))
import test_campus_keepalive as existing
import test_connectivity as connectivity


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for name in ('ParsingTests', 'EngineTests', 'RunStateTests', 'ProtocolTests', 'WorkerTests'):
        suite.addTests(loader.loadTestsFromTestCase(getattr(existing, name)))
    for name in ('ConnectivityTests', 'NetworkWaitTests', 'WorkerConnectivityTests'):
        suite.addTests(loader.loadTestsFromTestCase(getattr(connectivity, name)))
    return suite

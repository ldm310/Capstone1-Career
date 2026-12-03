import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
import detail_worker
import worker

class Loopback(unittest.TestCase):
    def test_locked_origin_no_redirect_oversize_or_non_success(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                self.send_response(self.server.status)
                self.send_header('Location', '/different')
                self.end_headers()
                self.wfile.write(self.server.body)
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http:
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(http.shutdown)
            origin = 'http://127.0.0.1:' + str(http.server_port)
            http.body = json.dumps({'items': [{'seq': 1, 'focus': 'A', 'criterion': 'B', 'reason': 'unused'}]}).encode()
            http.status = 200
            self.assertEqual(detail_worker.fetch_focus(origin, 'be:1'), [dict(seq=1, focus='A', criterion='B')])
            for bad in ('https://127.0.0.1', 'http://example.invalid', origin + '/path', origin + '?q=1',
                        'http://a@127.0.0.1', 'http://127.0.0.1#fragment'):
                with self.assertRaises(ValueError):
                    detail_worker.origin(bad)
            for status, body in [(302, b''), (503, b''), (200, b' ' * 600000)]:
                http.status, http.body = status, body
                with self.assertRaisesRegex(detail_worker.DetailError, 'focus_unavailable'):
                    detail_worker.fetch_focus(origin, 'be:1')
            http.shutdown()
            thread.join(5)

    def test_real_child_heartbeat_reap_restart_and_stop(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'LV_DETAIL_ENABLED': 'off'}):
            root = Path(folder)
            supervisor = worker.DetailSupervisor(str(root), interval=.05)
            supervisor.start()
            self.addCleanup(supervisor.stop)
            def wait_for(test):
                end = time.monotonic() + 8
                while time.monotonic() < end:
                    if test():
                        return
                    time.sleep(.03)
                self.fail('child did not reach expected state')
            db_path = root / 'detail' / 'queue.sqlite'
            def ready():
                if not db_path.is_file():
                    return False
                db = sqlite3.connect(db_path)
                try:
                    return db.execute('SELECT enabled,reason FROM detail_runtime').fetchone() == (0, 'disabled')
                except sqlite3.OperationalError:
                    return False
                finally:
                    db.close()
            wait_for(ready)
            first = supervisor.process
            first.kill()
            wait_for(lambda: supervisor.process is not None and supervisor.process.pid != first.pid)
            second = supervisor.process
            self.assertIsNotNone(first.returncode)
            supervisor.stop()
            self.assertIsNotNone(second.poll())
            env = worker.detail_environment({'GITHUB_TOKEN': 'synthetic', 'LV_LLM_ENABLED': 'on',
                                            'LV_DETAIL_ENABLED': 'off', 'ANTHROPIC_BASE_URL': 'bad',
                                            'PGPASSWORD': 'synthetic', 'ANTHROPIC_API_KEY': 'synthetic'})
            self.assertEqual(set(env), {'LV_DETAIL_ENABLED', 'ANTHROPIC_API_KEY'})

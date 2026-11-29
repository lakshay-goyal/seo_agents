"""HttpProbeWorkerPool: isolated probe workers are reused, overrunning ones are replaced, idle ones are stopped."""

import http.server
import os
import threading
import time
import unittest
from unittest.mock import patch

from seo_agents.codebase_exploration.live_site_measurement import http_probe_worker_pool
from seo_agents.codebase_exploration.live_site_measurement.http_probe import probe
from seo_agents.codebase_exploration.live_site_measurement.http_probe_worker_pool import HttpProbeWorkerPool

TIMING_KEYS = {'request_to_headers_ms', 'request_to_first_body_byte_ms', 'bounded_body_read_ms'}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *arguments):
        return

    def do_GET(self):
        if self.path == '/trickle':   # one byte every 0.3 s: no socket timeout, but a long whole observation
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            for _ in range(20):
                self.wfile.write(b'x')
                self.wfile.flush()
                time.sleep(0.3)
            return
        body = '<html><head><title>Café</title></head><body><h1>Hi</h1></body></html>'.encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class HttpProbeWorkerPoolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.server.server_address[1]}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.pool = HttpProbeWorkerPool()
        self.addCleanup(self.pool.close)

    def request(self, path, timeout=5):
        return {'url': self.base + path, 'timeout': timeout, 'max_body_bytes': 512_000}

    def without_timings(self, result):
        return {key: value for key, value in result.items() if key not in TIMING_KEYS}

    def test_worker_answers_like_an_in_process_probe_and_is_reused(self):
        first = self.pool.probe(self.request('/'), wall_time_seconds=6)
        worker = self.pool.idle_workers[0][0]
        second = self.pool.probe(self.request('/about'), wall_time_seconds=6)
        with patch.dict(os.environ, {}, clear=True):   # the worker runs with an empty environment
            in_process = probe(self.request('/'))
        self.assertEqual(self.without_timings(first), self.without_timings(in_process))
        self.assertIn('Café', first['initial_html'])
        self.assertEqual(second['status'], 'success')
        self.assertEqual([idle for idle, _ in self.pool.idle_workers], [worker])

    def test_worker_over_its_wall_time_budget_is_killed_and_replaced(self):
        result = self.pool.probe(self.request('/trickle', timeout=2), wall_time_seconds=1)
        self.assertEqual(result, {'status': 'timeout', 'error': 'Whole URL observation exceeded wall time budget'})
        self.assertEqual(self.pool.idle_workers, [])
        self.assertEqual(self.pool.probe(self.request('/'), wall_time_seconds=6)['status'], 'success')

    def test_stale_idle_worker_is_stopped_instead_of_reused(self):
        self.pool.probe(self.request('/'), wall_time_seconds=6)
        stale = self.pool.idle_workers[0][0]
        with patch.object(http_probe_worker_pool, 'REUSE_IDLE_WORKER_SECONDS', -1):
            self.pool.probe(self.request('/'), wall_time_seconds=6)
        self.assertIsNotNone(stale.poll())
        self.assertNotIn(stale, [idle for idle, _ in self.pool.idle_workers])

    def test_close_stops_idle_workers(self):
        self.pool.probe(self.request('/'), wall_time_seconds=6)
        worker = self.pool.idle_workers[0][0]
        self.pool.close()
        self.assertIsNotNone(worker.poll())
        self.assertEqual(self.pool.idle_workers, [])


if __name__ == '__main__':
    unittest.main()

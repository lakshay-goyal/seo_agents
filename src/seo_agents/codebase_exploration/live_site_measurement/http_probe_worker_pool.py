"""HttpProbeWorkerPool: reusable isolated worker processes that each probe one URL at a time (http_probe.py).

A worker is `python -I -B http_probe.py` started with an empty environment (no tokens, cookies or proxies from this
process). It reads one JSON request per line and writes one JSON result per line, so a Python interpreter starts once
per concurrent caller instead of once per URL. Each request has a wall-time budget: a worker that overruns it is
killed and the caller gets the 'timeout' result. A worker that dies or answers with something that is not JSON is
discarded and never reused.

Idle workers are not kept forever: the pool does not reuse a worker idle for more than REUSE_IDLE_WORKER_SECONDS, and
a worker exits by itself after WORKER_IDLE_EXIT_SECONDS without a request (http_probe.answer_probe_requests).
PROCESS_HTTP_PROBE_WORKER_POOL is the process-wide pool, closed by an atexit hook.
"""

from __future__ import annotations

import atexit
import json
from pathlib import Path
import subprocess
import sys
import threading
import time

WORKER_SCRIPT = Path(__file__).with_name('http_probe.py')
REUSE_IDLE_WORKER_SECONDS = 20
WORKER_IDLE_EXIT_SECONDS = 60   # longer than REUSE_IDLE_WORKER_SECONDS: the pool never writes to a worker that is exiting
WORKER_STOP_SECONDS = 2


class HttpProbeWorkerPool:
    """Idle workers waiting for their next URL; a caller takes one (or starts one), probes, and puts it back."""

    def __init__(self, worker_script=WORKER_SCRIPT):
        self.worker_script = worker_script
        self.lock = threading.Lock()
        self.idle_workers = []   # (worker process, time it became idle)

    def probe(self, request, *, wall_time_seconds):
        """http_probe.probe(request) run in a worker; the 'timeout' result when it takes longer than wall_time_seconds."""
        worker = self.take_idle_worker() or self.start_worker()
        expired = threading.Event()

        def stop_overrunning_worker():
            expired.set()
            worker.kill()
        timer = threading.Timer(wall_time_seconds, stop_overrunning_worker)
        timer.start()
        try:
            worker.stdin.write(json.dumps(request) + '\n')
            worker.stdin.flush()
            answer = worker.stdout.readline()
        except OSError:   # the worker exited before reading the request
            answer = ''
        finally:
            timer.cancel()
        if expired.is_set():
            self.discard(worker)
            return {'status': 'timeout', 'error': 'Whole URL observation exceeded wall time budget'}
        if not answer:
            self.discard(worker)
            return {'status': 'failed', 'error': 'HTTP worker failed'}
        try:
            result = json.loads(answer)
        except ValueError:
            self.discard(worker)
            return {'status': 'failed', 'error': 'HTTP worker returned invalid JSON'}
        with self.lock:
            self.idle_workers.append((worker, time.monotonic()))
        return result

    def start_worker(self):
        """A new isolated worker: `python -I -B http_probe.py <idle exit seconds>`, empty environment, stderr discarded."""
        return subprocess.Popen([sys.executable, '-I', '-B', str(self.worker_script), str(WORKER_IDLE_EXIT_SECONDS)],
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env={})

    def take_idle_worker(self):
        """The most recently used idle worker that is still fresh, else None; stale idle workers are stopped."""
        stale = []
        worker = None
        with self.lock:
            now = time.monotonic()
            while self.idle_workers:
                candidate, idle_since = self.idle_workers.pop()
                if now - idle_since <= REUSE_IDLE_WORKER_SECONDS and candidate.poll() is None:
                    worker = candidate
                    break
                stale.append(candidate)
        for candidate in stale:
            self.stop(candidate)
        return worker

    def discard(self, worker):
        """Kill a worker that overran, died or answered garbage, and reap it."""
        worker.kill()
        self.stop(worker)

    @staticmethod
    def stop(worker):
        """Close the worker's request pipe (it exits after its current line) and reap it; kill it if it lingers."""
        for pipe in (worker.stdin, worker.stdout):
            try:
                pipe.close()
            except OSError:
                pass
        try:
            worker.wait(WORKER_STOP_SECONDS)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait()

    def close(self):
        """Stop every idle worker (registered with atexit)."""
        with self.lock:
            workers, self.idle_workers = [worker for worker, _ in self.idle_workers], []
        for worker in workers:
            self.stop(worker)


PROCESS_HTTP_PROBE_WORKER_POOL = HttpProbeWorkerPool()   # every fetch_baseline() in this process shares it
atexit.register(PROCESS_HTTP_PROBE_WORKER_POOL.close)

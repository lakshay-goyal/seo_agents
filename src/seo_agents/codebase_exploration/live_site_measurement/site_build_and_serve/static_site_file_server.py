"""Serve built HTML from a directory with static-hosting semantics.

    CleanURLHandler           /about -> about.html or about/index.html; custom 404.html; optional SPA fallback
    serve_directory()         start a threaded local HTTP server for one directory

Which directory to serve (and whether the host rewrites to index.html) is decided in built_html_root_detection.py.
"""

from __future__ import annotations

import functools
import http.server
import os
import threading

from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.repository_process_runner import free_port


class CleanURLHandler(http.server.SimpleHTTPRequestHandler):
    """Static hosting semantics: /about -> about.html or about/index.html; custom 404.html;
    no directory listings; optional SPA fallback (unknown extension-less paths -> /index.html),
    which is how Vercel/Netlify rewrites serve client-routed apps."""

    spa_fallback = False

    def log_message(self, *args):
        return

    def list_directory(self, path):
        return self._not_found()

    def _not_found(self):
        not_found = os.path.join(self.directory, '404.html')
        body = open(not_found, 'rb').read() if os.path.exists(not_found) else b'<h1>Not Found</h1>'
        self.send_response(404)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        return _BytesFile(body)

    def send_head(self):
        path = self.translate_path(self.path)
        if not os.path.exists(path):
            clean = self.path.split('?', 1)[0].split('#', 1)[0].rstrip('/')
            if os.path.exists(path.rstrip('/') + '.html'):
                self.path = clean + '.html'
                return super().send_head()
            if self.spa_fallback and '.' not in clean.rsplit('/', 1)[-1]:
                self.path = '/index.html'
                return super().send_head()
            return self._not_found()
        if os.path.isdir(path) and not os.path.exists(os.path.join(path, 'index.html')):
            if self.spa_fallback:
                self.path = '/index.html'
                return super().send_head()
            return self._not_found()
        return super().send_head()


class _BytesFile:
    def __init__(self, data):
        self.data = data

    def read(self, *args):
        data, self.data = self.data, b''
        return data

    def close(self):
        pass


# How often the serving loop checks for shutdown(): ServedSite.close() waits up to this long for the loop to stop.
SHUTDOWN_POLL_SECONDS = 0.02


def serve_directory(directory, spa=False):
    """(server, base URL): a ThreadingHTTPServer for `directory` on a free 127.0.0.1 port, served from a daemon thread."""
    port = free_port()
    handler_class = type('Handler', (CleanURLHandler,), {'spa_fallback': spa})
    handler = functools.partial(handler_class, directory=str(directory))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler)
    threading.Thread(target=server.serve_forever, kwargs={'poll_interval': SHUTDOWN_POLL_SECONDS}, daemon=True).start()
    return server, f'http://127.0.0.1:{port}'

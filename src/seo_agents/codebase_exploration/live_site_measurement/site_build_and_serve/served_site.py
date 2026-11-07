"""ServedSite: the handle for whatever is being measured (deployed URL, local static server, preview server, nothing)."""

from __future__ import annotations

from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.repository_process_runner import stop_process_group


class ServedSite:
    """Handle for whatever is being measured; `close()` stops any server we started."""

    def __init__(self, mode, base_url=None, *, output_dir=None, log=None, limitations=None, server=None, process=None):
        self.mode, self.base_url, self.output_dir = mode, base_url, output_dir
        self.log, self.limitations = log or [], limitations or []
        self._server, self._process = server, process

    def describe(self):
        return {'mode': self.mode, 'base_url': self.base_url, 'output_dir': str(self.output_dir) if self.output_dir else None,
                'log': self.log[-20:], 'limitations': self.limitations}

    def close(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._process is not None:
            stop_process_group(self._process)
            self._process = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

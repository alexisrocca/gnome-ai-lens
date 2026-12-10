"""Test helpers: the fake claude and waiting on the GLib loop."""

import json
import os
import tempfile
from pathlib import Path
from unittest import mock

from gi.repository import GLib

FAKE_CLAUDE = Path(__file__).with_name('fake_claude.py')
FAKE_CODEX = Path(__file__).with_name('fake_codex.py')
MISSING_SESSION = '00000000-0000-0000-0000-000000000000'  # also a missing Codex thread


class FakeClaude:
    """Context with GNOME_AI_LENS_CLAUDE and GNOME_AI_LENS_CODEX pointing to the fakes,
    and their logs (claude: arguments of each run; codex: every message it received)."""

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.log = self.dir / 'argv.log'
        self.codex_log = self.dir / 'codex.log'
        self._env = mock.patch.dict(os.environ, {'GNOME_AI_LENS_CLAUDE': str(FAKE_CLAUDE),
                                                 'FAKE_CLAUDE_LOG': str(self.log),
                                                 'GNOME_AI_LENS_CODEX': str(FAKE_CODEX),
                                                 'FAKE_CODEX_LOG': str(self.codex_log)})
        self._env.start()
        return self

    def __exit__(self, *exc):
        self._env.stop()
        self._tmp.cleanup()

    def last_argv(self):
        return json.loads(self.log.read_text().splitlines()[-1])

    def codex_requests(self, method):
        """The params of every `method` request the fake codex received."""
        if not self.codex_log.exists():
            return []
        messages = [json.loads(line) for line in self.codex_log.read_text().splitlines()]
        return [m.get('params') for m in messages if m.get('method') == method]


def run_until(condition, timeout_ms=10000):
    """Run the GLib loop until condition() is true. Returns whether it was met."""
    context = GLib.main_context_default()
    deadline = GLib.get_monotonic_time() + timeout_ms * 1000
    while not condition():
        if GLib.get_monotonic_time() > deadline:
            return False
        if not context.iteration(False):
            GLib.usleep(2000)
    return True

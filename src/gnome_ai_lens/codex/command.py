"""How the Codex CLI is invoked."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def codex_bin() -> str:
    """The Codex executable. GNOME_AI_LENS_CODEX overrides it (used by the tests)."""
    override = os.environ.get('GNOME_AI_LENS_CODEX')
    if override:
        return override
    found = shutil.which('codex')
    if found:
        return found
    # GNOME Shell launches the app without ~/.local/bin in PATH.
    local = Path.home() / '.local' / 'bin' / 'codex'
    return str(local) if local.exists() else 'codex'


def build_argv() -> list[str]:
    """The app server over stdio. Model, sandbox and approvals go in each thread."""
    return [codex_bin(), 'app-server']

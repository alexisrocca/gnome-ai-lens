"""How Claude Code is invoked: where the executable is and which arguments it gets."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from .prompts import system_prompt


def claude_bin() -> str:
    """The Claude Code executable. GNOME_AI_LENS_CLAUDE overrides it (used by the tests)."""
    override = os.environ.get('GNOME_AI_LENS_CLAUDE')
    if override:
        return override
    found = shutil.which('claude')
    if found:
        return found
    # GNOME Shell launches the app without ~/.local/bin in PATH.
    local = Path.home() / '.local' / 'bin' / 'claude'
    return str(local) if local.exists() else 'claude'


def build_argv(config: dict, workdir: str, session_id: str | None = None) -> list[str]:
    """Arguments for `claude -p` in stream-json mode, in both directions.

    Permission requests arrive over stdio thanks to --permission-prompt-tool stdio;
    --permission-mode default forces anything that modifies the system to ask,
    regardless of the user's Claude Code settings.
    """
    argv = [claude_bin(), '-p',
            '--input-format', 'stream-json',
            '--output-format', 'stream-json',
            '--verbose', '--include-partial-messages',
            '--permission-mode', 'default',
            '--permission-prompt-tool', 'stdio',
            '--append-system-prompt', system_prompt(workdir)]
    if config.get('auto_allow'):
        argv += ['--allowedTools', ','.join(config['auto_allow'])]
    if config.get('model'):
        argv += ['--model', config['model']]
    if config.get('effort'):
        argv += ['--effort', config['effort']]
    if not config.get('mcp'):
        argv += ['--strict-mcp-config']
    if session_id:
        argv += ['--resume', session_id]
    return argv

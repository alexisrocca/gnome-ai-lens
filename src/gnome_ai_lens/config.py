"""Identifiers, paths and the user configuration (config.json)."""

import json
import logging
import os
from pathlib import Path

from gi.repository import GLib

log = logging.getLogger(__name__)
APP_ID = 'local.arocca.GnomeAILens'
CONFIG_PATH = Path(GLib.get_user_config_dir()) / 'gnome-ai-lens' / 'config.json'
HISTORY_DIR = Path(GLib.get_user_data_dir()) / 'gnome-ai-lens' / 'history'

DEFAULT_CONFIG = {
    # Agent for new conversations: "claude" (Claude Code) or "codex" (ChatGPT via Codex).
    'provider': 'claude',
    # Claude Code model ("opus", "sonnet", "haiku" or an id); None = the user's default.
    'model': None,
    # Effort level ("low", "medium", "high", "xhigh", "max"); None = the model's default.
    'effort': None,
    # Codex model (an id such as "gpt-6.2-sol"); None = the one in the user's Codex settings.
    'codex_model': None,
    # Codex reasoning effort ("low" … "ultra"); None = the model's default.
    'codex_effort': None,
    # Tools that run without asking; everything else asks for permission in the window.
    'auto_allow': ['Read', 'Glob', 'Grep', 'WebSearch', 'WebFetch'],
    # Directory where Claude works.
    'workdir': '~',
    # False: no MCP servers (faster startup).
    'mcp': False,
    # Maximum side, in pixels, of the captures that are sent.
    'max_image_side': 2000,
    # After the first reply, the agent writes a short title for the conversation (a
    # one-shot run that uses a few tokens of the plan); False: its first message.
    'smart_titles': True,
    # Idle minutes before Claude Code is closed (resumed with --resume); 0 = never.
    'idle_minutes': 10,
    # Look of the immersive view: "frosted" (the chat in a panel that blurs what is behind
    # it, where the compositor can) or "shade" (no blur, a darker shade towards the edge).
    'immersive_style': 'frosted',
    # Opacity (%) of the frosted panel's dark background, over the blur.
    'immersive_opacity': 58,
    # Size of the window when it was last hidden (restored on the next start).
    'window_width': 500,
    'window_height': 720,
}


def load_config(path=CONFIG_PATH):
    """The user configuration on top of the defaults. Creates the file if missing."""
    config = dict(DEFAULT_CONFIG)
    try:
        config.update(json.loads(path.read_text()))
    except FileNotFoundError:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(DEFAULT_CONFIG, indent=2) + '\n')
    except (OSError, ValueError) as error:
        log.warning('could not read %s: %s', path, error)
    return config


def save_config(config, path=CONFIG_PATH):
    """Save the known configuration keys (atomically)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps({k: config.get(k) for k in DEFAULT_CONFIG}, indent=2,
                              ensure_ascii=False) + '\n')
    os.replace(tmp, path)

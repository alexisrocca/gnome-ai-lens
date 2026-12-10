"""ChatGPT through the Codex CLI (`codex app-server`), with the user's ChatGPT plan.

Codex speaks its own JSON-RPC protocol; CodexSession translates it into the
interface and the events of claude.ClaudeSession, so the rest of the app handles
both agents the same way."""

from .command import codex_bin
from .session import CodexSession

__all__ = ['CodexSession', 'codex_bin']

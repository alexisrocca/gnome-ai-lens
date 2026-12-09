"""Claude Code integration (no GTK): how to invoke it, the stream-json protocol,
the process and what is said to it (prompts, tools)."""

from .command import claude_bin
from .protocol import is_missing_session
from .session import ClaudeSession

__all__ = ['ClaudeSession', 'claude_bin', 'is_missing_session']

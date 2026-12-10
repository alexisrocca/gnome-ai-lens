"""The agents a conversation can talk to. Each conversation keeps the one it began with."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..claude import ClaudeSession, claude_bin
from ..claude.usage import EFFORT_LEVELS as CLAUDE_EFFORTS
from ..codex import CodexSession, codex_bin
from ..codex.protocol import EFFORT_LEVELS as CODEX_EFFORTS


@dataclass(frozen=True)
class Provider:
    id: str                            # stored in the configuration and the history
    name: str                          # who answers: 'Claude', 'ChatGPT'
    program: str                       # what runs: 'Claude Code', 'Codex'
    session: type[ClaudeSession]
    binary: Callable[[], str]
    efforts: tuple[str, ...]           # effort levels, from least to most thinking
    effort_key: str                    # configuration key of the chosen effort
    model_key: str                     # configuration key of the chosen model
    models: tuple[tuple[str, str], ...]  # (id, name) known ahead; Codex reports its own
    compacts: str                      # what happens when the context window fills up
    context_hint: str                  # when the context usage becomes known
    limits_hint: str                   # when the plan usage limits become known


CLAUDE = Provider(
    'claude', 'Claude', 'Claude Code', ClaudeSession, claude_bin, CLAUDE_EFFORTS, 'effort', 'model',
    (('opus', 'Opus'), ('sonnet', 'Sonnet'), ('haiku', 'Haiku')),
    compacts='Al llenarse, Claude Code resume la conversación automáticamente.',
    context_hint='Se calcula cuando Claude Code se inicia en esta conversación.',
    limits_hint='Se muestran después del primer mensaje que se envíe.')
CODEX = Provider(
    'codex', 'ChatGPT', 'Codex', CodexSession, codex_bin, CODEX_EFFORTS, 'codex_effort',
    'codex_model', (),
    compacts='Al llenarse, Codex resume la conversación automáticamente.',
    context_hint='Se calcula después de la primera respuesta en esta conversación.',
    limits_hint='Se muestran cuando Codex se inicia.')
PROVIDERS = {provider.id: provider for provider in (CLAUDE, CODEX)}
DEFAULT = CLAUDE


def provider(provider_id: str | None) -> Provider:
    """The provider with this id; unknown ids (or None) fall back to Claude."""
    return PROVIDERS.get(provider_id or '', DEFAULT)

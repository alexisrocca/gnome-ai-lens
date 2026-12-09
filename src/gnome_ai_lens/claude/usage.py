"""Context window, plan usage limits and effort, as Claude Code reports them.

Pure functions that turn Claude Code's answers into small value objects:

- get_context_usage (control response) → ContextUsage
- rate_limit_event (one per API request) → list of UsageLimit
- get_settings (control response) → the effective effort level
"""

from __future__ import annotations

from dataclasses import dataclass

# Claude Code's effort levels (`claude --effort`), from least to most thinking.
EFFORT_LEVELS = ('low', 'medium', 'high', 'xhigh', 'max')

# Usage windows shown first; any other window Claude Code reports follows them.
_WINDOW_ORDER = ('five_hour', 'seven_day')


@dataclass(frozen=True)
class ContextUsage:
    """Tokens in the context window: what the next request sends, and the limit."""

    used: int
    limit: int

    @property
    def fraction(self) -> float:
        return min(1.0, self.used / self.limit) if self.limit else 0.0


@dataclass(frozen=True)
class UsageLimit:
    """One plan usage window (e.g. five_hour or seven_day)."""

    window: str
    utilization: float | None  # 0..1, None if unknown
    resets_at: float | None    # Unix time
    status: str | None         # 'allowed', 'allowed_warning', 'rejected'…

    def current(self, now: float) -> UsageLimit:
        """The window as of now: once its reset time passes, its usage starts over."""
        if self.resets_at is not None and now >= self.resets_at:
            return UsageLimit(self.window, 0.0, None, 'allowed')
        return self


def parse_context(response: dict | None) -> ContextUsage | None:
    """From a get_context_usage response."""
    if not response:
        return None
    used, limit = response.get('totalTokens'), response.get('maxTokens')
    if not isinstance(used, int) or not isinstance(limit, int) or limit <= 0:
        return None
    return ContextUsage(used, limit)


def parse_limits(event: dict) -> list[UsageLimit]:
    """From a rate_limit_event. Recent versions report every window in unifiedWindows;
    older ones only the window the request counted against."""
    info = event.get('rate_limit_info') or {}
    windows = info.get('unifiedWindows')
    if not isinstance(windows, dict) or not windows:
        windows = {info['rateLimitType']: info} if info.get('rateLimitType') else {}
    limits = [UsageLimit(name, _fraction(data.get('utilization')), _number(data.get('resetsAt')),
                         data.get('status'))
              for name, data in windows.items() if isinstance(data, dict)]
    return sorted(limits, key=_window_rank)


def applied_effort(response: dict | None) -> str | None:
    """The effort level in effect, from a get_settings response."""
    effort = ((response or {}).get('applied') or {}).get('effort')
    return effort if isinstance(effort, str) else None


def _window_rank(limit: UsageLimit) -> tuple[int, str]:
    order = _WINDOW_ORDER.index(limit.window) if limit.window in _WINDOW_ORDER else len(_WINDOW_ORDER)
    return order, limit.window


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _fraction(value) -> float | None:
    number = _number(value)
    return None if number is None else max(0.0, min(1.0, number))

"""Short titles for conversations, written by the agent after the first reply.

Until then (or if it fails) a conversation is titled with its first message
(history.conversation_title). The title is asked to the conversation's own agent in a
separate, one-shot run with no tools and nothing saved: Claude Code with its smallest
model (`claude -p`), or Codex with low effort (`codex exec`, read-only, in an empty
directory). It costs a few tokens of the user's plan; Preferences can turn it off
(config 'smart_titles').
"""

from __future__ import annotations

import logging
import re
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from gi.repository import Gio, GLib

from ..claude import claude_bin
from ..codex import codex_bin

log = logging.getLogger(__name__)

TIMEOUT = 60          # seconds before a run is abandoned
MAX_LENGTH = 60       # characters kept of what the agent answers
CONTEXT = 1200        # characters of the message and of the reply that are sent
PROMPT = ('Escribí un título breve, de 2 a 6 palabras, para una conversación que empieza '
          'como se muestra abajo. Escribilo en el idioma del mensaje, con mayúscula solo al '
          'principio y en los nombres propios, sin comillas, sin emojis y sin punto final. '
          'Respondé solo con el título.\n\n'
          '<mensaje>\n{message}\n</mensaje>\n\n<respuesta>\n{reply}\n</respuesta>')

TitleCallback = Callable[[str], None]
Namer = Callable[[str, str, str, TitleCallback], None]


def title_prompt(message: str, reply: str) -> str:
    """What the agent is asked: the first message and the start of the reply."""
    return PROMPT.format(message=message.strip()[:CONTEXT] or '(una captura de pantalla)',
                         reply=reply.strip()[:CONTEXT])


def clean_title(text: str) -> str:
    """The title in what the agent answered: its first line, without Markdown, quotes,
    a label ('Título:') or a final period. '' if there is none."""
    line = next((line.strip() for line in text.strip().splitlines() if line.strip()), '')
    line = re.sub(r'^(?:#+\s*|[*_`]+)', '', line)
    line = re.sub(r'^t[íi]tulo\s*:\s*', '', line, flags=re.IGNORECASE)
    for _ in range(2):  # «Title». : the period, then the quotes
        line = line.strip(' *_`"\'«»“”‘’').rstrip('.').strip()
    if len(line) > MAX_LENGTH:
        line = line[:MAX_LENGTH].rsplit(' ', 1)[0].rstrip(',;:') + '…'
    return line


def claude_argv() -> list[str]:
    """One answer from the smallest model: no tools, no MCP servers, no session saved
    (and permissions as always: nothing runs without asking)."""
    return [claude_bin(), '-p', '--model', 'haiku', '--tools', '',
            '--strict-mcp-config', '--no-session-persistence',
            '--permission-mode', 'default', '--output-format', 'text']


def codex_argv(output: Path) -> list[str]:
    """One answer with low effort, read-only and saved nowhere; the answer goes to
    `output`."""
    return [codex_bin(), 'exec', '--ephemeral', '--skip-git-repo-check', '--sandbox',
            'read-only', '--color', 'never', '-c', 'model_reasoning_effort="low"',
            '--output-last-message', str(output), '-']


def suggest(provider_id: str, message: str, reply: str, callback: TitleCallback) -> None:
    """Ask the agent for a title; callback(title) on the GTK thread if one comes back.
    Failures are only logged: the conversation keeps its first message as title."""
    workdir = Path(tempfile.mkdtemp(prefix='gnome-ai-lens-title-'))
    output = workdir / 'title.txt'
    argv = codex_argv(output) if provider_id == 'codex' else claude_argv()
    try:
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDIN_PIPE
                                              | Gio.SubprocessFlags.STDOUT_PIPE
                                              | Gio.SubprocessFlags.STDERR_SILENCE)
        launcher.set_cwd(str(workdir))  # nothing of the user's to read there
        process = launcher.spawnv(argv)
    except GLib.Error as error:
        log.info('could not ask for a title: %s', error.message)
        shutil.rmtree(workdir, ignore_errors=True)
        return
    timeout = GLib.timeout_add_seconds(TIMEOUT, lambda: process.force_exit() or False)

    def finished(_process, result):
        GLib.source_remove(timeout)
        try:
            _ok, stdout, _stderr = process.communicate_utf8_finish(result)
            if provider_id == 'codex':
                stdout = output.read_text(encoding='utf-8') if output.exists() else ''
        except (GLib.Error, OSError) as error:
            log.info('no title: %s', error)
            stdout = ''
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        title = clean_title(stdout or '') if process.get_successful() else ''
        if title:
            callback(title)

    process.communicate_utf8_async(title_prompt(message, reply), None, finished)

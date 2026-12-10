"""Slash commands in the composer: '/' and a few letters list them.

A command either puts a request in the composer (the quick actions) or runs an action
of the app or the window. No GTK here, so it can be tested on its own.
"""

import re
import unicodedata
from dataclasses import dataclass

from ..claude.prompts import QUICK_ACTIONS

_QUERY = re.compile(r'/(\S*)')


@dataclass(frozen=True)
class Command:
    name: str          # what is typed after '/'
    title: str
    description: str
    prompt: str = ''   # text put in the composer...
    action: str = ''   # ...or the action that runs


def fold(text):
    """Lowercase without accents, to compare what was typed."""
    decomposed = unicodedata.normalize('NFD', text.lower())
    return ''.join(char for char in decomposed if not unicodedata.combining(char))


COMMANDS = tuple(
    Command(fold(label).split()[0], label, prompt, prompt=prompt) for label, prompt in QUICK_ACTIONS
) + (
    Command('zona', 'Marcar zona', 'Capturar una zona de la pantalla', action='app.capture'),
    Command('nueva', 'Nueva conversación', 'Empezar una conversación nueva', action='app.new'),
    Command('buscar', 'Buscar', 'Buscar en esta conversación', action='win.search'),
    Command('exportar', 'Exportar', 'Guardar la conversación en Markdown', action='win.export'),
)


def slash_query(text):
    """What follows '/' when the text is only a command being typed, else None."""
    match = _QUERY.fullmatch(text)
    return fold(match.group(1)) if match else None


def match_commands(query, commands=COMMANDS):
    """Commands for what was typed: those whose name starts with it first, then those
    that contain it in the name or the title."""
    starts = [command for command in commands if command.name.startswith(query)]
    contains = [command for command in commands if command not in starts
                and (query in command.name or query in fold(command.title))]
    return starts + contains

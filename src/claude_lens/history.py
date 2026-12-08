"""Historial de conversaciones en disco.

Cada conversación es `<dir>/<id>.json` más una carpeta `<dir>/<id>/` con sus
capturas. Los elementos (`items`) son diccionarios con `kind`:

    user        text, images: [{file, source}]
    assistant   text
    tool        name, input, output?, error?
    permission  request: {tool_name, display_name, input, description}, verdict
    error/note  text
"""

import datetime
import json
import logging
import os
import shutil
import time
import uuid
from pathlib import Path

from .prompts import QUICK_LABELS
from .tools import tool_detail

log = logging.getLogger(__name__)
FORMAT_VERSION = 1
MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']


class Conversation:
    FIELDS = ('id', 'title', 'created', 'updated', 'session_id', 'workdir', 'items')

    def __init__(self, directory, data=None):
        data = data or {}
        now = time.time()
        self.directory = Path(directory)
        self.id = data.get('id') or time.strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:6]
        self.title = data.get('title', '')
        self.created = data.get('created', now)
        self.updated = data.get('updated', now)
        self.session_id = data.get('session_id')  # sesión de Claude Code (--resume)
        self.workdir = data.get('workdir')        # carpeta donde vive esa sesión
        self.items = data.get('items', [])

    @property
    def path(self):
        return self.directory / f'{self.id}.json'

    @property
    def media_dir(self):
        return self.directory / self.id

    def add(self, item):
        self.items.append(item)
        self.save()
        return item

    def save(self, touch=True):
        """Escribir a disco (de forma atómica). Las conversaciones vacías no se guardan."""
        if not self.items:
            return
        if touch:
            self.updated = time.time()
        self.directory.mkdir(parents=True, exist_ok=True)
        data = {'version': FORMAT_VERSION, **{k: getattr(self, k) for k in self.FIELDS}}
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, ensure_ascii=False))
        os.replace(tmp, self.path)

    def save_image(self, png):
        """Guardar una captura de la conversación; devuelve el nombre de archivo."""
        self.media_dir.mkdir(parents=True, exist_ok=True)
        name = f'{uuid.uuid4().hex[:12]}.png'
        (self.media_dir / name).write_bytes(png)
        return name

    def delete(self):
        self.path.unlink(missing_ok=True)
        shutil.rmtree(self.media_dir, ignore_errors=True)

    def matches(self, query):
        """¿Aparece query (en minúsculas) en el título o en algún texto?"""
        return (not query or query in self.title.lower()
                or any(query in (item.get('text') or '').lower() for item in self.items))

    def transcript(self, upto=None, limit=30000):
        """La conversación como texto (sin imágenes), para retomarla en otra sesión."""
        lines = []
        for item in self.items[:upto]:
            kind = item.get('kind')
            if kind == 'user':
                shots = len(item.get('images') or [])
                lines.append('Usuario: ' + (f'[{shots} captura(s)] ' if shots else '')
                             + (item.get('text') or ''))
            elif kind == 'assistant':
                lines.append('Claude: ' + item['text'])
            elif kind == 'tool':
                detail = tool_detail(item['name'], item.get('input') or {}).split('\n', 1)[0]
                lines.append(f"[Claude usó {item['name']}: {detail[:200]}]")
        return '\n\n'.join(lines)[-limit:]


class History:
    """Las conversaciones guardadas en un directorio."""

    def __init__(self, directory):
        self.directory = Path(directory)

    def new(self):
        return Conversation(self.directory)

    def clear(self):
        """Borrar todas las conversaciones y sus capturas."""
        for conversation in self.load_all():
            conversation.delete()

    def load_all(self):
        """Todas, de la más reciente a la más vieja. Las que no se pueden leer se saltean."""
        conversations = []
        for path in self.directory.glob('*.json'):
            try:
                conversations.append(Conversation(self.directory, json.loads(path.read_text())))
            except (OSError, ValueError) as error:
                log.warning('no se pudo leer %s: %s', path, error)
        return sorted(conversations, key=lambda c: c.updated, reverse=True)


def conversation_title(text, attachments):
    """Título a partir del primer mensaje: el texto, la acción rápida o la app capturada."""
    source = attachments[0][1] if attachments else ''
    if text in QUICK_LABELS:
        return f'{QUICK_LABELS[text]} · {source or "captura"}'[:80]
    line = text.strip().split('\n', 1)[0] if text else ''
    if line:
        return line[:80]
    return f'Captura de {source}'[:80] if source else 'Captura de pantalla'


def when(timestamp, today=None):
    """'Hoy 19:20', 'Ayer 08:05', '3 dic' o '3 dic 2025'."""
    today = today or datetime.date.today()
    day = datetime.date.fromtimestamp(timestamp)
    hour = time.strftime('%H:%M', time.localtime(timestamp))
    days = (today - day).days
    if days == 0:
        return f'Hoy {hour}'
    if days == 1:
        return f'Ayer {hour}'
    label = f'{day.day} {MONTHS[day.month - 1]}'
    return label if day.year == today.year else f'{label} {day.year}'

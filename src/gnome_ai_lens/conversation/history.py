"""Conversation history on disk.

Each conversation is `<dir>/<id>.json` plus a `<dir>/<id>/` directory with its
captures. Items (`items`) are dictionaries with a `kind` and the `time` they were
added (epoch seconds; missing in conversations from before 0.8):

    user        text, images: [{file, source}], files: [{path, name}]
    assistant   text, model, seconds (how long the turn had taken)
    thinking    text (the agent's reasoning, as far as it shows it)
    tool        name, input, output?, error?, images: [file]
    permission  request: {tool_name, display_name, input, description}, verdict
    error/note  text
"""

import json
import logging
import os
import shutil
import time
import uuid
from pathlib import Path

from ..claude.prompts import QUICK_LABELS
from ..claude.tools import todo_items, tool_detail, tool_title

log = logging.getLogger(__name__)
FORMAT_VERSION = 1


class Conversation:
    FIELDS = ('id', 'title', 'created', 'updated', 'provider', 'session_id', 'workdir', 'items')

    def __init__(self, directory, data=None, provider='claude'):
        data = data or {}
        now = time.time()
        self.directory = Path(directory)
        self.id = data.get('id') or time.strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:6]
        self.title = data.get('title', '')
        self.created = data.get('created', now)
        self.updated = data.get('updated', now)
        self.provider = data.get('provider', provider)  # agent: 'claude' or 'codex'
        self.session_id = data.get('session_id')  # its session (Claude Code) or thread (Codex)
        self.workdir = data.get('workdir')        # directory where that session lives
        self.items = data.get('items', [])

    @property
    def path(self):
        return self.directory / f'{self.id}.json'

    @property
    def media_dir(self):
        return self.directory / self.id

    def add(self, item):
        item.setdefault('time', round(time.time()))
        self.items.append(item)
        self.save()
        return item

    def save(self, touch=True):
        """Write to disk (atomically). Empty conversations are not saved."""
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
        """Store a capture of the conversation; returns the file name."""
        self.media_dir.mkdir(parents=True, exist_ok=True)
        name = f'{uuid.uuid4().hex[:12]}.png'
        (self.media_dir / name).write_bytes(png)
        return name

    def save_media(self, data, media_type='image/png'):
        """Store an image of any type (e.g. returned by a tool); returns the file name."""
        self.media_dir.mkdir(parents=True, exist_ok=True)
        extension = {'image/jpeg': 'jpg', 'image/gif': 'gif', 'image/webp': 'webp'}.get(media_type, 'png')
        name = f'{uuid.uuid4().hex[:12]}.{extension}'
        (self.media_dir / name).write_bytes(data)
        return name

    def delete(self):
        self.path.unlink(missing_ok=True)
        shutil.rmtree(self.media_dir, ignore_errors=True)

    def matches(self, query):
        """Does query (lowercase) appear in the title or in any text?"""
        return (not query or query in self.title.lower()
                or any(query in (item.get('text') or '').lower() for item in self.items))

    def transcript(self, upto=None, limit=30000, assistant='Claude'):
        """The conversation as text (no images), to resume it in another session."""
        lines = []
        for item in self.items[:upto]:
            kind = item.get('kind')
            if kind == 'user':
                shots = len(item.get('images') or [])
                files = ''.join(f"[archivo {f['path']}] " for f in item.get('files') or [])
                lines.append('Usuario: ' + (f'[{shots} captura(s)] ' if shots else '') + files
                             + (item.get('text') or ''))
            elif kind == 'assistant':
                lines.append(f"{assistant}: {item['text']}")
            elif kind == 'tool':
                detail = tool_detail(item['name'], item.get('input') or {}).split('\n', 1)[0]
                lines.append(f"[{assistant} usó {item['name']}: {detail[:200]}]")
        return '\n\n'.join(lines)[-limit:]

    def to_markdown(self, assistant='Claude', media='.'):
        """The conversation as a Markdown document; captures are linked as
        <media>/<file> (the caller copies media_dir there)."""
        when = time.strftime('%d/%m/%Y %H:%M', time.localtime(self.created))
        parts = [f'# {self.title or "Conversación"}', f'*{assistant} · {when}*']
        for item in self.items:
            kind = item.get('kind')
            if kind == 'user':
                body = [f"![{shot.get('source') or 'Captura'}]({media}/{shot['file']})"
                        for shot in item.get('images') or []]
                body += [f"📎 `{f['path']}`" for f in item.get('files') or []]
                if item.get('text'):
                    body.append('\n'.join('> ' + line for line in item['text'].splitlines()))
                parts.append('**Usuario**\n\n' + '\n\n'.join(body))
            elif kind == 'assistant':
                parts.append(f'**{assistant}**\n\n{item["text"]}')
            elif kind == 'tool' and item['name'] == 'TodoWrite':
                marks = {'completed': '[x]', 'in_progress': '[~]', 'pending': '[ ]'}
                parts.append('\n'.join(f'- {marks[state]} {text}'
                                       for text, state in todo_items(item.get('input') or {})))
            elif kind == 'tool':
                detail = tool_detail(item['name'], item.get('input') or {}).split('\n', 1)[0]
                failed = ' (error)' if item.get('error') else ''
                parts.append(f"- *{tool_title(item['name'])}*{failed}: `{detail[:200]}`")
            elif kind in ('error', 'note'):
                parts.append(f"> **{'Error' if kind == 'error' else 'Nota'}:** {item.get('text', '')}")
        return '\n\n'.join(parts) + '\n'


class History:
    """The conversations stored in a directory."""

    def __init__(self, directory):
        self.directory = Path(directory)

    def new(self, provider='claude'):
        return Conversation(self.directory, provider=provider)

    def clear(self):
        """Delete every conversation and its captures."""
        for conversation in self.load_all():
            conversation.delete()

    def load_all(self):
        """All of them, newest first. Unreadable files are skipped."""
        conversations = []
        for path in self.directory.glob('*.json'):
            try:
                conversations.append(Conversation(self.directory, json.loads(path.read_text())))
            except (OSError, ValueError) as error:
                log.warning('could not read %s: %s', path, error)
        return sorted(conversations, key=lambda c: c.updated, reverse=True)


def conversation_title(text, attachments):
    """Title from the first message: the text, the quick action or the captured app."""
    source = attachments[0][1] if attachments else ''
    if text in QUICK_LABELS:
        return f'{QUICK_LABELS[text]} · {source or "captura"}'[:80]
    line = text.strip().split('\n', 1)[0] if text else ''
    if line:
        return line[:80]
    return f'Captura de {source}'[:80] if source else 'Captura de pantalla'

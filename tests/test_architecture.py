"""Layers must not mix: each package imports only what lies below it.

See docs/ARCHITECTURE.md. If a change needs to break this, the new piece probably
belongs somewhere else.
"""

import ast
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / 'src' / 'gnome_ai_lens'

# package -> gnome_ai_lens packages it may import
ALLOWED = {
    'claude': set(),
    'codex': {'claude'},
    'rendering': set(),
    'desktop': set(),
    'conversation': {'claude', 'codex', 'desktop'},
}
# No GTK: usable and testable without a display.
NO_GTK = {'claude', 'codex', 'conversation', 'rendering'}
GTK_MODULES = {'Gtk', 'Gdk', 'Adw'}


def imports(path):
    """(imported gnome_ai_lens packages, imported gi.repository modules)."""
    tree = ast.parse(path.read_text())
    package_depth = len(path.relative_to(PACKAGE).parts) - 1
    internal, gi = set(), set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module == 'gi.repository':
            gi.update(alias.name for alias in node.names)
        elif node.level > package_depth:  # climbs up to gnome_ai_lens: from ..x import
            internal.add((node.module or '').split('.')[0])
        elif node.module and node.module.startswith('gnome_ai_lens.'):
            internal.add(node.module.split('.')[1])
    return internal, gi


EXTENSION = PACKAGE.parent.parent / 'extension'


class ExtensionTest(unittest.TestCase):
    def test_no_gobject_subclasses(self):
        """GObject type names are global to GNOME Shell: a registered class would make
        the extension fail to load again without logging out (install.sh's live reload)."""
        for path in EXTENSION.rglob('*.js'):
            self.assertNotIn('registerClass', path.read_text(), path.name)


class LayersTest(unittest.TestCase):
    def test_packages_only_import_lower_layers(self):
        for package, allowed in ALLOWED.items():
            for path in (PACKAGE / package).rglob('*.py'):
                internal, gi = imports(path)
                extra = internal - allowed - {package, ''}
                self.assertFalse(extra, f'{path.relative_to(PACKAGE)} importa {sorted(extra)}')
                if package in NO_GTK:
                    self.assertFalse(gi & GTK_MODULES, f'{path.relative_to(PACKAGE)} usa GTK')


if __name__ == '__main__':
    unittest.main()

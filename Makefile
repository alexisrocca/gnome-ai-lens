# Instalación de sistema (paquetes):  make install PREFIX=/usr DESTDIR=$pkgdir
# Instalación de usuario:             ./install.sh
# Pruebas:                            make test   (unitarias + interfaz + extensión, headless)

PREFIX        ?= /usr/local
BINDIR        ?= $(PREFIX)/bin
LIBDIR        ?= $(PREFIX)/lib
DATADIR       ?= $(PREFIX)/share
PKGLIBDIR     ?= $(LIBDIR)/claude-lens
EXTENSIONDIR  ?= $(DATADIR)/gnome-shell/extensions
AUTOSTARTDIR  ?= /etc/xdg/autostart
DESTDIR       ?=

PYTHON  ?= python3
INSTALL ?= install

APP_ID  := local.arocca.ClaudeLens
UUID    := claude-lens@arocca.local
VERSION := $(shell sed -n "s/^__version__ = '\(.*\)'/\1/p" src/claude_lens/__init__.py)
EXT     := extension/$(UUID)

export PYTHONPATH := $(CURDIR)/src$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: all test unit ui shell lint check install uninstall dist clean

all:
	@echo "Nada que compilar. Usá 'make test', 'make install' o './install.sh'."

test: unit ui shell

unit:
	$(PYTHON) -W error::ResourceWarning -m unittest discover -s tests

ui:
	tests/run_ui_check.sh

shell:
	tests/run_shell_check.sh

# Lo que se puede revisar sin las herramientas opcionales se revisa siempre;
# ruff, shellcheck, node y desktop-file-validate se usan si están.
lint:
	$(PYTHON) -m compileall -q src tests
	glib-compile-schemas --strict --dry-run $(EXT)/schemas
	@if command -v ruff >/dev/null; then ruff check src tests; else echo "(sin ruff)"; fi
	@if command -v shellcheck >/dev/null; then shellcheck install.sh tests/*.sh; else echo "(sin shellcheck)"; fi
	@if command -v node >/dev/null; then \
	  tmp=$$(mktemp --suffix=.mjs) && cp $(EXT)/extension.js $$tmp && node --check $$tmp; rc=$$?; rm -f $$tmp; exit $$rc; \
	else echo "(sin node)"; fi
	@if command -v desktop-file-validate >/dev/null; then \
	  for f in data/*.desktop.in; do sed 's|@BINDIR@|/usr/bin|g' $$f > $${f%.in} && desktop-file-validate $${f%.in}; rc=$$?; rm -f $${f%.in}; [ $$rc = 0 ] || exit $$rc; done; \
	else echo "(sin desktop-file-validate)"; fi

check: lint test

install:
	# App: paquete de Python privado y su lanzador
	$(INSTALL) -d "$(DESTDIR)$(PKGLIBDIR)" "$(DESTDIR)$(BINDIR)"
	rm -rf "$(DESTDIR)$(PKGLIBDIR)/claude_lens"
	cp -r src/claude_lens "$(DESTDIR)$(PKGLIBDIR)/"
	find "$(DESTDIR)$(PKGLIBDIR)" -name __pycache__ -prune -exec rm -rf {} +
	chmod -R u=rwX,go=rX "$(DESTDIR)$(PKGLIBDIR)/claude_lens"
	sed 's|@PKGLIBDIR@|$(PKGLIBDIR)|g' data/claude-lens.in > "$(DESTDIR)$(BINDIR)/claude-lens"
	chmod 755 "$(DESTDIR)$(BINDIR)/claude-lens"
	# Escritorio: entrada de aplicación, arranque con la sesión e íconos
	$(INSTALL) -d "$(DESTDIR)$(DATADIR)/applications" "$(DESTDIR)$(AUTOSTARTDIR)"
	sed 's|@BINDIR@|$(BINDIR)|g' data/$(APP_ID).desktop.in > "$(DESTDIR)$(DATADIR)/applications/$(APP_ID).desktop"
	sed 's|@BINDIR@|$(BINDIR)|g' data/$(APP_ID)-autostart.desktop.in > "$(DESTDIR)$(AUTOSTARTDIR)/$(APP_ID).desktop"
	chmod 644 "$(DESTDIR)$(DATADIR)/applications/$(APP_ID).desktop" "$(DESTDIR)$(AUTOSTARTDIR)/$(APP_ID).desktop"
	$(INSTALL) -Dm644 data/icons/$(APP_ID).svg "$(DESTDIR)$(DATADIR)/icons/hicolor/scalable/apps/$(APP_ID).svg"
	$(INSTALL) -Dm644 data/icons/$(APP_ID)-symbolic.svg "$(DESTDIR)$(DATADIR)/icons/hicolor/symbolic/apps/$(APP_ID)-symbolic.svg"
	# Extensión de GNOME Shell, con su schema compilado
	rm -rf "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)"
	$(INSTALL) -Dm644 -t "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)" $(EXT)/metadata.json $(EXT)/extension.js
	$(INSTALL) -Dm644 -t "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)/icons" $(EXT)/icons/*.svg
	$(INSTALL) -Dm644 -t "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)/schemas" $(EXT)/schemas/*.gschema.xml
	glib-compile-schemas "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)/schemas"

uninstall:
	rm -rf "$(DESTDIR)$(PKGLIBDIR)" "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)"
	rm -f "$(DESTDIR)$(BINDIR)/claude-lens" \
	      "$(DESTDIR)$(DATADIR)/applications/$(APP_ID).desktop" \
	      "$(DESTDIR)$(AUTOSTARTDIR)/$(APP_ID).desktop" \
	      "$(DESTDIR)$(DATADIR)/icons/hicolor/scalable/apps/$(APP_ID).svg" \
	      "$(DESTDIR)$(DATADIR)/icons/hicolor/symbolic/apps/$(APP_ID)-symbolic.svg"

# Tarball de la versión actual (lo que sube a GitHub el tag v$(VERSION)).
dist:
	git archive --prefix=claude-lens-$(VERSION)/ -o claude-lens-$(VERSION).tar.gz HEAD

clean:
	find . -name __pycache__ -prune -exec rm -rf {} +
	rm -f claude-lens-*.tar.gz

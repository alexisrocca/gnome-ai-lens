# System install (packages):  make install PREFIX=/usr DESTDIR=$pkgdir
# User install:                ./install.sh
# Tests:                       make test   (unit + UI + extension, all headless)

PREFIX        ?= /usr/local
BINDIR        ?= $(PREFIX)/bin
LIBDIR        ?= $(PREFIX)/lib
DATADIR       ?= $(PREFIX)/share
PKGLIBDIR     ?= $(LIBDIR)/gnome-ai-lens
EXTENSIONDIR  ?= $(DATADIR)/gnome-shell/extensions
AUTOSTARTDIR  ?= /etc/xdg/autostart
DESTDIR       ?=

PYTHON  ?= python3
RUFF    ?= ruff
INSTALL ?= install

APP_ID  := local.arocca.GnomeAILens
UUID    := gnome-ai-lens@arocca.local
VERSION := $(shell sed -n "s/^__version__ = '\(.*\)'/\1/p" src/gnome_ai_lens/__init__.py)
EXT     := extension/$(UUID)

export PYTHONPATH := $(CURDIR)/src$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: all test unit ui shell lint check install uninstall dist clean

all:
	@echo "Nothing to build. Use 'make test', 'make install' or './install.sh'."

test: unit ui shell

unit:
	$(PYTHON) -W error::ResourceWarning -m unittest discover -s tests

ui:
	tests/run_ui_check.sh

shell:
	tests/run_shell_check.sh

# Checks that need no optional tools always run; ruff, shellcheck, node and
# desktop-file-validate are used when available (CI installs all of them).
lint:
	$(PYTHON) -m compileall -q src tests
	glib-compile-schemas --strict --dry-run $(EXT)/schemas
	@if command -v $(RUFF) >/dev/null; then $(RUFF) check src tests; else echo "(ruff not found)"; fi
	@if command -v shellcheck >/dev/null; then shellcheck install.sh tests/*.sh; else echo "(shellcheck not found)"; fi
	@if command -v node >/dev/null; then \
	  for f in $(EXT)/*.js; do tmp=$$(mktemp --suffix=.mjs) && cp $$f $$tmp && node --check $$tmp; rc=$$?; rm -f $$tmp; [ $$rc = 0 ] || exit $$rc; done; \
	else echo "(node not found)"; fi
	@if command -v desktop-file-validate >/dev/null; then \
	  for f in data/*.desktop.in; do sed 's|@BINDIR@|/usr/bin|g' $$f > $${f%.in} && desktop-file-validate $${f%.in}; rc=$$?; rm -f $${f%.in}; [ $$rc = 0 ] || exit $$rc; done; \
	else echo "(desktop-file-validate not found)"; fi

check: lint test

install:
	# App: private Python package and its launcher
	$(INSTALL) -d "$(DESTDIR)$(PKGLIBDIR)" "$(DESTDIR)$(BINDIR)"
	rm -rf "$(DESTDIR)$(PKGLIBDIR)/gnome_ai_lens"
	cp -r src/gnome_ai_lens "$(DESTDIR)$(PKGLIBDIR)/"
	find "$(DESTDIR)$(PKGLIBDIR)" -name __pycache__ -prune -exec rm -rf {} +
	chmod -R u=rwX,go=rX "$(DESTDIR)$(PKGLIBDIR)/gnome_ai_lens"
	sed 's|@PKGLIBDIR@|$(PKGLIBDIR)|g' data/gnome-ai-lens.in > "$(DESTDIR)$(BINDIR)/gnome-ai-lens"
	chmod 755 "$(DESTDIR)$(BINDIR)/gnome-ai-lens"
	# Desktop: application entry, session autostart and icons
	$(INSTALL) -d "$(DESTDIR)$(DATADIR)/applications" "$(DESTDIR)$(AUTOSTARTDIR)"
	sed 's|@BINDIR@|$(BINDIR)|g' data/$(APP_ID).desktop.in > "$(DESTDIR)$(DATADIR)/applications/$(APP_ID).desktop"
	sed 's|@BINDIR@|$(BINDIR)|g' data/$(APP_ID)-autostart.desktop.in > "$(DESTDIR)$(AUTOSTARTDIR)/$(APP_ID).desktop"
	chmod 644 "$(DESTDIR)$(DATADIR)/applications/$(APP_ID).desktop" "$(DESTDIR)$(AUTOSTARTDIR)/$(APP_ID).desktop"
	$(INSTALL) -Dm644 data/icons/$(APP_ID).svg "$(DESTDIR)$(DATADIR)/icons/hicolor/scalable/apps/$(APP_ID).svg"
	$(INSTALL) -Dm644 data/icons/$(APP_ID)-symbolic.svg "$(DESTDIR)$(DATADIR)/icons/hicolor/symbolic/apps/$(APP_ID)-symbolic.svg"
	# GNOME Shell extension, with its compiled schema
	rm -rf "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)"
	$(INSTALL) -Dm644 -t "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)" $(EXT)/metadata.json $(EXT)/*.js
	$(INSTALL) -Dm644 -t "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)/icons" $(EXT)/icons/*.svg
	$(INSTALL) -Dm644 -t "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)/schemas" $(EXT)/schemas/*.gschema.xml
	glib-compile-schemas "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)/schemas"

uninstall:
	rm -rf "$(DESTDIR)$(PKGLIBDIR)" "$(DESTDIR)$(EXTENSIONDIR)/$(UUID)"
	rm -f "$(DESTDIR)$(BINDIR)/gnome-ai-lens" \
	      "$(DESTDIR)$(DATADIR)/applications/$(APP_ID).desktop" \
	      "$(DESTDIR)$(AUTOSTARTDIR)/$(APP_ID).desktop" \
	      "$(DESTDIR)$(DATADIR)/icons/hicolor/scalable/apps/$(APP_ID).svg" \
	      "$(DESTDIR)$(DATADIR)/icons/hicolor/symbolic/apps/$(APP_ID)-symbolic.svg"

# Tarball of the current version (what GitHub publishes for tag v$(VERSION)).
dist:
	git archive --prefix=gnome-ai-lens-$(VERSION)/ -o gnome-ai-lens-$(VERSION).tar.gz HEAD

clean:
	find . -name __pycache__ -prune -exec rm -rf {} +
	rm -f gnome-ai-lens-*.tar.gz

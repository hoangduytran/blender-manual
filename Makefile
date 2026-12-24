# -*- mode: gnumakefile; tab-width: 4; indent-tabs-mode: t; -*-
# vim: tabstop=4

define HELP_TEXT
Custom Targets
==============

Convenience targets provided for building docs.

- setup                to install Sphinx in a virtual environment.
- html                 to build HTML documentation.
- livehtml             to auto build one language (BF_LANG) to build/<lang>/,
                       serving it on host on localhost (own dev server).
- livehtml-direct      to auto build one language to build/<lang>/ (use with 'make serve').
- build                to build all BF_LANGS to build/<lang>/ each.
- remake               to clean build/ and rebuild all BF_LANGS.
- local                modifier: disable intersphinx for this make invocation
                       (example: make remake local).
- liveall              to live-rebuild all BF_LANGS and serve them (single command).
- serve                to serve the build/ directory on localhost:8000.
- restart-server       to reload only the running liveall HTTP server.
- stop                 to stop a running 'liveall'/'serve' (server + rebuilders).
- snapshot             to print the resolved build configuration and what
                       changed since the previous build (no build).
- resources            to prepare English-first resources in the managed build root.

The default target is livehtml when sphinx-autobuild is available, otherwise html.
- epubpdf              to convert an epub file to PDF.

Translations
------------

- update_po            to update PO message catalogs.
- report_po_progress   to report translation progress and fuzzy strings.

Checking
--------

- check_structure      to check the structure of all .rst files.
- check_syntax         to check the syntax of all .rst files.
- check_spelling       to check spelling for text in RST files.

Utilities
---------

- update               to update the manual and translations repositories.
- format_py            to auto-format Python scripts.

Environment Variables
---------------------

- NO_INTERSPHINX
  When non-zero & non-empty (or with the `local` modifier) intersphinx keeps
  its cached inventories and never goes online. The extension itself stays
  loaded, so switching between online and offline builds no longer
  invalidates Sphinx's environment.

- BF_LANG
  Language code for the current build (default: en).
  Passed to Sphinx as -D language=<code> and read by conf.py.

- BF_LANGS
  Space- or comma-separated language codes to build (default: every language
  with a locale/<code>/LC_MESSAGES/blender_manual.po). Resolved once by
  tools/launcher.py: English is always first, duplicates are dropped, and a
  code without a catalogue is an error. Each language is built into
  build/<lang>/. The served language switcher lists every language on disk.

- GEN_REPEAT
  `GEN_REPEAT=1 make gettext` also writes the REPEAT list, untranslated, to
  build/gettext/repeatable.po, for a later batch translation. Off by
  default; 0 is off. Only the gettext target reads it.

- BF_CHECK_REPEATABLE / IS_PILLING_REPEATABLE / BF_SHARED_* / BUILDDIR
  Further inputs to the same resolver; see tools/common/build_config.py.
  `make snapshot` prints the resolved configuration and what changed since
  the previous build, per cache-affecting projection.

endef
# HELP_TEXT (end)

# -----------
# System Vars
OS:=$(shell uname -s)

# End System Vars
# ---------------

# Use virtual environment if it exists.
SPHINX_BIN_PATH := .venv/bin/
ifeq (,$(wildcard $(SPHINX_BIN_PATH)))
	SPHINX_BIN_PATH :=
endif

# You can set these variables from the command line, and also
# from the environment for the first two.
SPHINXBUILD     ?= $(SPHINX_BIN_PATH)sphinx-build
SPHINXAUTOBUILD ?= $(SPHINX_BIN_PATH)sphinx-autobuild
SOURCEDIR        = ./manual
BUILDDIR        ?= build

# --- Canonical build configuration ------------------------------------------
# Every build-affecting input is resolved ONCE by tools/launcher.py into
# an immutable record (tools/common/build_config.py) written to
# $(BUILDDIR)/.build_config.json. Make only forwards raw inputs:
#   BF_LANG / BF_LANGS / BUILDDIR as arguments, and any BF_* switch given on
#   the make command line (e.g. `make liveall BF_CHECK_REPEATABLE=0`) through
#   the environment, which make exports automatically.
# Language detection, English-first ordering, per-language paths, autobuild
# watch/ignore lists and ports all live in the launcher now; nothing in the
# build re-reads these variables after that point.
BF_LANG         ?= en
SPHINXOPTS      ?= -v -j auto -D language='$(BF_LANG)'
LATEXOPTS       ?= "-interaction nonstopmode"
SERVE_OPTS      ?=
LAUNCHER         = python3 tools/launcher.py
LAUNCHER_ARGS    = --build-root "$(BUILDDIR)" $(if $(BF_LANGS),--langs "$(BF_LANGS)",) $(if $(SERVE_OPTS),--serve-opts "$(SERVE_OPTS)",)

# Modifier target: `make <target> local` means "offline": intersphinx keeps
# its cached inventories and never touches the network. It is parsed before
# goals run, so it also affects goals listed before `local`, such as
# `make remake local`. Exported so the launcher sees it.
ifneq (,$(filter local,$(MAKECMDGOALS)))
NO_INTERSPHINX := 1
export NO_INTERSPHINX
endif


# -----------------------
# for echoing output only
ifeq ($(OS), Darwin)
	OPEN_CMD="open" # MACOS.
else
	OPEN_CMD="xdg-open" # Linux/FreeBSD.
endif
# end output for echoing
# ----------------------


ifneq ("$(shell which $(SPHINXAUTOBUILD) 2> /dev/null)", "")
	.DEFAULT_GOAL := livehtml
else
	.DEFAULT_GOAL := html
endif


# --------------------
# Check commands exist

.SPHINXBUILD_EXISTS:
	@if ! which $(SPHINXBUILD) > /dev/null 2>&1; then \
		echo -e >&2 \
			"The '$(SPHINXBUILD)' command was not found.\n"\
			"Make sure you have Sphinx installed, then set the SPHINXBUILD environment variable to\n"\
			"point to the full path of the '$(SPHINXBUILD)' executable.\n"\
			"Alternatively you can add the directory with the executable to your PATH.\n"\
			"If you don't have Sphinx installed, grab it from http://sphinx-doc.org)\n"; \
		false; \
	fi

# End command checking
# --------------------

setup:
	python3 -m venv .venv
	.venv/bin/python3 -m pip install pip --upgrade
	.venv/bin/python3 -m pip install -r requirements.txt --upgrade

# --- Build targets (all delegate to the launcher) ---------------------------
# One-shot HTML build of BF_LANG into $(BUILDDIR)/<lang>/.
html: .SPHINXBUILD_EXISTS
	@$(LAUNCHER) html --lang "$(BF_LANG)" $(LAUNCHER_ARGS)

# Kept as an alias: html and html-direct used to write to different places.
html-direct: html

# Live rebuild of ONE language with sphinx-autobuild's own server and browser.
# BF_LANG given on the make command line selects the language (--lang) and wins
# over BF_LANGS. Otherwise the launcher serves the one language of BF_LANGS,
# else of an environment BF_LANG, else English, and refuses several: use
# `make liveall` for those. Make's own `BF_LANG ?= en` default and a BF_LANG
# exported by your shell are not selections, so neither is passed as --lang.
LIVEHTML_LANG_ARG = $(if $(filter command line,$(origin BF_LANG)),--lang "$(BF_LANG)",)

livehtml:
	@$(LAUNCHER) livehtml $(LIVEHTML_LANG_ARG) $(LAUNCHER_ARGS)

# Same, without opening a browser (pair with `make serve` in another terminal).
livehtml-direct:
	@$(LAUNCHER) livehtml $(LIVEHTML_LANG_ARG) --no-open $(LAUNCHER_ARGS)

# Build every configured language, then the PO-based search indexes.
build: .SPHINXBUILD_EXISTS
	@$(LAUNCHER) build $(LAUNCHER_ARGS)

# Clean and rebuild every configured language.
remake:
	@$(MAKE) clean
	@$(MAKE) build

# `local` is a modifier target handled near the top of the Makefile.
local:
	@:

# Live-rebuild every configured language and serve them behind one server.
liveall:
	@$(LAUNCHER) liveall $(LAUNCHER_ARGS)

# Build any configured language that has no output yet.
ensure-lang-builds:
	@$(LAUNCHER) ensure $(LAUNCHER_ARGS)

# PO-based search index for every translated language with existing output.
search-index:
	@$(LAUNCHER) search-index $(LAUNCHER_ARGS)

# Unified server with language switching over existing output.
serve:
	@$(LAUNCHER) serve $(LAUNCHER_ARGS)

restart-server:
	@$(LAUNCHER) restart-server $(LAUNCHER_ARGS)

# Stop a running liveall/serve (server, per-language rebuilders, sphinx workers).
stop:
	@$(LAUNCHER) stop $(LAUNCHER_ARGS)

# Print the resolved configuration and what changed since the last build.
snapshot:
	@$(LAUNCHER) snapshot $(LAUNCHER_ARGS)

# BF_MANAGED_BUILD=1 enables the managed live coordinator for
# livehtml/liveall/stop. Without it, existing targets behave as before.
.PHONY: resources
resources:
	@$(LAUNCHER) resources --lang "$(BF_LANG)" $(LAUNCHER_ARGS)


# --- Translator workflow: monolithic blender_manual.pot --------------------
# GEN_REPEAT=1 also writes the untranslated REPEAT list (see HELP_TEXT).
gettext: .SPHINXBUILD_EXISTS
	$(SPHINXBUILD) -M gettext "$(SOURCEDIR)" "$(BUILDDIR)" $(SPHINXOPTS) -t legacy_gettext $(if $(filter-out 0,$(GEN_REPEAT)),-t gen_repeat) $(O)

epubpdf: .SPHINXBUILD_EXISTS
	@$(SPHINXBUILD) -M epub "$(SOURCEDIR)" "$(BUILDDIR)" $(SPHINXOPTS) $(O)
	@ebook-convert $(BUILDDIR)/epub/*.epub blender_manual.pdf \
		--pdf-default-font-size 16 \
		--pdf-mono-font-size 14 \
		--margin-left 0 \
		--margin-right 0 \
		--pdf-page-margin-left 50 \
		--pdf-page-margin-right 50 \
		--pdf-page-margin-top 50 \
		--pdf-page-margin-bottom 50 \

check_syntax:
	@python3 tools/check_source/check_syntax.py --long --title --kbd > rst_check_syntax.log
	@echo "Lines:" `cat rst_check_syntax.log | wc -l`
	@python3 tools/utils_ide/open_quickfix_in_editor.py rst_check_syntax.log
	@rm rst_check_syntax.log

check_structure:
	@python3 tools/check_source/check_images.py
	@python3 tools/check_source/check_structure.py

check_spelling:
	@python3 tools/check_source/check_spelling.py

# Extra language codes passed as make targets (e.g. make checkout_locale vi fr)
# Only active when checkout_locale is actually being built.
ifneq ($(filter checkout_locale,$(MAKECMDGOALS)),)
_CHECKOUT_EXTRA := $(filter-out checkout_locale,$(MAKECMDGOALS))
endif

checkout_locale:
	@python3 ./build_files/utils/checkout_locale.py $(_CHECKOUT_EXTRA) $(LANGUAGES)

# Silently absorb extra language codes so make doesn't error on unknown targets.
# Guard ensures this only fires during a checkout_locale invocation.
ifneq ($(filter checkout_locale,$(MAKECMDGOALS)),)
ifneq ($(_CHECKOUT_EXTRA),)
$(_CHECKOUT_EXTRA):
	@:
endif
endif

update_po:
	@python3 ./tools/translations/update_po.py

report_po_progress:
	@python3 tools/translations/report_translation_progress.py --quiet \
	         `find locale/ -maxdepth 1 -mindepth 1 -type d -not -iwholename '*.git*' -printf 'locale/%f\n' | sort`

update:
	@python3 ./build_files/utils/make_update.py

format_py:
	@autopep8 --in-place --recursive .

# ----------------------
# Help for build targets

export HELP_TEXT
help:
	@echo ""
	@echo "Sphinx"
	@echo "======"
	@echo ""
	@$(SPHINXBUILD) -M help "$(SOURCEDIR)" "$(BUILDDIR)" $(SPHINXOPTS) $(O)
	@echo ""
	@echo "$$HELP_TEXT"

.PHONY: help html html-direct livehtml livehtml-direct build remake local liveall ensure-lang-builds serve restart-server stop search-index snapshot gettext Makefile

# Catch-all target: route all unknown targets to Sphinx using the new
# "make mode" option. $(O) is meant as a shortcut for $(SPHINXOPTS).
%: Makefile .SPHINXBUILD_EXISTS
	@$(SPHINXBUILD) -M $@ "$(SOURCEDIR)" "$(BUILDDIR)" $(SPHINXOPTS) $(O)

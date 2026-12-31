.PHONY: bootstrap setup pipenv dist-clean dist-build test coverage docs docs-clean docs-autobuild isort vermin vermin-ci pylint mypy bandit pycodestyle mypy-types

export PIPENV_VENV_IN_PROJECT=1
export PIPENV_CACHE_DIR ?= $(CURDIR)/.pipenv-cache
export PIP_CACHE_DIR ?= $(CURDIR)/.pip-cache

# One known shell to write recipes against, taken from PATH since Homebrew,
# Linuxbrew and system installs put it in different places.
SHELL  := $(shell command -v bash 2>/dev/null || echo /bin/bash)

# The Sphinx project, the one place its path is spelt.
DOCS = docs

# The command prefix that puts the tools on PATH: pipenv locally, empty in CI
# (`make pylint RUN=`), so CI runs these recipes rather than restating their
# flags and the two cannot drift apart.
RUN ?= pipenv run

bootstrap: pipenv
setup: pipenv

# A local build check. Create Release publishes every release, past its test
# job, so no target here uploads, tags or pushes.
dist-clean:
	mkdir -p sdist eggs wheels
	[ -d dist ] && find dist -iname '*.egg' -exec mv {} eggs \; || true
	[ -d dist ] && find dist -iname '*.whl' -exec mv {} wheels \; || true
	[ -d dist ] && find dist -iname '*.tar.gz' -exec mv {} sdist \; || true

dist-build:
	$(RUN) python -m build

pipenv:
	pipenv install --skip-lock --dev

# Plain unittest, as every CI leg runs the suite.
test:
	$(RUN) python -m unittest discover -s tests -t . -v

coverage:
	$(RUN) coverage run -m unittest discover -s tests -t .
	$(RUN) coverage report

docs:
	$(RUN) $(MAKE) -C $(DOCS) html

docs-clean:
	$(RUN) $(MAKE) -C $(DOCS) clean

docs-autobuild:
	SPHINXOPTS="--watch ../lorem" $(RUN) $(MAKE) -C $(DOCS) livehtml

# isort reads its settings from [tool.isort] in pyproject.toml, so an editor's
# isort agrees with this target.
isort:
	$(RUN) isort lorem util/*.py

# Flag sets are variables so that `vermin` and `vermin-ci` share one; vermin.ini
# sets the rest.
VERMIN_FLAGS = --eval-annotations -vv
# What every test leg imports from tests/, as tests/_tiers.py lists it: the ALL
# tier's modules and what they load (#172). The LATEST tier runs on `latest`
# alone, so it may use newer syntax. Any python3 runs the list, which keeps to 3.11.
VERMIN_TESTS = $(or $(shell python3 tests/_tiers.py),$(error tests/_tiers.py listed no file))
# `--py-version` is the `requires-python` floor: pylint otherwise assumes the
# Python it runs on.
PYLINT_FLAGS = --load-plugins=pylint.extensions.check_elif,pylint.extensions.docstyle,pylint.extensions.overlapping_exceptions --disable=all --enable=F,E,W,R,basic,classes,format,imports,refactoring,else_if_used,docstyle,use-implicit-booleaness-not-comparison-to-string,overlapping-except --disable=blacklisted-name,invalid-name,missing-class-docstring,missing-function-docstring,missing-module-docstring,design,too-many-lines,too-many-nested-blocks,broad-except,singleton-comparison,ungrouped-imports --max-line-length=120 --init-import=yes --py-version=3.11
MYPY_FLAGS = --follow-imports=silent --ignore-missing-imports --show-column-numbers --show-error-codes
BANDIT_FLAGS = -r
PYCODESTYLE_FLAGS = --max-line-length=120

vermin:
	mkdir -p temp
	$(RUN) vermin $(VERMIN_FLAGS) lorem $(VERMIN_TESTS) > temp/vermin.txt
	command -v code >/dev/null && code temp/vermin.txt || cat temp/vermin.txt

# What CI runs: the report goes to stdout and vermin's exit status propagates,
# where `vermin` stops at the redirect with the report unread.
vermin-ci:
	$(RUN) vermin $(VERMIN_FLAGS) lorem $(VERMIN_TESTS)

pylint:
	$(RUN) pylint $(PYLINT_FLAGS) lorem

mypy:
	$(RUN) mypy $(MYPY_FLAGS) lorem

bandit:
	$(RUN) bandit $(BANDIT_FLAGS) lorem

pycodestyle:
	$(RUN) pycodestyle $(PYCODESTYLE_FLAGS) lorem

mypy-types:
	$(RUN) mypy --install-types

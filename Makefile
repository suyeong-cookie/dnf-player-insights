PY := .venv/bin/python

.PHONY: venv test
venv:
	uv venv -q .venv --python 3.11
	uv pip install -q --python .venv/bin/python -e '.[dev]'

test:
	.venv/bin/pytest -q

.PHONY: all
all:
	$(PY) -m dnfi run

.PHONY: site
site:
	$(PY) -m dnfi run --stages site

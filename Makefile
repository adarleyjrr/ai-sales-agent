PATHS := src tests evals integration
RUN := uv run --no-project --python 3.12
LOCK := requirements/locked.txt
COMPILE := uv pip compile --python-version 3.12 --universal requirements/runtime.txt requirements/dev.txt

.PHONY: setup format check eval

setup:
	@test -x .venv/bin/python && .venv/bin/python -c 'import sys; assert sys.version_info[:2] == (3,12)' || uv venv --python 3.12
	@tmp=$$(mktemp); trap 'rm -f "$$tmp"' EXIT; cp $(LOCK) "$$tmp"; \
	$(COMPILE) -q --no-header -o "$$tmp" && diff -u $(LOCK) "$$tmp"
	uv pip sync requirements/locked.txt

format:
	$(RUN) ruff check --fix $(PATHS)
	$(RUN) ruff format $(PATHS)

check:
	$(RUN) ruff check $(PATHS)
	$(RUN) ruff format --check $(PATHS)
	$(RUN) basedpyright --pythonpath .venv/bin/python $(PATHS)
	$(RUN) python -m pytest tests

eval:
	$(RUN) --env-file .env python -m pytest -s -o addopts= evals

PATHS := src tests evals integration
RUN := uv run --no-project --python 3.12
LOCK := requirements/locked.txt
COMPILE := uv pip compile --python-version 3.12 --universal requirements/runtime.txt requirements/dev.txt

.PHONY: setup format check integration eval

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

# Tunnel to the test database for the duration of the run. Reuse one that is already open.
integration:
	@$(RUN) --env-file .env sh -c ' \
	is_open() { nc -z -w 1 127.0.0.1 55432 2>/dev/null; }; \
	if ! is_open; then \
		ssh -N -o BatchMode=yes -o ConnectTimeout=10 -o ExitOnForwardFailure=yes \
			-L 127.0.0.1:55432:127.0.0.1:54522 "$${INTAKE_SSH_HOST:?set it in .env}" & \
		tunnel=$$!; trap "kill $$tunnel 2>/dev/null" EXIT; \
		until is_open; do kill -0 $$tunnel 2>/dev/null || exit 1; sleep 1; done; \
	fi; \
	python -m pytest -o addopts= integration'

eval:
	$(RUN) --env-file .env python -m pytest -s -o addopts= evals

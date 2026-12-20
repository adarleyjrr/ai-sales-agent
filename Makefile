PYTHON ?= python3.12
VENV ?= .venv
BIN := $(VENV)/bin
PATHS := src tests evals

.PHONY: setup format check eval

setup:
	@test -x "$(BIN)/python" || $(PYTHON) -m venv "$(VENV)"
	$(BIN)/python -m pip install -r requirements/runtime.txt -r requirements/dev.txt

format:
	$(BIN)/ruff check --fix $(PATHS)
	$(BIN)/ruff format $(PATHS)

check:
	$(BIN)/ruff check $(PATHS)
	$(BIN)/ruff format --check $(PATHS)
	$(BIN)/basedpyright --pythonpath $(BIN)/python $(PATHS)
	$(BIN)/python -m pytest tests

eval:
	$(BIN)/python -m pytest -o addopts= evals

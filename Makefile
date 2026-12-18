.DEFAULT_GOAL := dev

.PHONY: setup dev

setup:
	uv sync --locked --extra runtime --group demo --group test
	npm --prefix frontend ci

dev:
	uv run --no-sync python scripts/dev.py

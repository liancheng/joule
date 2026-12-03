#!/bin/sh

uv tool run --offline ruff check --fix src/ tests/
uv tool run --offline ruff format

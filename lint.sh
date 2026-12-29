#!/bin/sh

uv tool run --offline ruff check --fix src/ tests/ itests/
uv tool run --offline ruff format --check
uv tool run --offline ty check src/ tests itests/

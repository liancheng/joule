#!/bin/sh

uv tool run --offline ruff check --fix src/ tests/ itests/
uv tool run --offline ruff format
uv tool run --offline ty check

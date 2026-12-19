# Stable local API: watch only src/ so data/scripts edits don't bounce the worker.
Set-Location $PSScriptRoot\..
uv sync
uv run uvicorn offerpilot.main:app --reload --reload-dir src --host 127.0.0.1 --port 8011

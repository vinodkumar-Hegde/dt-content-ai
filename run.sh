#!/bin/sh
# Start the brain. Open the printed URL in a browser.
cd "$(dirname "$0")" || exit 1
if ! curl -s -m 3 http://localhost:11434/api/version >/dev/null; then
  echo "Ollama is not running. Start it first:  ollama serve"; exit 1
fi
exec uv run python -m brain.server

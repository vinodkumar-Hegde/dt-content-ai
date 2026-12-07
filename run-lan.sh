#!/bin/sh
# Keep ./run.sh on localhost; expose only the authenticated HTTPS gateway.
set -eu
cd "$(dirname "$0")"
lan_env_file=${BRAIN_LAN_ENV_FILE:-.env.lan}
case "$lan_env_file" in
  /*) ;;
  *) lan_env_file="$(pwd)/$lan_env_file" ;;
esac
if [ -f "$lan_env_file" ]; then
  set -a
  . "$lan_env_file"
  set +a
fi
exec uv run --frozen python -m brain.lan "$@"

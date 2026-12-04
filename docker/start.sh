#!/bin/sh
set -eu
umask 077
cp /app/docker/codex.toml "$CODEX_HOME/config.toml"
exec "$@"

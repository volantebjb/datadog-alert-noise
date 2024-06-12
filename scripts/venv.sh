#!/usr/bin/env bash
# Runs a tool from the project's .venv, on Windows, macOS or Linux.
# Usage: scripts/venv.sh <tool> <arguments>
set -euo pipefail

dir=.venv/bin
[ -d .venv/Scripts ] && dir=.venv/Scripts
tool=$1
shift
exec "$dir/$tool" "$@"

#!/usr/bin/env bash
# The first line of a commit message must look like "feat: text" (Conventional Commits)
set -euo pipefail
head -n 1 "$1" | grep -qE '^(feat|fix|docs|test|refactor|perf|build|chore)(\([a-z0-9-]+\))?!?: .+' ||
  { echo "Start the commit message with a type, for example: feat: add a filter" >&2; exit 1; }

#!/usr/bin/env bash
# Runs lefthook at one exact version, not the one on the PATH. The first run downloads the
# program from GitHub, checks its SHA-256, and keeps it in a cache folder.
# Usage: scripts/lefthook.sh <lefthook arguments>
set -euo pipefail

VERSION=1.6.18
base="https://github.com/evilmartians/lefthook/releases/download/v$VERSION"
exe=lefthook

case "$(uname -s)-$(uname -m)" in
  MINGW*-x86_64 | MSYS*-x86_64 | CYGWIN*-x86_64)
    file="lefthook_1.6.18_Windows_x86_64.exe"
    sum=cb5f29f1856ba80ea37c2b005a5de76b688ab4bd64e27b8acb3aeb1e0746b968
    exe=lefthook.exe
    ;;
  Linux-x86_64)
    file="lefthook_1.6.18_Linux_x86_64"
    sum=c575a3794228c9fe4c6bda589c87ae870ad087cb82fcaf3b5d5edf4a312757d1
    ;;
  Darwin-arm64)
    file="lefthook_1.6.18_MacOS_arm64"
    sum=d193c72220944823bb8a3ef4e4bb951b17624f558c03f74e8afce989a6ee22b7
    ;;
  Darwin-x86_64)
    file="lefthook_1.6.18_MacOS_x86_64"
    sum=0ef64e880a466eef07204b45e322a42833ff020fd526344ec28e4c6f02fab423
    ;;
  *)
    echo "lefthook.sh: no pinned lefthook $VERSION build for $(uname -s) $(uname -m)" >&2
    exit 1
    ;;
esac

dir="${XDG_CACHE_HOME:-$HOME/.cache}/lefthook-$VERSION"
bin="$dir/$exe"
if [ ! -x "$bin" ]; then
  mkdir -p "$dir"
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  curl -sfL -o "$tmp/$file" "$base/$file"
  echo "$sum  $tmp/$file" | sha256sum -c - >/dev/null
  mv "$tmp/$file" "$bin"
  chmod +x "$bin"
fi
exec "$bin" "$@"

#!/usr/bin/env bash
# Runs lefthook at one exact version, not the one on the PATH. The first run downloads the
# program from GitHub, checks its SHA-256, and keeps it in a cache folder.
# Usage: scripts/lefthook.sh <lefthook arguments>
set -euo pipefail

VERSION=1.6.14
base="https://github.com/evilmartians/lefthook/releases/download/v$VERSION"
exe=lefthook

case "$(uname -s)-$(uname -m)" in
  MINGW*-x86_64 | MSYS*-x86_64 | CYGWIN*-x86_64)
    file="lefthook_1.6.14_Windows_x86_64.exe"
    sum=90568312407402049dfa98e49aed2efa37e16219541206b8cd5c69d6c07906da
    exe=lefthook.exe
    ;;
  Linux-x86_64)
    file="lefthook_1.6.14_Linux_x86_64"
    sum=ab75f2ffe07becdac6f9cf640eb9c5191c96e9625cbb0b00f41c88f80b2bd054
    ;;
  Darwin-arm64)
    file="lefthook_1.6.14_MacOS_arm64"
    sum=d35c51263606ee1ec6da4157b1f0b67ae10d8b2caa8770e78efcc121a5ae9af4
    ;;
  Darwin-x86_64)
    file="lefthook_1.6.14_MacOS_x86_64"
    sum=583d3f6e76aadd08975ed3b69db54f3f7e49e9885c9828f07ccbd1370f6b68c8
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

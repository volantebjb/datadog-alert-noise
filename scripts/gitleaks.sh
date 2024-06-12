#!/usr/bin/env bash
# Runs gitleaks at one exact version, not the one on the PATH. The first run downloads the
# release archive from GitHub, checks its SHA-256, and keeps the binary in a cache folder.
# Usage: scripts/gitleaks.sh <gitleaks arguments>
set -euo pipefail

VERSION=8.18.3
base="https://github.com/gitleaks/gitleaks/releases/download/v$VERSION"

case "$(uname -s)-$(uname -m)" in
  MINGW*-x86_64 | MSYS*-x86_64 | CYGWIN*-x86_64)
    file="gitleaks_${VERSION}_windows_x64.zip"
    sum=b7d7b0d5df1f7629361b63a4b9e8d112ca0f5bad0968be9ddf32c55186add254
    exe=gitleaks.exe
    ;;
  Linux-x86_64)
    file="gitleaks_${VERSION}_linux_x64.tar.gz"
    sum=1a1d875769ff0fedd6fb3a21eb5f9b933ff7a6b68b56e5d564236e31189391ad
    exe=gitleaks
    ;;
  Darwin-arm64)
    file="gitleaks_${VERSION}_darwin_arm64.tar.gz"
    sum=9f0a6d9547f5a0d4e05769b99cd49c39efc63341ed4eb61c9af589799ed65dfb
    exe=gitleaks
    ;;
  Darwin-x86_64)
    file="gitleaks_${VERSION}_darwin_x64.tar.gz"
    sum=8a3b771800d9c3c704cb66a97539e28d1b31ec6d5aa8841e236c67dea088ff3c
    exe=gitleaks
    ;;
  *)
    echo "gitleaks.sh: no pinned gitleaks $VERSION build for $(uname -s) $(uname -m)" >&2
    exit 1
    ;;
esac

dir="${XDG_CACHE_HOME:-$HOME/.cache}/gitleaks-$VERSION"
bin="$dir/$exe"
if [ ! -x "$bin" ]; then
  mkdir -p "$dir"
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  curl -sfL -o "$tmp/$file" "$base/$file"
  echo "$sum  $tmp/$file" | sha256sum -c - >/dev/null
  case "$file" in
    *.zip) unzip -q -o "$tmp/$file" "$exe" -d "$dir" ;;
    *) tar -xzf "$tmp/$file" -C "$dir" "$exe" ;;
  esac
  chmod +x "$bin"
fi
exec "$bin" "$@"

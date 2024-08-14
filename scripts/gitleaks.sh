#!/usr/bin/env bash
# Runs gitleaks at one exact version, not the one on the PATH. The first run downloads the
# release archive from GitHub, checks its SHA-256, and keeps the binary in a cache folder.
# Usage: scripts/gitleaks.sh <gitleaks arguments>
set -euo pipefail

VERSION=8.18.4
base="https://github.com/gitleaks/gitleaks/releases/download/v$VERSION"

case "$(uname -s)-$(uname -m)" in
  MINGW*-x86_64 | MSYS*-x86_64 | CYGWIN*-x86_64)
    file="gitleaks_${VERSION}_windows_x64.zip"
    sum=9ba442ca7dda19885a2e569f43a127289feeb2b5fb0dfa251dafd277f4a0ba91
    exe=gitleaks.exe
    ;;
  Linux-x86_64)
    file="gitleaks_${VERSION}_linux_x64.tar.gz"
    sum=ba6dbb656933921c775ee5a2d1c13a91046e7952e9d919f9bac4cec61d628e7d
    exe=gitleaks
    ;;
  Darwin-arm64)
    file="gitleaks_${VERSION}_darwin_arm64.tar.gz"
    sum=a480d8593acd8215b22402cf0f3f88b01dcd3610c63b5391db640f7767e62104
    exe=gitleaks
    ;;
  Darwin-x86_64)
    file="gitleaks_${VERSION}_darwin_x64.tar.gz"
    sum=1a69e5666b13cd374889cbcb1939ed1573b63b551251283d5d2329a53cf58e2f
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

#!/usr/bin/env bash
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
scratch=$(mktemp -d /tmp/masiha-clean-room.XXXXXX)
trap 'rm -rf -- "$scratch"' EXIT
cc -O2 "$root/tests/network-isolation.c" -o "$scratch/network-isolation"
export TMPDIR="$scratch" XDG_RUNTIME_DIR="$scratch" PYTHONDONTWRITEBYTECODE=1 MASIHA_NATIVE_SOURCE="$root"
export STAGING_DENY_PORTS=$(awk '$4=="0A"{print $2}' /proc/net/tcp /proc/net/tcp6 | cut -d: -f2 | sort -u | python3 -c 'import sys; print(*(int(x,16) for x in sys.stdin))')
cd "$root"
"$scratch/network-isolation" "$@"

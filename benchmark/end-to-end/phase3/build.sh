#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
out="$repo/benchmark/.local/phase3"
mkdir -p "$out"
base=481b44a887d966f9bbe6c9b965c8f1fb3144a9a3
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git -C "$repo" archive "$base" | tar -x -C "$tmp"
cp "$here/profile.go" "$tmp/phase3_driver.go"
for variant in baseline buffers transport combined; do
    if [[ $variant == baseline ]]; then
        git -C "$repo" show "$base:internal/proxy/proxy.go" > "$tmp/internal/proxy/proxy.go"
    else
        cp "$repo/internal/proxy/proxy.go" "$tmp/internal/proxy/proxy.go"
    fi
    if [[ $variant == buffers ]]; then
        sed -i '/Transport: *upstreamTransport,/d' "$tmp/internal/proxy/proxy.go"
    elif [[ $variant == transport ]]; then
        sed -i '/BufferPool: *\&responseBuffers,/d' "$tmp/internal/proxy/proxy.go"
    fi
    (cd "$tmp"; go build -o "$out/$variant" phase3_driver.go)
done

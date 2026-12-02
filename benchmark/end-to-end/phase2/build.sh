#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
out="$root/benchmark/.local/phase2"
mkdir -p "$out"
git -C "$root" archive 481b44a887d966f9bbe6c9b965c8f1fb3144a9a3 | tar -x -C "$out"
cd "$out"
cp "$here/driver.go" benchmark_driver.go
go build -o "$out/goproxy" main.go
go build -o "$out/http-driver" benchmark_driver.go

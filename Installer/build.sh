#!/usr/bin/env bash
# Builds dist/PlatformBuilder-linux.tar.gz (extract and run installer/install.sh).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist
tar --exclude=venv --exclude=.venv --exclude=.git --exclude=.idea --exclude=__pycache__ --exclude=node_modules \
    --exclude=dist --exclude=PlatformBuilder.wiki --exclude=.github --exclude=src/generated --exclude=tmp --transform 's,^\./,PlatformBuilder/,' \
    -czf dist/PlatformBuilder-linux.tar.gz .
echo "Created dist/PlatformBuilder-linux.tar.gz"

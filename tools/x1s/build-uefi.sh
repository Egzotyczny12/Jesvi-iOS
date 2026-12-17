#!/bin/bash
# Build a probe-free production Mu-x1s at the pinned upstream revision.
set -euo pipefail
cd "$(dirname "$0")/../.."
exec python3 tools/x1s/build_uefi.py "$@"

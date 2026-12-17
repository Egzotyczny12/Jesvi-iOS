#!/bin/bash
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
MU_SRC=${1:?usage: tools/x1s/build-diagnostic-uefi.sh /path/to/Mu-Silicium}
PIN=08427148f2f344615b0106922aefdfaea6f1269c
BOOT_DTBH="$REPO_ROOT/inputs/x1s/boot-dtb.img"
OVERLAY="$REPO_ROOT/devices/exynos990/x1s/uefi"
BOOT_MANAGER="$MU_SRC/Silicon/Silicium/SiliciumPkg/Library/BootManagerLib"

die() { echo "build-diagnostic-uefi.sh: $*" >&2; exit 1; }
[ -d "$MU_SRC" ] || die "missing Mu-Silicium source tree: $MU_SRC"
[ -s "$BOOT_DTBH" ] || die "missing stock x1s DTBH: $BOOT_DTBH"
[ "$(git -C "$MU_SRC" rev-parse HEAD)" = "$PIN" ] || die "Mu-Silicium must be checked out at $PIN"

python3 - "$BOOT_DTBH" <<'PY'
from pathlib import Path
import struct, sys
d = Path(sys.argv[1]).read_bytes()
if len(d) < 64 or d[:4] != bytes.fromhex('d7b7ab1e'):
    raise SystemExit('stock x1s DTBH has no Samsung d7b7ab1e header')
words = struct.unpack_from('>8I', d, 0)
total, entry_size, count, entries_off = words[1], words[3], words[4], words[5]
if total != len(d) or count != 1 or entry_size < 32 or entries_off + entry_size > total:
    raise SystemExit('stock x1s DTBH table bounds are unexpected')
size, off = struct.unpack_from('>II', d, entries_off)
if off + size > total or d[off:off+4] != bytes.fromhex('d00dfeed'):
    raise SystemExit('stock x1s DTBH does not contain a complete raw FDT')
PY

cp "$BOOT_DTBH" "$MU_SRC/Resources/DTBs/x1s.dtb"
cp "$OVERLAY/X1SMemoryProbe.c" "$BOOT_MANAGER/"
cp "$OVERLAY/X1SMemoryProbe.h" "$BOOT_MANAGER/"

if git -C "$MU_SRC" apply --reverse --check "$OVERLAY/x1s-probe.patch" >/dev/null 2>&1; then
  : # already patched; keep repeated builds idempotent
else
  git -C "$MU_SRC" apply --check "$OVERLAY/x1s-probe.patch"
  git -C "$MU_SRC" apply "$OVERLAY/x1s-probe.patch"
fi

if [ -f "$MU_SRC/.venv/bin/activate" ]; then
  # shellcheck disable=SC1091
  source "$MU_SRC/.venv/bin/activate"
fi
cd "$MU_SRC"
python3 build_uefi.py -d x1s -r RELEASE

image="$MU_SRC/Mu-x1s.img"
[ -s "$image" ] || die "build succeeded without Mu-x1s.img"
mkdir -p "$REPO_ROOT/out/x1s"
cp "$image" "$REPO_ROOT/out/x1s/Mu-x1s-diagnostic.img"
sha256sum "$REPO_ROOT/out/x1s/Mu-x1s-diagnostic.img" > "$REPO_ROOT/out/x1s/Mu-x1s-diagnostic.img.sha256"
printf 'Mu-Silicium commit: %s\nStock DTBH SHA-256: %s\nDiagnostic image SHA-256: %s\n' \
  "$PIN" "$(sha256sum "$BOOT_DTBH" | cut -d' ' -f1)" \
  "$(sha256sum "$REPO_ROOT/out/x1s/Mu-x1s-diagnostic.img" | cut -d' ' -f1)" \
  > "$REPO_ROOT/out/x1s/build-diagnostic.txt"

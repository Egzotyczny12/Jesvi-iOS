#!/bin/bash
# Build a profile-isolated XNU 8796 kernel for iPadOS 18.0 on x1s.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"

[ "${IOS_PROFILE:-}" = 22A3354-ipad7 ] || {
	echo 'build-kernel.sh: set IOS_PROFILE=22A3354-ipad7 explicitly' >&2
	exit 2
}
[[ $(uname -s) == Darwin && $(uname -m) == x86_64 ]] || {
	echo 'build-kernel.sh: this experimental profile is qualified only for macos-15-intel' >&2
	exit 2
}
jobs=${JOBS:-4}
case "$jobs" in ''|*[!0-9]*) echo 'JOBS must be numeric' >&2; exit 2 ;; esac
[ "$jobs" -ge 1 ] && [ "$jobs" -le 64 ] || { echo 'JOBS must be 1..64' >&2; exit 2; }

profile_hash=$(python3 - <<'PYTHON'
import hashlib
from pathlib import Path
paths = (
    'ios18/x1s/22A3354-ipad7.json',
    'ios18/x1s/xnu/shared-region-ipad7.patch',
    'xnu/redwood.patch',
    'xnu/apply.sh',
    'xnu/xnu-build.sh',
    'xnu-deps/setup.sh',
)
h = hashlib.sha256()
for name in paths:
    p = Path(name)
    h.update(name.encode() + b'\0' + hashlib.sha256(p.read_bytes()).digest())
print(h.hexdigest())
PYTHON
)
xnu_src="$ROOT/.cache/ios18-x1s-ipad7/xnu-8796.121.2-$profile_hash"
marker="$xnu_src/.ios18-x1s-ipad7-profile"
patch="$ROOT/ios18/x1s/xnu/shared-region-ipad7.patch"
patch_hash=$(shasum -a 256 "$patch" | awk '{print $1}')

if [ ! -d "$xnu_src" ]; then
	bash xnu/apply.sh "$xnu_src"
	git -C "$xnu_src" apply --check --unidiff-zero "$patch"
	git -C "$xnu_src" apply --unidiff-zero "$patch"
	printf 'profile=22A3354-ipad7\npatch_sha256=%s\n' "$patch_hash" > "$marker"
else
	[ -f "$marker" ] && grep -Fxq 'profile=22A3354-ipad7' "$marker" &&
		grep -Fxq "patch_sha256=$patch_hash" "$marker" || {
		echo 'existing XNU cache has no matching iPad7 profile marker; refusing to reuse it' >&2
		exit 1
	}
fi
grep -Fq '#if defined(JESVI_IOS18_IPAD7)' "$xnu_src/osfmk/mach/shared_region.h" || {
	echo 'profile patch is missing from the isolated XNU source' >&2
	exit 1
}

export XNU_SRC="$xnu_src" IOS_PROFILE=22A3354-ipad7 GIC_V2=1 JOBS="$jobs"
mkdir -p "$ROOT/out/experimental"
bash xnu-deps/setup.sh --stage1
bash xnu-deps/setup.sh --stage2
bash xnu/xnu-build.sh -j"$jobs" -k build > "$ROOT/out/experimental/x1s-ipad7-22A3354-build.log" 2>&1 || {
	tail -80 "$ROOT/out/experimental/x1s-ipad7-22A3354-build.log" >&2
	exit 1
}

kernel="$xnu_src/BUILD/obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837"
[ -s "$kernel" ] || { echo 'profile build produced no kernel' >&2; exit 1; }
out="$ROOT/out/experimental/x1s-ipad7-22A3354"
mkdir -p "$out"
cp "$kernel" "$out/mach.x1s-ipad7-22A3354"
/usr/bin/xcrun strip -x "$out/mach.x1s-ipad7-22A3354"
test "$(wc -c < "$out/mach.x1s-ipad7-22A3354")" -le 16777216
python3 - "$out" "$profile_hash" "$patch_hash" <<'PYTHON'
import hashlib, json, sys
from pathlib import Path
out = Path(sys.argv[1])
kernel = out / 'mach.x1s-ipad7-22A3354'
manifest = {
    'profile': '22A3354-ipad7', 'device': 'x1s', 'xnu_base': '8796.121.2',
    'kernel_kind': 'experimental-kernel-only', 'kernel_sha256': hashlib.sha256(kernel.read_bytes()).hexdigest(),
    'kernel_size': kernel.stat().st_size, 'profile_source_sha256': sys.argv[2],
    'profile_patch_sha256': sys.argv[3], 'prebuilt_fallback': False,
}
(out / 'build.json').write_text(json.dumps(manifest, indent=2) + '\n')
(out / 'SHA256SUMS').write_text(f"{manifest['kernel_sha256']}  {kernel.name}\n")
PYTHON
echo "Built isolated iPadOS 18 kernel: $out/mach.x1s-ipad7-22A3354"

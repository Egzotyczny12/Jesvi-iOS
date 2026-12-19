#!/bin/bash
# Build the XNU loader as a freestanding AArch64 UEFI application.
set -e
cd "$(dirname "$0")"

# On macOS the system clang cannot target a PE/COFF AArch64 image. Use the hosted
# MacPorts LLVM toolchain when provided, otherwise Homebrew LLVM plus its lld formula.
CC=${CC:-}
LD=${LD:-}
if [ "$(uname -s)" = Darwin ]; then
	if [ -n "${HACKIOS_LLVM_BIN:-}" ] && [ -x "$HACKIOS_LLVM_BIN/clang" ] && [ -x "$HACKIOS_LLVM_BIN/lld-link" ]; then
		[ -n "$CC" ] || CC="$HACKIOS_LLVM_BIN/clang"
		[ -n "$LD" ] || LD="$HACKIOS_LLVM_BIN/lld-link"
	elif command -v brew >/dev/null 2>&1; then
		LLVM=$(brew --prefix llvm 2>/dev/null || true)
		if [ -z "$CC" ] && [ -x "$LLVM/bin/clang" ]; then
			CC="$LLVM/bin/clang"
		fi
		if [ -z "$LD" ]; then
			if [ -x "$(brew --prefix lld 2>/dev/null)/bin/lld-link" ]; then
				LD="$(brew --prefix lld)/bin/lld-link"
			else
				LD=lld-link
			fi
		fi
	fi
fi
CC=${CC:-clang}
LD=${LD:-lld-link}
if [ -n "${CELLULAR_PCIE_ACCESS_PREFLIGHT:-}" ] && [ -z "${CELLULAR_PCIE_ACCESS_RETEST:-}" ]; then
	echo 'PCIe access result inconclusive after reported battery loss; explicit checkpointed retest build required' >&2
	exit 1
fi
if [ -n "${CELLULAR_PCIE_ACCESS_PREFLIGHT:-}" ] && [ -z "${CELLULAR_PCIE_MAP_PREFLIGHT:-}" ]; then
	echo 'CELLULAR_PCIE_ACCESS_PREFLIGHT requires the isolated PCIe mapping preflight' >&2
	exit 1
fi
if [ -n "${CELLULAR_PCIE_MAP_PREFLIGHT:-}" ] && { [ -z "${CELLULAR_MMIO_PREFLIGHT:-}" ] || [ -z "${CELLULAR_PREFLIGHT_ONLY:-}" ] || [ -z "${CELLULAR_RESERVE_CP:-}" ] || [ -n "${CELLULAR_CP_BOOT_PREFLIGHT:-}" ]; }; then
	echo 'CELLULAR_PCIE_MAP_PREFLIGHT requires MMIO + fallback + reservations, and excludes powered CP BOOT' >&2
	exit 1
fi
if [ -n "${CELLULAR_PCIE_MAP_PREFLIGHT:-}" ]; then
	PCIE_MAP_DEFINE=-DCELLULAR_PCIE_MAP_PREFLIGHT=1
else
	PCIE_MAP_DEFINE=
fi
if [ -n "${CELLULAR_PCIE_ACCESS_PREFLIGHT:-}" ]; then
	PCIE_MAP_DEFINE="$PCIE_MAP_DEFINE -DCELLULAR_PCIE_ACCESS_PREFLIGHT=1"
fi
if [ -n "${X1S_CP_LAYOUT:-}" ]; then
	[ "$X1S_CP_LAYOUT" = 1 ] || { echo 'X1S_CP_LAYOUT must be 1 when set' >&2; exit 1; }
	X1S_CP_DEFINE=-DX1S_CP_LAYOUT=1
else
	X1S_CP_DEFINE=
fi
if [ -n "${X1S_DEVICE:-}" ]; then
	[ "$X1S_DEVICE" = 1 ] || { echo 'X1S_DEVICE must be 1 when set' >&2; exit 1; }
	X1S_DEVICE_DEFINE=-DXNULOADER_X1S=1
	X1S_CP_DEFINE=-DX1S_CP_LAYOUT=1
	CELLULAR_RESERVE_CP=1
	GIC_V2=1
else
	X1S_DEVICE_DEFINE=
fi
IOS18_PROFILE_DEFINE=
IOS18_LOADER_OUT=
case "${IOS_PROFILE:-20F66}" in
20F66) ;;
22A3354-ipad7)
	[ "${X1S_DEVICE:-}" = 1 ] || { echo 'IOS_PROFILE=22A3354-ipad7 requires X1S_DEVICE=1 to retain the Exynos 990 loader profile' >&2; exit 1; }
	[ -s identity-ipad7.h ] || { echo 'IOS_PROFILE=22A3354-ipad7 requires xnuloader/identity-ipad7.h from the j171ap tree' >&2; exit 1; }
	for dim in "${IOS18_IPAD7_RAMFB_WIDTH:-}" "${IOS18_IPAD7_RAMFB_HEIGHT:-}"; do
		case "$dim" in ''|*[!0-9]*) echo 'IOS18 iPad7 ramfb width and height must be explicit positive integers' >&2; exit 1 ;; esac
		[ "$dim" -gt 0 ] && [ "$dim" -le 8192 ] || { echo 'IOS18 iPad7 ramfb dimension outside 1..8192' >&2; exit 1; }
	done
	IOS18_PROFILE_DEFINE="-DJESVI_IOS18_IPAD7=1 -DIOS18_IPAD7_RAMFB_WIDTH=${IOS18_IPAD7_RAMFB_WIDTH} -DIOS18_IPAD7_RAMFB_HEIGHT=${IOS18_IPAD7_RAMFB_HEIGHT}"
	IOS18_LOADER_OUT=${IOS18_IPAD7_OUTPUT_DIR:-../out/experimental/x1s-ipad7-22A3354/loader}
	case "$IOS18_LOADER_OUT" in /*) ;; *) IOS18_LOADER_OUT="$PWD/$IOS18_LOADER_OUT" ;; esac
	mkdir -p "$IOS18_LOADER_OUT"
;;
*) echo "unsupported IOS_PROFILE: ${IOS_PROFILE}" >&2; exit 2 ;;
esac
if [ -n "${CELLULAR_MMIO_PREFLIGHT:-}" ] && [ -z "${CELLULAR_PREFLIGHT_ONLY:-}" ]; then
	echo 'CELLULAR_MMIO_PREFLIGHT requires the original-loader preflight build' >&2
	exit 1
fi
if [ -n "${CELLULAR_SPI_LOOPBACK:-}" ] && { [ -z "${CELLULAR_MMIO_PREFLIGHT:-}" ] || [ -z "${CELLULAR_PREFLIGHT_ONLY:-}" ] || [ -z "${CELLULAR_RESERVE_CP:-}" ]; }; then
	echo 'CELLULAR_SPI_LOOPBACK requires MMIO + original-loader preflight + CP reservations' >&2
	exit 1
fi
if [ -n "${CELLULAR_CP_GPIO_PREFLIGHT:-}" ] && { [ -z "${CELLULAR_MMIO_PREFLIGHT:-}" ] || [ -z "${CELLULAR_PREFLIGHT_ONLY:-}" ] || [ -z "${CELLULAR_RESERVE_CP:-}" ]; }; then
	echo 'CELLULAR_CP_GPIO_PREFLIGHT requires MMIO + original-loader preflight + CP reservations' >&2
	exit 1
fi
if [ -n "${CELLULAR_CP_BOOT_PREFLIGHT:-}" ] && { [ -z "${CELLULAR_MMIO_PREFLIGHT:-}" ] || [ -z "${CELLULAR_PREFLIGHT_ONLY:-}" ] || [ -z "${CELLULAR_RESERVE_CP:-}" ] || [ -z "${CELLULAR_SPI_LOOPBACK:-}" ] || [ -z "${CELLULAR_CP_GPIO_PREFLIGHT:-}" ]; }; then
	echo 'CELLULAR_CP_BOOT_PREFLIGHT requires reserved-memory + MMIO + loopback + GPIO ownership original-loader preflights' >&2
	exit 1
fi

LOADER_OBJECT=loader.obj
LOADER_OUTPUT=loader.efi
if [ -n "$IOS18_LOADER_OUT" ]; then
	LOADER_OBJECT="$IOS18_LOADER_OUT/loader.obj"
	LOADER_OUTPUT="$IOS18_LOADER_OUT/loader.efi"
fi
"$CC" $PCIE_MAP_DEFINE --target=aarch64-unknown-windows -ffreestanding -fno-builtin -fno-stack-protector -fshort-wchar \
  -mgeneral-regs-only -O1 -Wall -Wextra -Wno-unused-parameter ${CELLULAR_CP_BOOT_PREFLIGHT:+-DCELLULAR_CP_BOOT_PREFLIGHT=1} ${CELLULAR_CP_GPIO_PREFLIGHT:+-DCELLULAR_CP_GPIO_PREFLIGHT=1} ${CELLULAR_SPI_LOOPBACK:+-DCELLULAR_SPI_LOOPBACK=1} ${CELLULAR_MMIO_PREFLIGHT:+-DCELLULAR_MMIO_PREFLIGHT=1} ${CELLULAR_RESERVE_CP:+-DCELLULAR_RESERVE_CP=1} ${CELLULAR_PREFLIGHT_ONLY:+-DCELLULAR_PREFLIGHT_ONLY=1} ${X1S_CP_DEFINE:-} ${X1S_DEVICE_DEFINE:-} ${IOS18_PROFILE_DEFINE} ${GIC_V2:+-DGIC_V2=1} ${SUPER_TAIL_START:+-DSUPER_TAIL_START=${SUPER_TAIL_START}ULL} ${SUPER_ROOT_LEN:+-DSUPER_ROOT_LEN=${SUPER_ROOT_LEN}ULL} ${USERDATA_WIN_OFF:+-DUSERDATA_WIN_OFF=${USERDATA_WIN_OFF}ULL -DUSERDATA_WIN_LEN=${USERDATA_WIN_LEN}ULL} ${Y2S_LOG_FLASH:+-DY2S_LOG_FLASH=1} -c loader.c -o "$LOADER_OBJECT"
# /base: UEFI loads an image at its preferred address when that is free. The PE default (0x140000000)
# is in the middle of the phone's largest block of RAM, which XNU needs in one piece.
# The preflight image must leave the original loader's preferred base free.
LOADER_IMAGE_BASE=0xA1000000
if [ -n "${CELLULAR_PREFLIGHT_ONLY:-}" ]; then LOADER_IMAGE_BASE=0xA3000000; fi
"$LD" /subsystem:efi_application /entry:efi_main /nodefaultlib /base:$LOADER_IMAGE_BASE "/out:$LOADER_OUTPUT" "$LOADER_OBJECT"
ls -la "$LOADER_OUTPUT"

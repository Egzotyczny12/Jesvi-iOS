# SM-G981B live device measurements (x1s)

Status: **identity and storage measured; staging and all CP reservations passed the owner's on-device diagnostic**.
This record combines the owner's read-only TWRP output from 2026-12-17 with
matching G981BXXSNHYB1 XEO stock AP/PIT evidence. It does not claim a qualified
boot/install path.

## Identity and memory

| Field | Observation | Source |
|---|---|---|
| Recovery device | `x1s` | `ro.product.device` |
| Product/model | `twrp_x1s`, `Galaxy S20` | `ro.product.name`, `ro.product.model` |
| Board / SoC | `exynos990` | `ro.product.board`, `ro.boot.hardware` |
| Samsung model | `SM-G981B` | `ro.boot.em.model` |
| Bootloader | `G981BXXSNHYB1` | `ro.bootloader` |
| Modem family | 5G | SM-G981B identity |
| Installed RAM class | 12 GB | `MemTotal: 11,167,004 kB` in `/proc/meminfo` |
| Physical storage class | 128 GB | `sda`: 124,936,192 blocks × 1024 bytes |
| Boot RAM report | `androidboot.ddr_size=12`, `dram_info=01,07,00,12G`, `sec_debug.lpddr4_size=12.0` | `/proc/cmdline` |
| Framebuffer | `0xf1000000` | `s3cfb.bootloaderfb` in `/proc/cmdline` |
| Active DTBO index | 4 | `androidboot.dtbo_idx` in `/proc/cmdline` |
| Panel ID | `8454403` | `lcdtype`, `mcd-panel.boot_panel_id` |
| Board revision | 22 | `androidboot.revision` |

The exact FDT memory banks and fixed reserved-memory regions are recorded in
[`devices/exynos990/x1s/memory.json`](../../devices/exynos990/x1s/memory.json).
The root FDT uses two address cells and one size cell. `/proc/iomem` cross-checks
the low banks and the contiguous high range. The zero-sized `memory@c0000000`
node is retained as an observation and is not treated as RAM.

The diagnostic Mu image reported PASS for all three measured modem reservations
and the full `0xE2000000..0xE3000000` staging interval. The production UEFI
profile statically reserves that interval as `EfiBootServicesData`; its loader
checks the complete descriptor before using it. XNU boot and the destructive
TWRP installation remain unqualified.

## S20 LTE/5G and S20+ variant comparison

| Setting | x1slte / SM-G980F | x1s / SM-G981B | y2s / SM-G986B |
|---|---|---|---|
| Modem / RAM | LTE, 8 GB | 5G, 12 GB measured here | 5G, 12 GB |
| Product and recovery identity | `x1slte`; package name `x1s`; recovery products `x1s`, `x1slte` | `x1s`; package name `x1s5g`; recovery product `x1s` | `y2s`; package name `y2s`; recovery product `y2s` |
| Model / bootloader assertion | `SM-G980F` / `G980FXXSNHYB7` | `SM-G981B` / `G981BXXSNHYB1` measured; not write-qualified | `SM-G986B` / `G986BXXSNHYB1` |
| Board config and UEFI | `common/devices/x1slte.conf`, `x1sltePkg`, 8 GB EL2 placement | `common/devices/x1s.conf`, pinned Mu-Silicium x1s patch, 12 GB EL2 placement | `common/devices/y2s.conf`, `y2sPkg`, 12 GB EL2 placement |
| Embedded XNUP | FD tail at `0xE8100000`; `x1slte.sh` embeds at FD + 1 MiB | FD tail at `0xE8100000`; production build reserves a 512 KiB payload slot | FD tail at `0xE8100000`; current shared loader reads at most 512 KiB there |
| Host download staging | Dynamic allocation in current loader; legacy `0xF0000000` setting is CP-owned and has been corrected to the embedded slot | Hardware diagnostic PASS for fixed `0xE2000000..0xE3000000`; production Mu statically marks it BootServicesData and loader verifies full-range ownership | Dynamic 16 MiB allocation below 4 GiB after CP reservations |
| Active DTBO / board flags | x1slte-specific panel and peripheral settings; DTBO is not packaged | Active overlay index 4 measured; board flags, panel and peripherals remain unqualified | Active overlay index 7; includes `cam_s20_y2s=1` for S20+ power rails |

The stock boot image contains one generic Exynos 990 base DTB. A property-level
comparison against the pinned platform tree finds the same 1,817 nodes and all
properties except ordering within `/exynos-bts/list-scen`. The stock DTBO has
six entries; active entry 4 identifies `Samsung X1S EUR OPEN 21 based on
EXYNOS990`, matching the phone's measured `androidboot.dtbo_idx=4`. The stock
overlay contains board-specific X1S settings; it is evidence, not an installer
payload. The installer does not write DTBO. Recovery assertions live in the native Go
installer; `updater-script` is only a marker. The x1s package has its own exact
SM-G981B profile and does not inherit x1slte's 8 GB map or y2s's S20+ camera flags.

## y2s payload layout and x1s staging candidate

The y2s path has two different buffers. Its embedded XNUP payload is at
`0xe8100000`, inside the unused tail of the 2 MiB UEFI FD beginning at
`0xe8000000`. The active shared `xnuloader/loader.c` bounds that payload to
512 KiB; the legacy y2s UEFI header describes a 1 MiB FD tail. This address is
therefore a special slot inside the firmware image, not free RAM for a second
buffer. The build and FD layout must agree on which size is in use.

The separate 16 MiB host download buffer is allocated by
`reserve_download_buffer()` from UEFI conventional memory on y2s. x1s instead
uses the measured fixed staging interval after its CP reservations.

The y2s UEFI `MemoryMapLib.c` still declares `0xf0000000+0x01000000` as
`XNU Download` / BootServicesData, while `y2s.conf` correctly says that the
legacy `0xf0000000` window overlaps `cp_rmem`. The image builder resolves this
legacy descriptor at runtime: `tools/y2s/build-image.sh` enables
`CELLULAR_RESERVE_CP` by default. The loader frees only the exact old
BootServicesData descriptor, validates the GCD ranges, then claims `cp_rmem`,
`cp_rmem_2`, and `cp_msi_rmem` as UEFI-reserved Normal-NC memory. Staging is
allocated afterward from UEFI conventional memory; `s20_memory_candidate()`
also rejects overlaps with every CP interval. Cellular operations remain
disabled unless the runtime map confirms all three regions are reserved and
Normal-NC. One size differs: this x1s FDT reports `cp_msi_rmem` as 1 MiB, but
the shared `s20_cp_regions[]` table models `0xf6200000` as 4 KiB (rounded to
64 KiB by its reservation routine). An x1s implementation must reserve and
exclude the full measured 1 MiB. Preserve the guard and dynamic allocation
pattern, but do not copy y2s's exact CP sizes or treat its old
`MemoryMapLib.c` line as the final ownership map.

From the captured x1s FDT, `/proc/iomem`, fixed reservations, and the reference
y2s FD/heap/stack addresses, the non-overlapping 16 MiB staging interval is
**`0xE2000000..0xE3000000`**, aligned to 16 MiB. It lies in the observed
`0xE1900000..0x100000000` System RAM bank, before `camera_rmem` at
`0xED210000`, and does not intersect any `reserved_memory` interval, the
framebuffer at `0xF1000000`, or the reference UEFI ranges. The machine-readable
proposal is in
[`devices/exynos990/x1s/boot-layout-proposal.json`](../../devices/exynos990/x1s/boot-layout-proposal.json).

The owner's diagnostic `GetMemoryMap` reported the full range as
`EfiConventionalMemory`, and `AllocateAddress` successfully claimed it as
`EfiLoaderData` after all three CP reservations. Production Mu marks this range
as `EfiBootServicesData`, and the loader checks the complete descriptor before
use. Keep embedded XNUP payload and host download staging separate.

## Measured physical partitions

`/proc/partitions` reports 1024-byte blocks. The table converts those observed
counts to bytes and includes only general OS/runtime partitions needed to
identify the package geometry. These are measurements, not permission to write
them. The installer destination allowlist remains `boot`, `recovery`, `super`
and `userdata`; `dtbo`, `vbmeta`, `vbmeta_samsung` and `metadata` are not write
destinations.

| By-name | Block | Bytes |
|---|---|---:|
| `boot` | `sda13` | 61,865,984 |
| `recovery` | `sda14` | 69,009,408 |
| `dtbo` | `sda11` | 8,388,608 |
| `vbmeta` | `sda23` | 65,536 |
| `vbmeta_samsung` | `sda24` | 65,536 |
| `metadata` | `sda25` | 33,554,432 |
| `super` | `sda26` | 9,437,184,000 |
| `userdata` | `sda32` | 116,253,523,968 |

The exact LP metadata and extent table supplied by TWRP is recorded in
[`devices/exynos990/x1s/lpdump.json`](../../devices/exynos990/x1s/lpdump.json).
It reports metadata version 10.0, metadata size 1,600 bytes, maximum metadata
size 65,536 bytes, two slots, `super` first sector 2,048, and group
`group_basic` maximum size 9,432,989,696 bytes. The logical partitions reported
by that live metadata are:

| Logical partition | Sectors (512 bytes) | Bytes |
|---|---:|---:|
| `system` | 12,190,824 | 6,241,701,888 |
| `vendor` | 2,850,152 | 1,459,277,824 |
| `product` | 2,468,784 | 1,264,017,408 |
| `odm` | 8,496 | 4,349,952 |

The TWRP lpdump is the live Android view and remains an observation. The stock
AP's sparse `super.img` independently reports the same four logical partition
sizes, but as one extent per partition. Stock LP metadata is v10.0, with
65,536-byte maximum metadata, two slots, 4 KiB logical blocks, 1 MiB alignment,
first logical sector 2,048, and group `group_basic` maximum size
9,432,989,696 bytes. The stock physical extent starts are also recorded. See
[`stock-lpdump.json`](../../devices/exynos990/x1s/stock-lpdump.json) for the
exact stock map and [`android.json`](../../devices/exynos990/x1s/android.json)
for the compact restore geometry derived from it. Neither grants write
permission to Android or protected partitions.

## Build status and protected partitions

The x1s profile asserts `SM-G981B`, `G981BXXSNHYB1`, recovery product `x1s`,
12 GB RAM, measured general partition sizes, and stock Android LP geometry. It
is enabled for development builds and remains `installer_validated: false`.
The pinned production Mu patch and x1s image adapter are in the repository;
XNU boot and a real TWRP install still need device testing.

No protected partition was opened or modified while collecting these readings.
The x1s package profile does not include any protected partition as a write
destination. In particular, do not read/write or include dumps of `sboot`,
`efs`, `sec_efs` or `nv_data` in build inputs.

The matching stock AP/PIT, base DTB, active DTBO and LP layout are checked
locally. `get-inputs.sh` remains x1slte-specific; the x1s UEFI build takes the
private stock DTBH at `inputs/x1s/boot-dtb.img` and builds from the pinned Mu
source revision.

### Remaining x1s inputs

The matching stock AP/PIT is extracted under ignored `inputs/x1s/`; its outer
archive passed CRC validation. The extracted files are `boot_x1s.img`,
`dtbo_x1s.img`, `super_x1s.img`, and `PICASSO3_EUR_OPEN.pit`. The exact hashes
and LP interpretation are recorded in the local evidence trail; the multi-GB
images themselves are not committed. No additional `boot.img`, `dtbo.img`,
`super.img`, PIT, or RAM dump is needed now.

What remains before claiming a tested phone build:

1. A full XNU/iOS image and TWRP ZIP build on the required macOS/Xcode host. The
   production Mu build is now complete and verified at the pinned commit, with
   the measured CP sizes, fixed staging interval and no diagnostic probe.
2. The x1s-specific target currently requests no Samsung peripheral firmware;
   no additional phone dump is needed for this base build. If Wi-Fi, sound,
   haptics, sensors or fingerprint are enabled later, extract only the selected
   feature files read-only from Android/TWRP. Do not collect modem or protected
   partition images.
3. Stage the x1s DTBH and common reviewed build tools in the private Actions
   input bundle, then test XNU boot and the fresh installer on this SM-G981B.

Do not provide or modify `sboot`, `efs`, `sec_efs`, `nv_data`, modem, or other
protected partition dumps.

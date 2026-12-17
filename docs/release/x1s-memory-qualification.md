# x1s staging and CP memory qualification

Status: **owner-reported on-device PASS for the measured x1s ranges**. The
record is from the SM-G981B diagnostic Mu image, tested by the phone's owner.
It qualifies the CP reservation sizes and the physical staging interval; it
does not qualify XNU boot, the static production UEFI map, or TWRP installation.

Device identity reported by the test: `x1s`, `Galaxy S20`, `SM-G981B`,
`G981BXXSNHYB1`, Exynos 990, `androidboot.rp=23` (BIT-23).

## On-device result

| Check | Result |
|---|---|
| reservation transaction | Success |
| `cp_rmem` | `0xF0000000 + 0x00800000`; initial Conventional; claim Success; NC set |
| `cp_rmem_2` | `0xD0000000 + 0x04000000`; initial Conventional; claim Success; NC set |
| `cp_msi_rmem` | `0xF6200000 + 0x00100000`; initial Conventional; claim Success; NC set |
| staging candidate | `0xE2000000..0xE3000000`, 16 MiB |
| staging memory type before allocation | Conventional; complete-range check Success |
| `AllocateAddress` as `EfiLoaderData` | Success |
| overall | **PASS** |

The displayed memory map had 34 descriptors, stride 48, version 1. Relevant
entries were `0xE1900000..0xE2000000` Conventional,
`0xE2000000..0xE3000000` LoaderData after diagnostic allocation,
`0xE3000000..0xE8000000` Conventional, and
`0xE8000000..0xE8200000` BootData.

This verifies the proposed 16 MiB interval on this phone and all three full
CP extents, including the measured 1 MiB MSI reservation. It does not show
the production Mu image's map after static ownership is installed. Production
Mu therefore marks staging as `EfiBootServicesData`; the production loader
must verify that full descriptor before using the fixed address. It refuses
to continue if the expected type or extent is missing. A production-image
GetMemoryMap capture remains a regression check before broader release claims.

## Production memory ownership

* `cp_rmem`: `0xF0000000 + 0x00800000`, UEFI Reserved / Normal-NC.
* `cp_rmem_2`: `0xD0000000 + 0x04000000`, UEFI Reserved / Normal-NC.
* `cp_msi_rmem`: `0xF6200000 + 0x00100000`, UEFI Reserved / Normal-NC.
* download staging: `0xE2000000 + 0x01000000`, UEFI BootServicesData.

Staging remains separate from the embedded XNUP slot at `0xE8100000`. The
loader does not power on or otherwise operate the modem.

The installer destination allowlist is `boot`, `recovery`, `super`, and
`userdata`. It does not include `sboot`, `efs`, `sec_efs`, `cpefs`, `nv_data`,
`radio`, `modem`, or bootloader partitions. No Android-preservation or
data-retention check is required for this test-only device.

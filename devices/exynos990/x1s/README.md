# Galaxy S20 5G (x1s, SM-G981B)

Status: **development**. The profile contains measured G981B identity,
bootloader, 12 GB RAM class, physical partitions, stock LP geometry, and the
owner-reported staging/CP diagnostic PASS. Production Mu marks all three CP
windows Reserved/Normal-NC and staging BootServicesData, without the probe.
The production loader verifies those owners and fails closed on a mismatch.

XNU boot and the destructive TWRP installer are not yet qualified. Generated
ZIPs identify this as an experimental candidate; `installer_validated` remains
false. Use a stock recovery image for the phone's restore path. The installer
can write only `boot`, `recovery`, `super`, and `userdata`; it never targets
`sboot`, `sboot2`, `blcmd`, EFS, CP/NV, radio, or bootloader partitions.

The diagnostic result is recorded in
[`x1s-memory-qualification.md`](../../../docs/release/x1s-memory-qualification.md).
The production UEFI map should still be captured once to confirm static
BootServicesData ownership in the non-probe image. No DTBO overlay is included
in the installer.

See [the G981B measurement record](../../../docs/release/device-evidence-x1s.md),
the observation-only [TWRP lpdump record](lpdump.json), [stock LP record](stock-lpdump.json),
[stock restore geometry](android.json), [FDT memory map](memory.json), and
[staging layout](boot-layout-proposal.json).

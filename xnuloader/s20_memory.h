/* MIT. S20 CP regions from exynos9830.dts. Half-open physical intervals.
 * Pure address selection: never maps memory or grants DMA permissions.
 */
#ifndef XNULOADER_S20_MEMORY_H
#define XNULOADER_S20_MEMORY_H
#include <stdint.h>

static const struct s20_cp_region {
    uint64_t base, size;
} s20_cp_regions[] = {
    {0xf0000000ULL, 0x800000ULL},
#ifdef X1S_CP_LAYOUT
    /* G981B's live FDT reserves 1 MiB here; do not inherit x1slte/y2s's 4 KiB. */
    {0xf6200000ULL, 0x100000ULL},
#else
    {0xf6200000ULL, 0x1000ULL},
#endif
    {0xd0000000ULL, 0x4000000ULL},
};

/* Fixed x1s owners from the measured G981B FDT plus the upstream x1s UEFI
 * layout.  The runtime UEFI map is authoritative for allocation, but an
 * incomplete firmware map must not let the staging allocator consume a range
 * already assigned to a modem, display, camera, audio, TEE, or firmware owner.
 */
#ifdef X1S_CP_LAYOUT
static const struct s20_cp_region s20_x1s_reserved_regions[] = {
    {0x80000000ULL, 0x1000ULL},       /* sec_debug_magic */
    {0x80001000ULL, 0x1000ULL},       /* kaslr */
    {0x83c80000ULL, 0x200000ULL},     /* UEFI EL2 Code */
    {0x96000000ULL, 0x3200000ULL},    /* secure_camera */
    {0x9fec00000ULL, 0x1400000ULL},   /* EL2 early memory, 8 GB reference */
    {0xafe800000ULL, 0x1800000ULL},   /* measured 12 GB EL2 early memory */
    {0xbab00000ULL, 0x5500000ULL},    /* el3mon_reserve */
    {0xc1400000ULL, 0x200000ULL},     /* el2_code */
    {0xc1800000ULL, 0x300000ULL},     /* s2mpu_table */
    {0xc3000000ULL, 0x80000ULL},      /* seclog_mem */
    {0xd0000000ULL, 0x4000000ULL},    /* cp_rmem_2 */
    {0xe2000000ULL, 0x1000000ULL},    /* fixed XNU download staging */
    {0x880000000ULL, 0x0ad00000ULL},  /* sec_rdx_bootdev */
    {0xe8000000ULL, 0x200000ULL},     /* UEFI FD */
    {0xe8200000ULL, 0x3c00000ULL},    /* UEFI DXE heap */
    {0xebe00000ULL, 0x40000ULL},      /* UEFI stack */
    {0xed210000ULL, 0x100000ULL},     /* camera_rmem */
    {0xed310000ULL, 0x200000ULL},     /* teegris_rmem */
    {0xf0000000ULL, 0x800000ULL},     /* cp_rmem */
    {0xf1000000ULL, 0x1194000ULL},    /* display reserved */
    {0xf2194000ULL, 0x1000ULL},       /* RAM partition */
    {0xf4200000ULL, 0x800000ULL},     /* abox-pci-rmem */
    {0xf6200000ULL, 0x100000ULL},     /* cp_msi_rmem: 1 MiB on x1s */
    {0xf7200000ULL, 0x100000ULL},     /* wifi_msi_rmem */
    {0xf7fb0000ULL, 0x50000ULL},      /* abox-rdma-compr */
    {0xf8000000ULL, 0x2a00000ULL},    /* abox-rmem */
};
#endif

static inline int
s20_memory_overlaps(uint64_t a, uint64_t asize, uint64_t b, uint64_t bsize)
{
    if (!asize || !bsize) return 0;
    if (asize > UINT64_MAX - a || bsize > UINT64_MAX - b) return 1;
    return a < b + bsize && b < a + asize;
}

/* Highest aligned allocation within a free UEFI descriptor, below 4 GiB and
 * above 2 GiB, excluding every CP region. Zero means no candidate. Exact-size
 * AllocateAddress avoids the extra 64-KiB headroom that overlapped cp_rmem_2.
 */
static inline uint64_t
s20_memory_candidate(uint64_t lo, uint64_t hi, uint64_t size, uint64_t alignment)
{
    if (!size || (size & 0xfff) || alignment < 0x1000 || (alignment & (alignment - 1))) return 0;
    while (hi > lo && size <= hi - lo) {
        uint64_t at = (hi - size) & ~(alignment - 1);
        if (at < lo) return 0;
        unsigned i;
        for (i = 0; i < sizeof(s20_cp_regions) / sizeof(s20_cp_regions[0]); i++) {
            uint64_t base = s20_cp_regions[i].base;
            if (s20_memory_overlaps(at, size, base, s20_cp_regions[i].size)) {
                hi = base;
                break;
            }
        }
        if (i != sizeof(s20_cp_regions) / sizeof(s20_cp_regions[0])) continue;
#ifdef X1S_CP_LAYOUT
        for (i = 0; i < sizeof(s20_x1s_reserved_regions) / sizeof(s20_x1s_reserved_regions[0]); i++) {
            uint64_t base = s20_x1s_reserved_regions[i].base;
            if (s20_memory_overlaps(at, size, base, s20_x1s_reserved_regions[i].size)) {
                hi = base;
                break;
            }
        }
        if (i != sizeof(s20_x1s_reserved_regions) / sizeof(s20_x1s_reserved_regions[0])) continue;
#endif
        return at;
    }
    return 0;
}

static inline uint64_t
s20_low_dma_candidate(uint64_t lo, uint64_t hi, uint64_t size, uint64_t alignment)
{
    if (lo < 0x80000000ULL) lo = 0x80000000ULL;
    if (hi > 0x100000000ULL) hi = 0x100000000ULL;
    return s20_memory_candidate(lo, hi, size, alignment);
}
#endif

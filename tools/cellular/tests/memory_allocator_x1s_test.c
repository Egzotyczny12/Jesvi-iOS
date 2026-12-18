/* MIT. Exercise measured G981B CP reservations and x1s staging exclusions. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

#define X1S_CP_LAYOUT 1
#include "../../../xnuloader/s20_memory.h"

static int overlaps_x1s_owner(uint64_t at, uint64_t size)
{
    for (unsigned i = 0; i < sizeof(s20_cp_regions) / sizeof(s20_cp_regions[0]); i++) {
        if (s20_memory_overlaps(at, size, s20_cp_regions[i].base, s20_cp_regions[i].size)) return 1;
    }
    for (unsigned i = 0; i < sizeof(s20_x1s_reserved_regions) / sizeof(s20_x1s_reserved_regions[0]); i++) {
        if (s20_memory_overlaps(at, size, s20_x1s_reserved_regions[i].base,
                                s20_x1s_reserved_regions[i].size)) return 1;
    }
    return 0;
}

int main(void)
{
    const uint64_t staging = 0xE2000000ULL;
    const uint64_t staging_size = 0x01000000ULL;
    uint64_t dynamic;

    assert(s20_cp_regions[0].base == 0xF0000000ULL);
    assert(s20_cp_regions[0].size == 0x00800000ULL);
    assert(s20_cp_regions[1].base == 0xF6200000ULL);
    assert(s20_cp_regions[1].size == 0x00100000ULL);
    assert(s20_cp_regions[2].base == 0xD0000000ULL);
    assert(s20_cp_regions[2].size == 0x04000000ULL);

    assert(s20_low_dma_candidate(staging, staging + staging_size,
                                 staging_size, staging_size) == 0);
    assert(overlaps_x1s_owner(staging, staging_size));
    /* The fixed staging owner is excluded from subsequent DMA allocations. */
    uint64_t wifi = s20_low_dma_candidate(0xe1900000ULL, 0xe8000000ULL, 32ULL << 20, 0x10000);
    assert(wifi && !overlaps_x1s_owner(wifi, 32ULL << 20));
    uint64_t display = s20_low_dma_candidate(0x80000000ULL, 0xbab00000ULL, 192ULL << 20, 0x10000);
    assert(display && !overlaps_x1s_owner(display, 192ULL << 20));
    assert(s20_low_dma_candidate(0xF0000000ULL, 0xF0800000ULL, 0x1000, 0x1000) == 0);
    assert(s20_low_dma_candidate(0xF6200000ULL, 0xF6300000ULL, 0x1000, 0x1000) == 0);
    assert(s20_low_dma_candidate(0xD0000000ULL, 0xD4000000ULL, 0x1000, 0x1000) == 0);

    dynamic = s20_low_dma_candidate(0x80000000ULL, 0x100000000ULL,
                                    staging_size, 0x10000);
    assert(dynamic >= 0x80000000ULL && dynamic + staging_size <= 0x100000000ULL);
    assert((dynamic & 0xFFFFULL) == 0);
    assert(!overlaps_x1s_owner(dynamic, staging_size));
    assert(s20_memory_overlaps(UINT64_MAX - 0xFFF, 0x2000, 0x1000, 0x1000));

    puts("x1s measured CP ranges, 16 MiB staging and dynamic exclusions passed");
    return 0;
}

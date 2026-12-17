/**
  Read-only x1s UEFI memory-map diagnostic.

  The probe claims only the measured modem reservations and the proposed
  16 MiB staging window in volatile RAM, then prints the resulting UEFI map
  to the display in pages. It never writes a block device or starts the modem.

  SPDX-License-Identifier: BSD-2-Clause-Patent
**/

#include <Uefi.h>

#include <Library/DxeServicesTableLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/PrintLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiLib.h>

#include "X1SMemoryProbe.h"

#define X1S_STAGING_BASE  0xE2000000ULL
#define X1S_STAGING_SIZE  0x01000000ULL
#define MAP_PAGE_LINES    15

typedef struct {
  CONST CHAR16       *Name;
  EFI_PHYSICAL_ADDRESS Base;
  UINT64              Size;
  EFI_MEMORY_TYPE     InitialType;
  BOOLEAN             InitialTypeKnown;
  BOOLEAN             AlreadyReserved;
  BOOLEAN             Claimed;
  BOOLEAN             AttributesChanged;
  UINT64              OriginalAttributes;
  EFI_STATUS          Status;
} X1S_CP_RANGE;

typedef struct {
  EFI_PHYSICAL_ADDRESS Base;
  UINT64                Size;
} X1S_FIXED_RANGE;

STATIC X1S_CP_RANGE mCpRanges[] = {
  { L"cp_rmem",     0xF0000000ULL, 0x00800000ULL, EfiMaxMemoryType, FALSE, FALSE, FALSE, FALSE, 0, EFI_NOT_READY },
  { L"cp_rmem_2",   0xD0000000ULL, 0x04000000ULL, EfiMaxMemoryType, FALSE, FALSE, FALSE, FALSE, 0, EFI_NOT_READY },
  { L"cp_msi_rmem", 0xF6200000ULL, 0x00100000ULL, EfiMaxMemoryType, FALSE, FALSE, FALSE, FALSE, 0, EFI_NOT_READY },
};

/* Measured G981B reserved-memory ranges plus the fixed upstream x1s UEFI map. */
STATIC CONST X1S_FIXED_RANGE mFixedRanges[] = {
  { 0x80000000ULL, 0x00001000ULL }, { 0x80001000ULL, 0x00001000ULL },
  { 0x83C80000ULL, 0x00200000ULL }, { 0x96000000ULL, 0x03200000ULL },
  { 0x9FEC00000ULL, 0x01400000ULL }, { 0xAFE800000ULL, 0x01800000ULL },
  { 0xBAB00000ULL, 0x05500000ULL }, { 0xC1400000ULL, 0x00200000ULL },
  { 0xC1800000ULL, 0x00300000ULL }, { 0xC3000000ULL, 0x00080000ULL },
  { 0xD0000000ULL, 0x04000000ULL }, { 0x880000000ULL, 0x0AD00000ULL },
  { 0xE8000000ULL, 0x00200000ULL }, { 0xE8200000ULL, 0x03C00000ULL },
  { 0xEBE00000ULL, 0x00040000ULL }, { 0xED210000ULL, 0x00100000ULL },
  { 0xED310000ULL, 0x00200000ULL }, { 0xF0000000ULL, 0x00800000ULL },
  { 0xF1000000ULL, 0x01194000ULL }, { 0xF2194000ULL, 0x00001000ULL },
  { 0xF4200000ULL, 0x00800000ULL }, { 0xF6200000ULL, 0x00100000ULL },
  { 0xF7200000ULL, 0x00100000ULL }, { 0xF7FB0000ULL, 0x00050000ULL },
  { 0xF8000000ULL, 0x02A00000ULL },
};

typedef enum {
  X1SRangeUnmapped,
  X1SRangeConventional,
  X1SRangeReserved,
  X1SRangeOther,
  X1SRangeMixed
} X1S_RANGE_KIND;

STATIC
CONST CHAR16 *
MemoryTypeName (
  IN EFI_MEMORY_TYPE Type
  )
{
  switch (Type) {
    case EfiReservedMemoryType:       return L"Reserved";
    case EfiLoaderCode:               return L"LoaderCode";
    case EfiLoaderData:               return L"LoaderData";
    case EfiBootServicesCode:         return L"BootCode";
    case EfiBootServicesData:         return L"BootData";
    case EfiRuntimeServicesCode:      return L"RuntimeCode";
    case EfiRuntimeServicesData:      return L"RuntimeData";
    case EfiConventionalMemory:       return L"Conventional";
    case EfiUnusableMemory:           return L"Unusable";
    case EfiACPIReclaimMemory:        return L"ACPIReclaim";
    case EfiACPIMemoryNVS:            return L"ACPINVS";
    case EfiMemoryMappedIO:           return L"MMIO";
    case EfiMemoryMappedIOPortSpace:  return L"MMIOPort";
    case EfiPalCode:                  return L"PAL";
    case EfiPersistentMemory:         return L"Persistent";
    default:                          return L"Unknown";
  }
}

STATIC
EFI_STATUS
CaptureMemoryMap (
  OUT EFI_MEMORY_DESCRIPTOR **Map,
  OUT UINTN                  *MapSize,
  OUT UINTN                  *DescriptorSize,
  OUT UINT32                 *DescriptorVersion
  )
{
  EFI_STATUS  Status;
  UINTN       Required;
  UINTN       MapKey;
  UINTN       Capacity;

  *Map             = NULL;
  *MapSize         = 0;
  *DescriptorSize  = 0;
  *DescriptorVersion = 0;

  Required = 0;
  Status   = gBS->GetMemoryMap (&Required, NULL, &MapKey, DescriptorSize, DescriptorVersion);
  if ((Status != EFI_BUFFER_TOO_SMALL) || (*DescriptorSize < sizeof (EFI_MEMORY_DESCRIPTOR))) {
    return EFI_ERROR (Status) ? Status : EFI_COMPROMISED_DATA;
  }

  Capacity = Required + (*DescriptorSize * 16) + EFI_PAGE_SIZE;
  for (UINTN Attempt = 0; Attempt < 4; Attempt++) {
    *Map = AllocatePool (Capacity);
    if (*Map == NULL) {
      return EFI_OUT_OF_RESOURCES;
    }

    *MapSize = Capacity;
    Status   = gBS->GetMemoryMap (MapSize, *Map, &MapKey, DescriptorSize, DescriptorVersion);
    if (!EFI_ERROR (Status)) {
      return EFI_SUCCESS;
    }

    FreePool (*Map);
    *Map = NULL;
    if (Status != EFI_BUFFER_TOO_SMALL) {
      return Status;
    }
    Capacity = *MapSize + (*DescriptorSize * 16) + EFI_PAGE_SIZE;
  }

  return EFI_BUFFER_TOO_SMALL;
}

STATIC
X1S_RANGE_KIND
RangeKind (
  IN EFI_MEMORY_DESCRIPTOR *Map,
  IN UINTN                  MapSize,
  IN UINTN                  DescriptorSize,
  IN EFI_PHYSICAL_ADDRESS   Base,
  IN UINT64                 Size,
  OUT EFI_MEMORY_TYPE       *ObservedType
  )
{
  EFI_PHYSICAL_ADDRESS End;
  EFI_PHYSICAL_ADDRESS Cursor;
  EFI_MEMORY_TYPE      FirstType;
  BOOLEAN              HaveType;

  End       = Base + Size;
  Cursor    = Base;
  FirstType = EfiMaxMemoryType;
  HaveType  = FALSE;
  while (Cursor < End) {
    EFI_MEMORY_DESCRIPTOR *Found;
    EFI_PHYSICAL_ADDRESS  FoundEnd;

    Found = NULL;
    for (UINTN Offset = 0; Offset + DescriptorSize <= MapSize; Offset += DescriptorSize) {
      EFI_MEMORY_DESCRIPTOR *Descriptor;
      EFI_PHYSICAL_ADDRESS   DescriptorEnd;

      Descriptor    = (EFI_MEMORY_DESCRIPTOR *)((UINT8 *)Map + Offset);
      DescriptorEnd = Descriptor->PhysicalStart + EFI_PAGES_TO_SIZE (Descriptor->NumberOfPages);
      if ((DescriptorEnd < Descriptor->PhysicalStart) ||
          (Descriptor->PhysicalStart > Cursor) || (DescriptorEnd <= Cursor)) {
        continue;
      }

      Found    = Descriptor;
      FoundEnd = DescriptorEnd;
      break;
    }

    if (Found == NULL) {
      *ObservedType = EfiMaxMemoryType;
      return X1SRangeUnmapped;
    }
    if (!HaveType) {
      FirstType = Found->Type;
      HaveType  = TRUE;
    } else if (Found->Type != FirstType) {
      *ObservedType = EfiMaxMemoryType;
      return X1SRangeMixed;
    }
    Cursor = (FoundEnd < End) ? FoundEnd : End;
  }

  *ObservedType = FirstType;
  if (FirstType == EfiConventionalMemory) {
    return X1SRangeConventional;
  }
  if (FirstType == EfiReservedMemoryType) {
    return X1SRangeReserved;
  }
  return X1SRangeOther;
}

STATIC
CONST CHAR16 *
RangeKindName (
  IN X1S_RANGE_KIND Kind
  )
{
  switch (Kind) {
    case X1SRangeConventional: return L"Conventional";
    case X1SRangeReserved:     return L"Reserved";
    case X1SRangeMixed:        return L"MIXED";
    case X1SRangeOther:        return L"Other";
    default:                   return L"UNMAPPED";
  }
}

STATIC
EFI_STATUS
CheckGcdRange (
  IN EFI_PHYSICAL_ADDRESS               Base,
  IN UINT64                             Size,
  OUT EFI_GCD_MEMORY_SPACE_DESCRIPTOR  *Gcd
  )
{
  EFI_STATUS Status;
  UINT64     End;

  if (gDS == NULL) {
    return EFI_NOT_READY;
  }
  Status = gDS->GetMemorySpaceDescriptor (Base, Gcd);
  if (EFI_ERROR (Status)) {
    return Status;
  }

  End = Base + Size;
  if ((End < Base) || (Gcd->BaseAddress > Base) ||
      (Gcd->Length > MAX_UINT64 - Gcd->BaseAddress) ||
      (Gcd->BaseAddress + Gcd->Length < End) ||
      (Gcd->GcdMemoryType != EfiGcdMemoryTypeSystemMemory) ||
      ((Gcd->Capabilities & EFI_MEMORY_WC) == 0)) {
    return EFI_UNSUPPORTED;
  }

  return EFI_SUCCESS;
}

STATIC
BOOLEAN
CandidateAvoidsMeasuredOwners (
  IN EFI_PHYSICAL_ADDRESS Base,
  IN UINT64               Size
  )
{
  UINT64 End;

  End = Base + Size;
  if (End < Base) {
    return FALSE;
  }

  for (UINTN Index = 0; Index < ARRAY_SIZE (mFixedRanges); Index++) {
    UINT64 FixedEnd;

    FixedEnd = mFixedRanges[Index].Base + mFixedRanges[Index].Size;
    if ((Base < FixedEnd) && (mFixedRanges[Index].Base < End)) {
      return FALSE;
    }
  }

  return TRUE;
}

STATIC
EFI_STATUS
ReserveCpRanges (
  VOID
  )
{
  EFI_STATUS                     Status;
  EFI_MEMORY_DESCRIPTOR         *Map;
  UINTN                          MapSize;
  UINTN                          DescriptorSize;
  UINT32                         DescriptorVersion;
  EFI_MEMORY_TYPE                Type;
  EFI_GCD_MEMORY_SPACE_DESCRIPTOR Gcd;

  Map = NULL;
  Status = CaptureMemoryMap (&Map, &MapSize, &DescriptorSize, &DescriptorVersion);
  if (EFI_ERROR (Status)) {
    return Status;
  }

  /* Preflight every range before changing ownership or cache attributes. */
  for (UINTN Index = 0; Index < ARRAY_SIZE (mCpRanges); Index++) {
    X1S_RANGE_KIND Kind;

    Kind = RangeKind (Map, MapSize, DescriptorSize, mCpRanges[Index].Base, mCpRanges[Index].Size, &Type);
    mCpRanges[Index].InitialTypeKnown = (Kind != X1SRangeUnmapped) && (Kind != X1SRangeMixed);
    mCpRanges[Index].InitialType      = Type;
    if ((Kind != X1SRangeConventional) && (Kind != X1SRangeReserved)) {
      mCpRanges[Index].Status = EFI_UNSUPPORTED;
      FreePool (Map);
      return EFI_UNSUPPORTED;
    }
    mCpRanges[Index].AlreadyReserved = (Kind == X1SRangeReserved);
    Status = CheckGcdRange (mCpRanges[Index].Base, mCpRanges[Index].Size, &Gcd);
    if (EFI_ERROR (Status)) {
      mCpRanges[Index].Status = Status;
      FreePool (Map);
      return Status;
    }
    mCpRanges[Index].OriginalAttributes = Gcd.Attributes;
  }
  FreePool (Map);

  for (UINTN Index = 0; Index < ARRAY_SIZE (mCpRanges); Index++) {
    EFI_PHYSICAL_ADDRESS Address;

    if (!mCpRanges[Index].AlreadyReserved) {
      Address = mCpRanges[Index].Base;
      Status = gBS->AllocatePages (
                      AllocateAddress,
                      EfiReservedMemoryType,
                      EFI_SIZE_TO_PAGES (mCpRanges[Index].Size),
                      &Address
                      );
      mCpRanges[Index].Status = Status;
      if (EFI_ERROR (Status) || (Address != mCpRanges[Index].Base)) {
        if (!EFI_ERROR (Status)) {
          mCpRanges[Index].Status = EFI_COMPROMISED_DATA;
        }
        return mCpRanges[Index].Status;
      }
      mCpRanges[Index].Claimed = TRUE;
    }

    Status = gDS->SetMemorySpaceAttributes (
                    mCpRanges[Index].Base,
                    mCpRanges[Index].Size,
                    (mCpRanges[Index].OriginalAttributes & ~EFI_CACHE_ATTRIBUTE_MASK) | EFI_MEMORY_WC
                    );
    mCpRanges[Index].Status = Status;
    if (EFI_ERROR (Status)) {
      return Status;
    }
    mCpRanges[Index].AttributesChanged =
      ((mCpRanges[Index].OriginalAttributes & EFI_CACHE_ATTRIBUTE_MASK) != EFI_MEMORY_WC);
  }

  return EFI_SUCCESS;
}

STATIC
VOID
RollbackCpRanges (
  VOID
  )
{
  for (UINTN Index = ARRAY_SIZE (mCpRanges); Index > 0; Index--) {
    X1S_CP_RANGE *Range;

    Range = &mCpRanges[Index - 1];
    if (Range->AttributesChanged) {
      gDS->SetMemorySpaceAttributes (Range->Base, Range->Size, Range->OriginalAttributes);
      Range->AttributesChanged = FALSE;
      Range->Status = EFI_ABORTED;
    }
    if (Range->Claimed) {
      gBS->FreePages (Range->Base, EFI_SIZE_TO_PAGES (Range->Size));
      Range->Claimed = FALSE;
      Range->Status = EFI_ABORTED;
    }
  }
}

STATIC
EFI_STATUS
ReserveStagingCandidate (
  OUT EFI_STATUS       *MapStatus,
  OUT X1S_RANGE_KIND   *MapKind
  )
{
  EFI_STATUS             Status;
  EFI_MEMORY_DESCRIPTOR *Map;
  UINTN                  MapSize;
  UINTN                  DescriptorSize;
  UINT32                 DescriptorVersion;
  EFI_MEMORY_TYPE        Type;
  X1S_RANGE_KIND         Kind;
  EFI_PHYSICAL_ADDRESS   Address;

  *MapStatus = EFI_NOT_READY;
  *MapKind   = X1SRangeUnmapped;
  if (!CandidateAvoidsMeasuredOwners (X1S_STAGING_BASE, X1S_STAGING_SIZE)) {
    return EFI_COMPROMISED_DATA;
  }

  Map = NULL;
  Status = CaptureMemoryMap (&Map, &MapSize, &DescriptorSize, &DescriptorVersion);
  if (EFI_ERROR (Status)) {
    *MapStatus = Status;
    return Status;
  }
  Kind = RangeKind (Map, MapSize, DescriptorSize, X1S_STAGING_BASE, X1S_STAGING_SIZE, &Type);
  FreePool (Map);
  *MapKind = Kind;
  *MapStatus = (Kind == X1SRangeConventional) ? EFI_SUCCESS : EFI_UNSUPPORTED;
  if (Kind != X1SRangeConventional) {
    return EFI_UNSUPPORTED;
  }

  Address = X1S_STAGING_BASE;
  Status = gBS->AllocatePages (
                  AllocateAddress,
                  EfiLoaderData,
                  EFI_SIZE_TO_PAGES (X1S_STAGING_SIZE),
                  &Address
                  );
  if (EFI_ERROR (Status)) {
    return Status;
  }
  if (Address != X1S_STAGING_BASE) {
    gBS->FreePages (Address, EFI_SIZE_TO_PAGES (X1S_STAGING_SIZE));
    return EFI_COMPROMISED_DATA;
  }

  return EFI_SUCCESS;
}

STATIC
VOID
WaitForPhotoAndContinue (
  IN CONST CHAR16 *Message
  )
{
  EFI_INPUT_KEY Key;
  EFI_STATUS    Status;

  Print (L"\n%s\nPress any key for the next page.\n", Message);
  do {
    Status = gST->ConIn->ReadKeyStroke (gST->ConIn, &Key);
  } while (Status == EFI_NOT_READY);
}

STATIC
VOID
PrintSummary (
  IN EFI_STATUS CpStatus,
  IN EFI_STATUS StagingStatus,
  IN EFI_STATUS StagingMapStatus,
  IN X1S_RANGE_KIND StagingMapKind
  )
{
  Print (L"X1S UEFI GetMemoryMap diagnostic\n");
  Print (L"No SD/block writes; modem off. Volatile RAM claims only.\n\n");
  Print (L"CP reservation transaction: %r\n", CpStatus);
  for (UINTN Index = 0; Index < ARRAY_SIZE (mCpRanges); Index++) {
    Print (
      L"%-12s %016lx + %08lx initial=%s claim=%r NC=%s\n",
      mCpRanges[Index].Name,
      mCpRanges[Index].Base,
      mCpRanges[Index].Size,
      mCpRanges[Index].InitialTypeKnown ? MemoryTypeName (mCpRanges[Index].InitialType) : L"unknown",
      mCpRanges[Index].Status,
      (mCpRanges[Index].OriginalAttributes & EFI_CACHE_ATTRIBUTE_MASK) == EFI_MEMORY_WC ? L"already" :
        (mCpRanges[Index].AttributesChanged ? L"set" :
          (mCpRanges[Index].Status == EFI_NOT_READY ? L"not-run" :
            (mCpRanges[Index].Status == EFI_ABORTED ? L"rolled-back" : L"failed")))
      );
  }

  Print (L"\nStaging candidate: %016lx..%016lx (%08lx bytes)\n",
         X1S_STAGING_BASE, X1S_STAGING_BASE + X1S_STAGING_SIZE, X1S_STAGING_SIZE);
  Print (L"GetMemoryMap type: %s; full-range check: %r\n", RangeKindName (StagingMapKind), StagingMapStatus);
  Print (L"AllocateAddress as EfiLoaderData: %r\n", StagingStatus);
  Print (L"Overall: %s\n",
         (!EFI_ERROR (CpStatus) && !EFI_ERROR (StagingMapStatus) && !EFI_ERROR (StagingStatus)) ? L"PASS" : L"FAIL");
  Print (L"Required: CP transaction success + staging check/allocation success.\n");
}

STATIC
VOID
PrintMemoryMapPages (
  VOID
  )
{
  EFI_STATUS             Status;
  EFI_MEMORY_DESCRIPTOR *Map;
  UINTN                  MapSize;
  UINTN                  DescriptorSize;
  UINT32                 DescriptorVersion;
  UINTN                  Count;

  Map = NULL;
  Status = CaptureMemoryMap (&Map, &MapSize, &DescriptorSize, &DescriptorVersion);
  if (EFI_ERROR (Status)) {
    Print (L"GetMemoryMap failed: %r\n", Status);
    WaitForPhotoAndContinue (L"Map capture failed.");
    return;
  }

  Count = MapSize / DescriptorSize;
  Print (L"GetMemoryMap: %u descriptors, stride=%u, version=%u\n",
         (UINT32)Count, (UINT32)DescriptorSize, DescriptorVersion);
  for (UINTN Index = 0; Index < Count; Index++) {
    EFI_MEMORY_DESCRIPTOR *Descriptor;
    EFI_PHYSICAL_ADDRESS   End;

    if ((Index % MAP_PAGE_LINES) == 0) {
      if (Index != 0) {
        WaitForPhotoAndContinue (L"UEFI memory map page complete.");
        gST->ConOut->ClearScreen (gST->ConOut);
        Print (L"UEFI memory map, descriptors %u..%u\n", (UINT32)Index,
               (UINT32)((Index + MAP_PAGE_LINES < Count) ? Index + MAP_PAGE_LINES - 1 : Count - 1));
      } else {
        Print (L"\nUEFI memory map, descriptors 0..%u\n",
               (UINT32)((MAP_PAGE_LINES < Count) ? MAP_PAGE_LINES - 1 : Count - 1));
      }
    }

    Descriptor = (EFI_MEMORY_DESCRIPTOR *)((UINT8 *)Map + Index * DescriptorSize);
    End = Descriptor->PhysicalStart + EFI_PAGES_TO_SIZE (Descriptor->NumberOfPages);
    Print (L"%03u %016lx-%016lx %-13s attr=%016lx\n",
           (UINT32)Index, Descriptor->PhysicalStart, End, MemoryTypeName (Descriptor->Type), Descriptor->Attribute);
  }

  FreePool (Map);
  WaitForPhotoAndContinue (L"Last memory-map page complete; diagnostic is holding here.");
  for (;;) {
    gBS->Stall (1000000);
  }
}

VOID
EFIAPI
X1SMemoryProbeMain (
  VOID
  )
{
  EFI_STATUS CpStatus;
  EFI_STATUS StagingStatus;
  EFI_STATUS StagingMapStatus;
  X1S_RANGE_KIND StagingMapKind;

  gBS->SetWatchdogTimer (0, 0, 0, NULL);
  gST->ConOut->ClearScreen (gST->ConOut);
  Print (L"x1s memory probe: reserving measured CP windows before staging\n");

  CpStatus = ReserveCpRanges ();
  if (EFI_ERROR (CpStatus)) {
    RollbackCpRanges ();
  }
  StagingStatus = EFI_ABORTED;
  StagingMapStatus = EFI_ABORTED;
  StagingMapKind = X1SRangeUnmapped;
  if (!EFI_ERROR (CpStatus)) {
    StagingStatus = ReserveStagingCandidate (&StagingMapStatus, &StagingMapKind);
  }

  PrintSummary (CpStatus, StagingStatus, StagingMapStatus, StagingMapKind);
  WaitForPhotoAndContinue (L"Summary page. Photograph this page, then continue to the full map.");
  gST->ConOut->ClearScreen (gST->ConOut);
  PrintMemoryMapPages ();
}

/* SPDX-License-Identifier: BSD-2-Clause-Patent */
#include <Uefi.h>

#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiLib.h>

#include "X1SLoader.h"

#define X1S_PAYLOAD_BASE      0xE8100000ULL
#define X1S_PAYLOAD_MAX_SIZE  0x00080000ULL
#define X1S_PAYLOAD_MAGIC     0x50554E58U /* "XNUP" */

typedef struct {
  UINT32 Magic;
  UINT32 Size;
} X1S_PAYLOAD_HEADER;

typedef struct {
  CHAR8  Name[16];
  UINT32 Size;
  UINT32 Reserved;
} X1S_PAYLOAD_ENTRY;

STATIC
BOOLEAN
IsLoaderEntry (
  IN CONST CHAR8  Name[16]
  )
{
  STATIC CONST CHAR8  Expected[] = "loader.efi";
  UINTN               Index;

  for (Index = 0; Index < sizeof (Expected); Index++) {
    if (Name[Index] != Expected[Index]) {
      return FALSE;
    }
  }

  return TRUE;
}

VOID
EFIAPI
X1SLoaderMain (
  VOID
  )
{
  X1S_PAYLOAD_HEADER  *Header;
  UINT8               *Cursor;
  UINT8               *End;

  Header = (X1S_PAYLOAD_HEADER *)(UINTN)X1S_PAYLOAD_BASE;
  if ((Header->Magic != X1S_PAYLOAD_MAGIC) ||
      (Header->Size > X1S_PAYLOAD_MAX_SIZE - sizeof (*Header)))
  {
    Print (L"[x1s] no valid XNUP loader payload\n");
    return;
  }

  Cursor = (UINT8 *)(Header + 1);
  End    = Cursor + Header->Size;
  while ((UINTN)(End - Cursor) >= sizeof (X1S_PAYLOAD_ENTRY)) {
    X1S_PAYLOAD_ENTRY  *Entry;
    UINTN               DataSize;
    UINTN               PaddedSize;

    Entry = (X1S_PAYLOAD_ENTRY *)Cursor;
    if (Entry->Name[0] == '\0') {
      break;
    }

    DataSize = Entry->Size;
    if (DataSize > (UINTN)(End - Cursor - sizeof (*Entry))) {
      Print (L"[x1s] invalid XNUP entry length\n");
      return;
    }
    PaddedSize = (DataSize + 15U) & ~(UINTN)15U;
    if (PaddedSize > (UINTN)(End - Cursor - sizeof (*Entry))) {
      Print (L"[x1s] truncated XNUP entry\n");
      return;
    }

    if (IsLoaderEntry (Entry->Name)) {
      EFI_HANDLE  Loader;
      EFI_STATUS  Status;

      Status = gBS->LoadImage (FALSE, gImageHandle, NULL, Entry + 1, DataSize, &Loader);
      if (EFI_ERROR (Status)) {
        Print (L"[x1s] LoadImage failed: %r\n", Status);
        return;
      }

      Status = gBS->StartImage (Loader, NULL, NULL);
      Print (L"[x1s] loader returned: %r\n", Status);
      return;
    }

    Cursor += sizeof (*Entry) + PaddedSize;
  }

  Print (L"[x1s] loader.efi missing from XNUP payload\n");
}

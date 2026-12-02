#!/usr/bin/env python3
"""Make Mu-Silicium's a52sxq UEFI start HakiOS's loader.

A phone's bootloader starts the UEFI; the UEFI has to start the loader, and stock
Mu-Silicium looks for an operating system on the storage instead -- which this phone
does not have -- and stops on "No Operating System Found!". Documentation/porting.md,
step 2, names the two changes a port needs:

  - the boot shim copies the payload that follows the UEFI image to a reserved address;
  - the boot manager starts the loader from it instead of looking for an OS.

This makes those two changes in a Mu-Silicium checkout, and reserves the payload's RAM
in the platform's memory map so that nothing else is given it:

  Platforms/Samsung/a52sxqPkg/Library/MemoryMapLib/MemoryMapLib.c
      64 MB at PAYLOAD_BASE, taken from the top of the DXE heap
  BootShim/BootShim.S
      the "XNUP" container after the UEFI image, copied to PAYLOAD_BASE
  Silicon/Silicium/SiliciumPkg/Library/BootManagerLib/BootManager.c
      its loader.efi entry loaded and started, before the disks' own boot options

usage: uefi_changes.py MU_SILICIUM_DIR [--payload-base 0xAC000000] [--payload-size 0x04000000]

The loader is built with the same address (LOADER_CFLAGS=-DPAYLOAD_BASE=..., see
arch/arm64/boot/src/conventions.h); a loader built for another one does not find the
payload there. Running this twice is not an error: each change is marked, and a change
already made is left as it is. A file that is not shaped as this expects stops the run
before anything is written.
"""
import argparse
import re
import sys

MARK = 'HAKIOS'                       # (what each inserted block says it is)
MAGIC = '0x50554E58'                  # "XNUP" (arch/arm64/boot/src/conventions.h)

MEMORY_MAP = 'Platforms/Samsung/a52sxqPkg/Library/MemoryMapLib/MemoryMapLib.c'
BOOT_SHIM = 'BootShim/BootShim.S'
BOOT_MANAGER = 'Silicon/Silicium/SiliciumPkg/Library/BootManagerLib/BootManager.c'

# (the DXE heap the payload is taken from: what is left of it after the 64 MB)
DXE_HEAP = ('DXE Heap', 0xA0B00000, 0x0F500000)


def say(text):
    print(f'uefi_changes.py: {text}')


def die(text):
    raise SystemExit(f'uefi_changes.py: {text}')


def read_checked(root, what):
    path = root / what
    if not path.is_file():
        die(f'{path} is not there: not a Mu-Silicium checkout? (git clone --recursive '
            f'https://github.com/Project-Silicium/Mu-Silicium.git)')
    # (newline='': the file's own line endings, not this machine's)
    with open(path, encoding='utf-8', newline='') as file:
        return path, file.read()


def mov_immediate(reg, value, bits=64):
    """MOVZ/MOVK instructions for VALUE in REG: two or three lines, and no literal pool (a
    pool after _Payload: of the shim would sit between it and the FD concatenated to it)."""
    lanes = [(value >> (16 * i)) & 0xFFFF for i in range(bits // 16)]
    lines, first = [], True
    for i, lane in enumerate(lanes):
        if lane == 0:
            continue
        op = 'movz' if first else 'movk'
        lines.append(f'  {op}  {reg}, #{lane:#x}' + (f', lsl #{16 * i}' if i else ''))
        first = False
    if not lines:
        lines.append(f'  movz  {reg}, #0')
    return '\n'.join(lines)


def unix_lines(text):
    """TEXT with \\n line endings, and whether it had \\r\\n (a checkout on Windows)."""
    return text.replace('\r\n', '\n'), '\r\n' in text


def as_the_file_had(text, crlf):
    return text.replace('\n', '\r\n') if crlf else text


def write_if_changed(path, before, after, what):
    if after == before:
        say(f'{what}: as it was')
        return False
    with open(path, 'w', encoding='utf-8', newline='') as file:
        file.write(after)
    say(f'{what}: changed')
    return True


# ---- the platform's memory map ---------------------------------------------------------------------------------------

def memory_map(root, base, size):
    """The payload reserved, and the DXE heap cut short by it."""
    path, raw = read_checked(root, MEMORY_MAP)
    text, crlf = unix_lines(raw)
    name, heap_base, heap_size = DXE_HEAP
    if MARK in text:
        say('MemoryMapLib.c: the payload is already reserved')
        return False
    pattern = re.compile(r'(\{\s*"%s"\s*,\s*0x%08X\s*,\s*)0x%08X' % (re.escape(name), heap_base, heap_size))
    if not pattern.search(text):
        die(f'{MEMORY_MAP}: no "{{"{name}", {heap_base:#x}, {heap_size:#x}...}}" row to take the payload from; '
            f'the memory map of this Mu-Silicium is not the one this was written against')
    if heap_base + size > heap_base + heap_size:
        die(f'--payload-size {size:#x} does not fit the {heap_size:#x} bytes of the {name}')
    rest = heap_size - size
    if base != heap_base + rest:
        die(f'--payload-base {base:#x} is not where the {name} ends once {size:#x} bytes are taken '
            f'({heap_base + rest:#x}): the loader is built for the base, so the two have to be the same')
    if base + size != heap_base + heap_size:
        die(f'--payload-base {base:#x} + {size:#x} does not end at the {name}\'s end ({heap_base + heap_size:#x})')
    text = pattern.sub(lambda m: m.group(1) + f'0x{rest:08X}', text, count=1)
    row = (f'  {{"HakiOS Payload",    0x{base:08X}, 0x{size:08X}, AddMem, SYS_MEM, SYS_MEM_CAP, Reserv, WRITE_BACK_XN}},'
           f'   // {MARK}: where the boot shim leaves the loader and its kernel\n')
    # (after the row it was taken from, before the regions that follow it)
    line = re.search(r'^\s*\{\s*"%s".*$' % re.escape(name), text, re.M).group(0)
    text = text.replace(line, line + '\n' + row.rstrip('\n'), 1)
    return write_if_changed(path, raw, as_the_file_had(text, crlf), 'MemoryMapLib.c')


# ---- the boot shim ---------------------------------------------------------------------------------------------------

def boot_shim(root, base, size):
    """The payload after the UEFI image, copied to BASE."""
    path, raw = read_checked(root, BOOT_SHIM)
    text, crlf = unix_lines(raw)
    if MARK in text:
        say('BootShim.S: the payload is already copied')
        return False
    if 'b.ne  _CopyLoop' not in text:
        die(f'{BOOT_SHIM}: no "b.ne  _CopyLoop": the shim is not the one this was written against')
    block = f'''
  /* {MARK}: the "XNUP" payload that follows the UEFI image, copied to {base:#x} ({size:#x} bytes,
   * the reservation of the platform's memory map). BootShim only copies the FD, so without
   * this the UEFI would never see the loader or the kernel. Only when the magic is there:
   * an image with no payload boots exactly as it did. */
{mov_immediate('w7', int(MAGIC, 0), 32)}
  ldr   w8, [x4]
  cmp   w8, w7
  b.ne  _NoPayload
  ldr   w6, [x4, #4]                  /* bytes after the 8-byte header */
  add   x6, x6, #8
  add   x6, x6, #15
  lsr   x6, x6, #4
  lsl   x6, x6, #4                    /* whole 16-byte blocks */
{mov_immediate('x9', size)}
  cmp   x6, x9
  b.hi  _NoPayload                    /* bigger than the reservation: left where it is */
{mov_immediate('x5', base)}
_CopyPayload:
  ldp   x2, x3, [x4], #16
  stp   x2, x3, [x5], #16
  subs  x6, x6, #16
  b.ne  _CopyPayload
_NoPayload:
'''
    text = text.replace('b.ne  _CopyLoop', 'b.ne  _CopyLoop' + block, 1)
    return write_if_changed(path, raw, as_the_file_had(text, crlf), 'BootShim.S')


# ---- the boot manager ------------------------------------------------------------------------------------------------

def boot_manager(root, base, size):
    """The loader started from the payload, before the disks' own boot options."""
    path, raw = read_checked(root, BOOT_MANAGER)
    text, crlf = unix_lines(raw)
    if MARK in text:
        say('BootManager.c: the payload is already started')
        return False
    anchor = 'VOID\nEFIAPI\nPlatformBootManagerAfterConsole'
    if anchor not in text:
        die(f'{BOOT_MANAGER}: no "PlatformBootManagerAfterConsole": the boot manager is not the one this was '
            f'written against')
    function = f'''//
// {MARK}: the payload the boot shim left in the reserved RAM (MemoryMapLib.c). Its
// "loader.efi" entry plays iBoot's part for the kernel: it builds the device tree and
// the boot arguments and jumps to Darwin. Without this, the boot manager looks for an
// operating system on the storage, finds none, and stops.
//
#define HAKIOS_PAYLOAD_BASE  {base:#x}
#define HAKIOS_PAYLOAD_SIZE  {size:#x}
#define HAKIOS_PAYLOAD_MAGIC {MAGIC}     // "XNUP" (arch/arm64/boot/mkpayload.py)

// (the byte copy and the name compare are here rather than CopyMem and AsciiStrCmp:
// this module does not list BaseMemoryLib or BaseLib, and adding a library class to a
// module's .inf is a change to the EDK2 build the port does not need)
//
STATIC
VOID
HakiosCopy (
  VOID        *To,
  CONST VOID  *From,
  UINTN        Length
  )
{{
  UINT8        *Dst = (UINT8 *)To;
  CONST UINT8  *Src = (CONST UINT8 *)From;
  UINTN        Index;

  for (Index = 0; Index < Length; Index++) {{
    Dst[Index] = Src[Index];
  }}
}}

STATIC
BOOLEAN
HakiosNameIs (
  CONST CHAR8  *Name,
  CONST CHAR8  *Wanted
  )
{{
  while (*Wanted != '\\0') {{
    if (*Name != *Wanted) {{
      return FALSE;
    }}
    Name++;
    Wanted++;
  }}
  return (BOOLEAN)(*Name == '\\0');
}}

STATIC
EFI_STATUS
EFIAPI
HakiosStartPayload (
  VOID
  )
{{
  CONST UINT8  *Base = (CONST UINT8 *)(UINTN)HAKIOS_PAYLOAD_BASE;
  UINT32       Magic;
  UINT32       Size;
  UINT32       At;
  UINT32       End;
  EFI_STATUS   Status;
  VOID         *Image;
  EFI_HANDLE   Handle;

  HakiosCopy (&Magic, Base, sizeof (Magic));
  HakiosCopy (&Size, Base + sizeof (Magic), sizeof (Size));
  if (Magic != HAKIOS_PAYLOAD_MAGIC) {{
    return EFI_NOT_FOUND;
  }}
  if (Size < 8 || Size > HAKIOS_PAYLOAD_SIZE - 8) {{
    return EFI_LOAD_ERROR;
  }}
  End = 8 + Size;

  for (At = 8; At + 24 <= End; ) {{
    CHAR8   Name[17];
    UINT32  Length;

    HakiosCopy (Name, Base + At, 16);
    Name[16] = '\\0';
    HakiosCopy (&Length, Base + At + 16, sizeof (Length));
    if (At + 24 + Length > End) {{
      break;
    }}
    if (HakiosNameIs (Name, "loader.efi")) {{
      Status = gBS->AllocatePool (EfiBootServicesData, Length, &Image);
      if (EFI_ERROR (Status)) {{
        return Status;
      }}
      HakiosCopy (Image, Base + At + 24, Length);
      Status = gBS->LoadImage (TRUE, gImageHandle, NULL, Image, Length, &Handle);
      if (!EFI_ERROR (Status)) {{
        DEBUG ((EFI_D_INFO, "%a: starting HakiOS's loader (%u bytes)\\n", __FUNCTION__, Length));
        Status = gBS->StartImage (Handle, NULL, NULL);
      }}
      gBS->FreePool (Image);
      return Status;
    }}
    At = (At + 24 + Length + 15) & ~15u;
  }}
  return EFI_NOT_FOUND;
}}

'''
    text = text.replace(anchor, function + anchor, 1)
    call = f'''  // {MARK}: start HakiOS's loader from the payload, before the disks' own options
  HakiosStartPayload ();
'''
    anchor2 = '  // Execute Secondary After Console\n  DeviceBootManagerAfterConsole ();'
    if anchor2 not in text:
        die(f'{BOOT_MANAGER}: no "DeviceBootManagerAfterConsole ()" to start the payload before')
    text = text.replace(anchor2, call + '\n' + anchor2, 1)
    return write_if_changed(path, raw, as_the_file_had(text, crlf), 'BootManager.c')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('checkout', metavar='MU_SILICIUM_DIR', help='a Mu-Silicium checkout (git clone --recursive)')
    parser.add_argument('--payload-base', default='0xAC000000', help='where the shim leaves the payload (0xAC000000)')
    parser.add_argument('--payload-size', default='0x04000000', help='the RAM reserved for it (0x04000000)')
    options = parser.parse_args()
    root = __import__('pathlib').Path(options.checkout)
    base, size = int(options.payload_base, 0), int(options.payload_size, 0)
    changed = [memory_map(root, base, size), boot_shim(root, base, size), boot_manager(root, base, size)]
    say(f'{sum(changed)} of 3 changed: the UEFI starts the loader at {base:#x} ({size:#x} bytes reserved)')
    say(f'the loader has to be built for the same address: '
        f'LOADER_CFLAGS="-DPAYLOAD_BASE={base:#x}" arch/arm64/boot/build.sh')
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Pack a HakiOS a52sxq boot image into something the Samsung Galaxy A52s 5G can install.

usage: porting/tools/mkinstaller.py --boot build/images/a52sxq/boot.img [--out build/installer]

The phone's bootloader is Samsung's Download/Odin one: it has no `fastboot boot`, so a
HakiOS run on this phone starts from the boot partition, not from RAM. Two packages are
made from the one boot.img:

  HackiOS-a52sxq-install-TWRP.zip          flash in TWRP: saves the boot partition to
                                           /sdcard/HackiOS/boot-stock.img, then writes
                                           boot.img there and reads it back
  HackiOS-a52sxq-restore-stock-boot-TWRP.zip   writes that saved partition back
  HackiOS-a52sxq-boot.tar                  the same boot.img as an Odin AP archive

Nothing here writes to a phone: the zip and the tar are files. The write happens when a
person flashes one of them, in TWRP or in Download mode.
"""
import argparse
import io
import sys
import tarfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / 'installer'
BLOCK = 4096                  # (the boot partition's block; boot.img is padded to it so a read-back compares)
STAMP = (2026, 1, 1, 0, 0, 0)  # (fixed, so the same boot.img gives the same zips)


def say(text):
    print(f'mkinstaller.py: {text}')


def die(text):
    raise SystemExit(f'mkinstaller.py: {text}')


def padded(data):
    return data + b'\0' * (-len(data) % BLOCK)


def add(archive, name, data, mode=0o644):
    """One file in a zip, with its permissions (TWRP runs update-binary: 0755)."""
    info = zipfile.ZipInfo(name, date_time=STAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o100000 | mode) << 16
    archive.writestr(info, data)


def write_zip(path, entries):
    with zipfile.ZipFile(path, 'w') as archive:
        for name, data, mode in entries:
            add(archive, name, data, mode)
    say(f'{path}: {path.stat().st_size} bytes')


def write_tar(path, name, data):
    """The boot image as Odin takes it in AP: one plain file inside a tar."""
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o644
    info.mtime = 1767225600        # (2026-01-01, fixed: the same image gives the same tar)
    with tarfile.open(path, 'w') as archive:
        archive.addfile(info, io.BytesIO(data))
    say(f'{path}: {path.stat().st_size} bytes')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--boot', required=True, type=Path, help='the boot image (tools/image.py build)')
    parser.add_argument('--out', type=Path, default=Path('build/installer'), help='where the packages go')
    options = parser.parse_args()

    if not options.boot.is_file():
        die(f'no {options.boot}: tools/image.py build --board a52sxq makes one')
    data = options.boot.read_bytes()
    if data[:8] != b'ANDROID!':
        die(f'{options.boot} is not an Android boot image (no ANDROID! at its start)')
    image = padded(data)

    install = (SCRIPTS / 'update-binary-install.sh').read_bytes()
    restore = (SCRIPTS / 'update-binary-restore.sh').read_bytes()
    for name, script in (('install', install), ('restore', restore)):
        if not script.startswith(b'#!/sbin/sh'):
            die(f'porting/tools/installer/update-binary-{name}.sh does not start with #!/sbin/sh: '
                'TWRP would not run it')

    out = options.out
    out.mkdir(parents=True, exist_ok=True)
    write_zip(out / 'HackiOS-a52sxq-install-TWRP.zip', [
        ('META-INF/com/google/android/update-binary', install, 0o755),
        ('META-INF/com/google/android/updater-script', b'# HackiOS: the installer is update-binary\n', 0o644),
        ('boot.img', image, 0o644),
    ])
    write_zip(out / 'HackiOS-a52sxq-restore-stock-boot-TWRP.zip', [
        ('META-INF/com/google/android/update-binary', restore, 0o755),
        ('META-INF/com/google/android/updater-script', b'# HackiOS: the restore is update-binary\n', 0o644),
    ])
    write_tar(out / 'HackiOS-a52sxq-boot.tar', 'boot.img', image)
    say(f'{out}: boot.img {len(data)} bytes, flashed in TWRP or in Download mode (AP)')
    return 0


if __name__ == '__main__':
    sys.exit(main())

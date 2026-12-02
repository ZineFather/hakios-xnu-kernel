#!/sbin/sh
# shellcheck shell=sh
# HackiOS a52sxq — install the HackiOS boot image, keeping the phone's own.
#
# TWRP runs this as: update-binary <api> <outfd> <zip>. It writes the one partition
# the phone's bootloader reads (/dev/block/by-name/boot, 64 MB on this phone) after
# saving that partition as it was to /sdcard/HackiOS/boot-stock.img. /data, /system,
# /vendor and every other partition are not touched, and no partition table is read
# or written. To go back to Android, flash restore-stock-boot-TWRP.zip.

set -eu

OUTFD=$2
ZIP=$3

ui_print() { echo "ui_print $1" >&2; echo "ui_print" >&2; }
die() { ui_print "$1"; ui_print "aborted: nothing was written"; exit 1; }

BLOCK=/dev/block/by-name/boot
[ -e "$BLOCK" ] || BLOCK=/dev/block/bootdevice/by-name/boot
[ -e "$BLOCK" ] || die "no boot partition (by-name/boot and bootdevice/by-name/boot are both missing)"

WORK=/tmp/hakios-install
BACKUP=/sdcard/HackiOS/boot-stock.img

rm -rf "$WORK"
mkdir -p "$WORK" || die "cannot use $WORK"

ui_print "unpacking boot.img"
unzip -o "$ZIP" boot.img -d "$WORK" > /dev/null || die "cannot unpack boot.img from the zip"
IMG=$WORK/boot.img
[ -s "$IMG" ] || die "boot.img is empty"

mkdir -p /sdcard/HackiOS || die "cannot create /sdcard/HackiOS"
if [ -f "$BACKUP" ]; then
	ui_print "keeping the backup already at $BACKUP"
else
	ui_print "saving the phone's boot partition to $BACKUP"
	dd if="$BLOCK" of="$BACKUP" bs=4096 || die "the backup failed"   # hakios-declared-write: the backup this installer takes of the boot partition, into /sdcard/HackiOS
fi

ui_print "writing HackiOS to $BLOCK"
dd if="$IMG" of="$BLOCK" bs=4096 conv=fsync || die "the write failed"   # hakios-declared-write: the install itself, into the boot partition only; restore-stock-boot-TWRP.zip writes the backup above back
sync

# read the blocks back and compare them with the file: a write that did not take is
# the first thing worth knowing. boot.img is padded to 4096 bytes by mkinstaller.py,
# so whole blocks of the partition are compared.
size=$(wc -c < "$IMG")
blocks=$(( (size + 4095) / 4096 ))
if dd if="$BLOCK" of="$WORK/readback.img" bs=4096 count="$blocks" 2> /dev/null && cmp -s "$IMG" "$WORK/readback.img"; then   # hakios-declared-write: reads the boot partition back to compare it with the image; writes only /tmp
	ui_print "the boot partition reads back as the image was written"
else
	ui_print "WARNING: what was read back differs from boot.img; restore the backup"
fi

rm -rf "$WORK"
ui_print ""
ui_print "HackiOS is installed. Reboot to system to start it."
ui_print "Android comes back with restore-stock-boot-TWRP.zip (backup: $BACKUP)"

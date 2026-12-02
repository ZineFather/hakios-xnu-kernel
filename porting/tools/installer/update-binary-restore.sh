#!/sbin/sh
# shellcheck shell=sh
# HackiOS a52sxq — put the phone's own boot image back.
#
# The installer saved the boot partition to /sdcard/HackiOS/boot-stock.img before it
# wrote HackiOS there; this writes that file back, in whole. Nothing else is touched.

set -eu

ui_print() { echo "ui_print $1" >&2; echo "ui_print" >&2; }
die() { ui_print "$1"; ui_print "aborted: nothing was written"; exit 1; }

BLOCK=/dev/block/by-name/boot
[ -e "$BLOCK" ] || BLOCK=/dev/block/bootdevice/by-name/boot
[ -e "$BLOCK" ] || die "no boot partition (by-name/boot and bootdevice/by-name/boot are both missing)"

BACKUP=/sdcard/HackiOS/boot-stock.img
[ -s "$BACKUP" ] || die "no backup at $BACKUP: flash the phone's own boot.img another way"

ui_print "restoring $BACKUP to $BLOCK"
dd if="$BACKUP" of="$BLOCK" bs=4096 conv=fsync || die "the write failed"   # hakios-declared-write: puts the phone's own boot image back, from the backup the installer took
sync

ui_print "the phone's boot partition is back: rebooting starts Android again"

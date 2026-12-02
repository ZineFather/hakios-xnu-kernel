#!/usr/bin/env bash
# Build Mu-Silicium's UEFI for the Samsung Galaxy A52s 5G and put the three files
# arch/arm64/boot/mkboot.py takes into firmware/a52sxq/uefi/:
#
#   SILICIUM_UEFI.fd   the UEFI image (its FD base and size are the board file's uefi { })
#   BootShim.bin       the shim the phone's bootloader jumps to, built for this board's FD
#   device-tree.dtb    the device tree the UEFI is given
#
# Nothing here touches a phone: it is a host/CI build of a public project.
#
# usage: porting/tools/build_uefi.sh [DEST_DIR]
#
#   DEVICE=a52sxq          the Mu-Silicium package to build
#   MODE=RELEASE           RELEASE or DEBUG
#   MU_SILICIUM=DIR        the checkout to use (default build/mu-silicium, cloned if missing)
#   SETUP_ENV=0            skip setup_env.sh, for a machine already set up
#   PACKAGE_MANAGER=apt    what setup_env.sh installs with: apt, dnf or pacman
#
# Mu-Silicium is about 5 GB with its submodules and the EDK2 build is long: give it a
# machine with room and time (a GitHub runner does, .github/workflows/build-a52sxq.yml).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
top="$(cd "$here/../.." && pwd)"

DEVICE="${DEVICE:-a52sxq}"
MODE="${MODE:-RELEASE}"
dest="${1:-$top/firmware/$DEVICE/uefi}"
src="${MU_SILICIUM:-$top/build/mu-silicium}"

# (every path becomes absolute here: the script cd's into the Mu-Silicium checkout
#  below, and a relative $1 or MU_SILICIUM would then resolve against that checkout)
case "$dest" in /*) ;; *) dest="$PWD/$dest" ;; esac
case "$src" in /*) ;; *) src="$PWD/$src" ;; esac

for tool in git python3 make clang; do
	command -v "$tool" > /dev/null || { echo "build_uefi.sh: no $tool" >&2; exit 2; }
done

if [ ! -d "$src/.git" ]; then
	echo "build_uefi.sh: cloning Mu-Silicium into $src (about 5 GB)"
	mkdir -p "$(dirname "$src")"
	git clone --recursive https://github.com/Project-Silicium/Mu-Silicium.git "$src"
fi

cd "$src"

# (stock Mu-Silicium looks for an operating system on the storage and finds none on
#  this phone: the two changes that make it start HakiOS's loader from the payload,
#  Documentation/porting.md step 2. Idempotent: a checkout already changed is left as
#  it is.)
python3 "$here/uefi_changes.py" "$src"

if [ "${SETUP_ENV:-1}" = 1 ]; then
	pm="${PACKAGE_MANAGER:-apt}"
	# (setup_env.sh installs without refreshing the index, so a fresh image with an
	#  old one 404s on the exact versions it asks for: binutils-aarch64-linux-gnu)
	if [ "$pm" = apt ]; then
		refresh=()
		[ "$(id -u)" -ne 0 ] && refresh=(sudo)
		"${refresh[@]}" apt-get update \
			|| echo "build_uefi.sh: apt-get update failed, using the index as it is" >&2
	fi
	# (installs the compiler, lld, aarch64 binutils and the EDK2 python packages; needs sudo on apt)
	bash ./setup_env.sh -p "$pm"
	export CLANGPDB_AARCH64_PREFIX=aarch64-linux-gnu-
fi

echo "build_uefi.sh: building $DEVICE ($MODE) in $src"
# (writes Build/${DEVICE}Pkg/${MODE}_CLANGPDB/FV/SILICIUM_UEFI.fd, BootShim/BootShim.bin and packs
#  Mu-${DEVICE}-0.img; the FD base and size come from Resources/Configs/${DEVICE}.toml)
python3 build_uefi.py -d "$DEVICE" -r "$MODE"

fv="Build/${DEVICE}Pkg/${MODE}_CLANGPDB/FV"
files=("$fv/SILICIUM_UEFI.fd" "BootShim/BootShim.bin" "Resources/DTBs/${DEVICE}.dtb")
for file in "${files[@]}"; do
	[ -s "$file" ] || { echo "build_uefi.sh: the build made no $file" >&2; exit 1; }
done

mkdir -p "$dest"
cp "$fv/SILICIUM_UEFI.fd" "$dest/"
cp BootShim/BootShim.bin "$dest/"
cp "Resources/DTBs/${DEVICE}.dtb" "$dest/device-tree.dtb"

size="$(wc -c < "$dest/SILICIUM_UEFI.fd")"
echo "build_uefi.sh: $dest"
# (mkboot.py refuses an FD whose size is not the board's fd-size; say it here instead)
if [ "$size" -ne $((0x200000)) ]; then
	echo "build_uefi.sh: the FD is $size bytes, not 0x200000: the board's uefi { } fd-size and" >&2
	echo "  Resources/Configs/${DEVICE}.toml have to agree with it" >&2
	exit 1
fi
ls -l "$dest"

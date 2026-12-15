#!/usr/bin/env bash
# Build the game of the CoCo port (step 8.5c), inside the toolchain: translate the Pascal with the coco profile and the
# placement, lay DGROUP out (tools/mkplan.py, tools/mkvm.py), compile, split and link (tools/mkgame.py).
# Output: build/game/ (core.bin, bankNN images through banks.json, the map, missing.txt: what is not written yet).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
REPO="${REPO:-../..}"
GEN="${GEN:-build/gen}"
mkdir -p "$GEN"
# the fixes of the original's bugs (fixes/README.md) are in by default; POOL_FIXES=0 leaves them out (make QOL=0, the PC's game the goldens
# are, implies it unless FIXES=1 is given)
FAITHFUL=$([ "${POOL_FIXES:-${POOL_QOL:-1}}" = 0 ] && echo --faithful || true)
# the camp's Fix command (the DOS port's patches, ports/dos/README.md "The Fix command"): a quality of life change, so in with POOL_QOL (the default)
# and out of the PC's game the goldens are; POOL_CAMP_FIX=code puts in the code without the menu entry (the sessions then show Rest is unchanged)
CAMP_FIX="${POOL_CAMP_FIX:-$([ "${POOL_QOL:-1}" = 0 ] && echo 0 || echo 1)}"
export POOL_CAMP_FIX="$CAMP_FIX"          # tools/mkgame.py fixes the translation of the Fix command's code (CAMP_FIX_PATCHES)
PATCHES=()
case "$CAMP_FIX" in
  0) ;;
  code) PATCHES=(--patch "$REPO/ports/dos/patches/fix-command.patch") ;;
  *) PATCHES=(--patch "$REPO/ports/dos/patches/fix-command.patch" --patch "$REPO/ports/dos/patches/fix-menu.patch") ;;
esac
# the Scrolls view of Cast (the DOS port's patches, ports/dos/README.md "The Scrolls view"): in with POOL_QOL like the Fix command;
# POOL_SCROLLS=code puts in the view's code without its callers (Cast is then the PC's), 0 leaves it out
SCROLLS="${POOL_SCROLLS:-$([ "${POOL_QOL:-1}" = 0 ] && echo 0 || echo 1)}"
case "$SCROLLS" in
  0) ;;
  code) PATCHES+=(--patch "$REPO/ports/dos/patches/scroll-spells.patch") ;;
  *) PATCHES+=(--patch "$REPO/ports/dos/patches/scroll-spells.patch" --patch "$REPO/ports/dos/patches/scroll-cast.patch") ;;
esac
# the effects display (the DOS port's patches, ports/dos/README.md "The effects display"): the combat card and the character sheet list
# each character's effects with their time left; in with POOL_QOL like the Fix command; POOL_EFFECTS=code puts in the code without
# its callers (the screens are then the PC's), 0 leaves it out
EFFECTS="${POOL_EFFECTS:-$([ "${POOL_QOL:-1}" = 0 ] && echo 0 || echo 1)}"
case "$EFFECTS" in
  0) ;;
  code) PATCHES+=(--patch "$REPO/ports/dos/patches/effects-code.patch") ;;
  *) PATCHES+=(--patch "$REPO/ports/dos/patches/effects-code.patch" --patch "$REPO/ports/dos/patches/effects-display.patch") ;;
esac
python3 "$REPO/tools/c/pas2c.py" --profile coco --placement placement.toml --peek-pointers $FAITHFUL ${PATCHES[@]+"${PATCHES[@]}"} --out "$GEN/pre" | tail -1
python3 tools/prepatch.py "$GEN/pre"   # the dead initialisation of the PC's video tables (docs/HEAP-STUDY.md): 2,000 bytes of DGROUP less
python3 tools/mkplan.py "$REPO" "$GEN/pre" "${NATIVE_BUDGET:-1300}" > placement-coco.toml
REPO="$REPO" python3 tools/mkvm.py --coco "$GEN/pre" placement-coco.toml "$GEN/vm"
REPO="$REPO" python3 tools/mkgame.py "$GEN/vm" build/game --link

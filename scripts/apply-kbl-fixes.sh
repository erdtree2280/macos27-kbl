#!/bin/bash
# apply-kbl-fixes.sh - Apply verified Kaby Lake offline fixes to a deployed macOS 27 (Golden Gate)
# System + Data volume pair, then bless a new APFS root snapshot.
#
# Usage:
#   sudo bash scripts/apply-kbl-fixes.sh check  --sys /Volumes/macOS [--data "/Volumes/macOS - Data"]
#   sudo bash scripts/apply-kbl-fixes.sh apply  --sys /Volumes/macOS [--data "/Volumes/macOS - Data"] [--icon-agent /path/to/iconservicesagent]
#
# Fixes applied (all backed up under work/backups/kbl-orig/):
#   1. Relabel AppleIntelGraphicsShared.bundle/.../libMTLIGCCompilerPlugin.dylib x86_64h (8) -> x86_64 (3) + ad-hoc sign
#      (fixes MTLCompilerService dlopen rejection & WindowServer Metal pipeline crash loop).
#   2. Ad-hoc sign all unsigned Mach-O binaries inside AppleIntelKBL*.bundle and AppleIntelGraphicsShared.bundle
#      (fixes Terminal/Finder/MenuBarAgent/loginwindow failing to map unsigned Metal driver binaries).
#   3. Install verified HAO SkyLight Dock + Option-key interface unit (/usr/lib/hao/if/21acabfab6cc3ec9a3cf6d4d6b637f5a).
#   4. Optionally swap System/Library/CoreServices/iconservicesagent with Apple-signed Tahoe x86_64 build.
#   5. Enable private unified logging on Data volume (private/var/db/ConfigurationProfiles/... or Library/Preferences/Logging)
#      for first-boot diagnostics.
#   6. Create blessed APFS boot snapshot via `bless --folder "$SYS/System/Library/CoreServices" --bootefi --create-snapshot`.

set -euo pipefail

MODE="${1:-}"
shift || true

SYS=""
DATA=""
ICON_AGENT=""
KBL_DRIVERS=""
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
BACKUP_DIR="$REPO_ROOT/work/backups/kbl-orig"

while [ $# -gt 0 ]; do
  case "$1" in
    --sys) SYS="$2"; shift 2 ;;
    --data) DATA="$2"; shift 2 ;;
    --icon-agent) ICON_AGENT="$2"; shift 2 ;;
    --kbl-drivers) KBL_DRIVERS="$2"; shift 2 ;;
    --backup) BACKUP_DIR="$2"; shift 2 ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

case "$MODE" in
  check|apply) ;;
  *) echo "Usage: $0 check|apply --sys <mount> [--data <mount>] [--icon-agent <file>]" >&2; exit 2 ;;
esac

[ -n "$SYS" ] && [ -d "$SYS/System/Library/Extensions" ] || { echo "ERROR: invalid --sys mount: $SYS" >&2; exit 1; }
if [ "$MODE" = apply ] && [ "$(id -u)" -ne 0 ]; then
  echo "ERROR: apply mode requires sudo/root" >&2
  exit 1
fi

PLUGIN="$SYS/System/Library/Extensions/AppleIntelGraphicsShared.bundle/Contents/MacOS/libMTLIGCCompilerPlugin.dylib"
EXT="$SYS/System/Library/Extensions"
SKYLIGHT_UUID="21acabfab6cc3ec9a3cf6d4d6b637f5a"
OPT_B64="SEFPSUYwMQACAAAAQAAAACGsq/q2zD7Jo89tTWtjf1oEAAAAGAAAAKAAAABfAAAA/wAAAAAAAADWMjNJW9zVmQEAAAAAAAAAAAAAAAAAAAAAAAJDAAAAABYAAAAAAAAAAAAAAAAAAAAAAAJDAAAAADAAAAAAAAAAAAAAAAAAAAAAAAJDAAAAAEUAAAAAAAAAAAAAAAAAAAAAAAJDAAAAAABfQ0dTSW5wdXRCdXR0b25TdGF0ZQBfQ0dTSW5wdXRNb2RpZmllcktleVN0YXRlAF9TTFNJbnB1dEJ1dHRvblN0YXRlAF9TTFNJbnB1dE1vZGlmaWVyS2V5U3RhdGUA"
OPT_SHA="cd2a77b0e61af60abd4c23e860809aad0af4837dc81886a600831379c2546b3f"

subtype() {
  python3 - "$1" <<'PY'
import struct, sys
b = open(sys.argv[1], "rb").read(12)
magic, cpu, sub = struct.unpack("<III", b)
if magic != 0xFEEDFACF: print("not-thin-macho")
elif cpu != 0x01000007: print("not-x86_64")
else: print({3: "x86_64", 8: "x86_64h"}.get(sub & 0xFFFFFF, f"subtype-{sub & 0xFFFFFF}"))
PY
}

is_macho() {
  case "$(od -An -tx1 -N4 "$1" 2>/dev/null | tr -d ' \n')" in
    cffaedfe|cafebabe|feedfacf|bebafeca) return 0 ;;
    *) return 1 ;;
  esac
}

is_unsigned() {
  codesign -dv "$1" 2>&1 | grep -q "not signed at all"
}

echo "=== 1. Check libMTLIGCCompilerPlugin.dylib ==="
[ -f "$PLUGIN" ] || { echo "ERROR: missing $PLUGIN" >&2; exit 1; }
CUR_SUB=$(subtype "$PLUGIN")
echo "  $PLUGIN -> $CUR_SUB"

echo "=== 2. Check Intel KBL / Shared graphics bundle Mach-O signatures ==="
UNSIGNED=()
while IFS= read -r f; do
  [ -f "$f" ] && [ ! -L "$f" ] && is_macho "$f" || continue
  rel="${f#"$EXT"/}"
  if is_unsigned "$f"; then
    echo "  UNSIGNED  $rel"
    UNSIGNED+=("$f")
  else
    echo "  signed    $rel"
  fi
done < <(find "$EXT"/AppleIntelKBL*.bundle "$EXT"/AppleIntelGraphicsShared.bundle -type f \( -path "*/Contents/MacOS/*" -o -name "*.dylib" \) 2>/dev/null | sort)
echo "  Total unsigned: ${#UNSIGNED[@]}"

echo "=== 3. Check HAO SkyLight Dock+Option interface unit ==="
UNIT_TARGET="$SYS/usr/lib/hao/if/$SKYLIGHT_UUID"
if [ -f "$UNIT_TARGET" ]; then
  echo "  present: $(shasum -a 256 "$UNIT_TARGET" | awk '{print $1}')"
else
  echo "  not installed ($UNIT_TARGET)"
fi

if [ -n "$ICON_AGENT" ]; then
  echo "=== 4. Check Tahoe iconservicesagent donor ==="
  codesign --verify --strict --architecture x86_64 -R '=anchor apple and identifier "com.apple.iconservicesagent"' "$ICON_AGENT" \
    && echo "  donor verified Apple x86_64: $(shasum -a 256 "$ICON_AGENT" | awk '{print $1}')" \
    || { echo "ERROR: donor iconservicesagent failed Apple x86_64 verification" >&2; exit 1; }
fi

if [ "$MODE" = check ]; then
  echo "Check complete. Nothing was modified."
  exit 0
fi

echo "=== Mounting $SYS read-write ==="
mount -uw "$SYS"
mkdir -p "$BACKUP_DIR"

# 1. Patch libMTLIGCCompilerPlugin.dylib x86_64h -> x86_64 + ad-hoc sign
if [ "$CUR_SUB" = x86_64h ]; then
  [ -f "$BACKUP_DIR/libMTLIGCCompilerPlugin.dylib.orig" ] || cp -p "$PLUGIN" "$BACKUP_DIR/libMTLIGCCompilerPlugin.dylib.orig"
  chflags norestricted "$PLUGIN" 2>/dev/null || true
  printf '\x03' | dd of="$PLUGIN" bs=1 seek=8 count=1 conv=notrunc 2>/dev/null
  codesign -f -s - "$PLUGIN"
  chflags restricted "$PLUGIN" 2>/dev/null || true
  NEW_SUB=$(subtype "$PLUGIN")
  echo "  Patched libMTLIGCCompilerPlugin.dylib -> $NEW_SUB"
  [ "$NEW_SUB" = x86_64 ] || { echo "ERROR: patch did not stick!" >&2; exit 1; }
else
  echo "  libMTLIGCCompilerPlugin.dylib already $CUR_SUB (skipping relabel)"
fi

# 1b. Install extracted cache-only KBL Metal & OpenGL driver executables and deep ad-hoc sign bundles
if [ -n "$KBL_DRIVERS" ]; then
  echo "=== 1b. Installing extracted KBL Metal & GL driver executables ==="
  for pair in \
      "AppleIntelKBLGraphicsMTLDriver.bundle:AppleIntelKBLGraphicsMTLDriver" \
      "AppleIntelKBLGraphicsGLDriver.bundle:AppleIntelKBLGraphicsGLDriver"; do
    bundle="${pair%%:*}"
    exe="${pair##*:}"
    src="$KBL_DRIVERS/$exe"
    bdir="$EXT/$bundle"
    dst="$bdir/Contents/MacOS/$exe"
    [ -f "$src" ] || { echo "ERROR: missing $src" >&2; exit 1; }
    [ -d "$bdir" ] || { echo "ERROR: missing $bdir" >&2; exit 1; }
    chflags -R norestricted "$bdir" 2>/dev/null || true
    rm -rf "$bdir/Contents/_CodeSignature"
    cp "$src" "$dst"
    chmod 0755 "$dst"
    chown root:wheel "$dst"
    for bin in "$bdir"/Contents/MacOS/*; do
      [ -f "$bin" ] && [ ! -L "$bin" ] && is_macho "$bin" || continue
      codesign --force --sign - --timestamp=none "$bin"
    done
    codesign --force --sign - --timestamp=none "$bdir"
    codesign --verify --deep --strict "$bdir"
    chflags -R restricted "$bdir" 2>/dev/null || true
    echo "  Installed & deep-signed: $bundle ($exe)"
  done
fi

# 2. Ad-hoc sign all unsigned KBL/Shared Mach-O binaries
if [ "${#UNSIGNED[@]}" -gt 0 ]; then
  mkdir -p "$BACKUP_DIR/drivers"
  for f in "${UNSIGNED[@]}"; do
    rel="${f#"$EXT"/}"
    dst="$BACKUP_DIR/drivers/$rel"
    mkdir -p "$(dirname "$dst")"
    [ -f "$dst" ] || cp -p "$f" "$dst"
    chflags norestricted "$f" 2>/dev/null || true
    codesign -f -s - "$f"
    chflags restricted "$f" 2>/dev/null || true
    echo "  Signed: $rel"
  done
fi

# 3. Install HAO SkyLight Dock+Option interface unit
TMPU=$(mktemp /tmp/hao-skylight-unit.XXXXXX)
trap 'rm -f "$TMPU"' EXIT
printf '%s' "$OPT_B64" | base64 -D > "$TMPU"
[ "$(shasum -a 256 "$TMPU" | awk '{print $1}')" = "$OPT_SHA" ] || { echo "ERROR: unit SHA mismatch" >&2; exit 1; }
mkdir -p "$SYS/usr/lib/hao/if"
chmod 0755 "$SYS/usr/lib/hao/if"
chown root:wheel "$SYS/usr/lib/hao/if"
cp "$TMPU" "$UNIT_TARGET"
chmod 0644 "$UNIT_TARGET"
chown root:wheel "$UNIT_TARGET"
echo "  Installed SkyLight Dock+Option unit: $UNIT_TARGET"

# 4. Optional iconservicesagent swap
if [ -n "$ICON_AGENT" ]; then
  TARGET_AGENT="$SYS/System/Library/CoreServices/iconservicesagent"
  [ -f "$BACKUP_DIR/iconservicesagent.orig" ] || cp -p "$TARGET_AGENT" "$BACKUP_DIR/iconservicesagent.orig"
  chflags norestricted "$TARGET_AGENT" 2>/dev/null || true
  cp "$ICON_AGENT" "$TARGET_AGENT"
  chmod 0755 "$TARGET_AGENT"
  chown root:wheel "$TARGET_AGENT"
  chflags restricted "$TARGET_AGENT" 2>/dev/null || true
  echo "  Swapped iconservicesagent -> $(shasum -a 256 "$TARGET_AGENT" | awk '{print $1}')"
fi

# 5. Optional private unified logging enablement on Data volume
if [ -n "$DATA" ] && [ -d "$DATA" ]; then
  LOG_DIR="$DATA/Library/Preferences/Logging"
  mkdir -p "$LOG_DIR"
  cat > "$LOG_DIR/com.apple.system.logging.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Enable-Private-Data</key>
    <true/>
</dict>
</plist>
PLIST
  chmod 0644 "$LOG_DIR/com.apple.system.logging.plist"
  chown root:wheel "$LOG_DIR/com.apple.system.logging.plist"
  echo "  Enabled private unified logging on $DATA"
fi

echo "=== 6. Creating blessed APFS root snapshot ==="
sync
bless --folder "$SYS/System/Library/CoreServices" --bootefi --create-snapshot
echo "Done! All Kaby Lake offline fixes applied and blessed."

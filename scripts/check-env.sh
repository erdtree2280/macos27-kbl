#!/usr/bin/env bash
set -euo pipefail

echo "=== Host ==="
sw_vers
sysctl -n machdep.cpu.brand_string
echo "HVF support: $(sysctl -n kern.hv_support 2>/dev/null || echo unknown)"
echo

echo "=== Toolchain ==="
for cmd in clang xcodebuild python3.14 port git meson ninja pkg-config qemu-system-x86_64 ipsw go; do
  if p=$(command -v "$cmd" 2>/dev/null); then
    printf "  [OK]   %-20s %s\n" "$cmd" "$p"
  else
    printf "  [MISS] %-20s\n" "$cmd"
  fi
done
echo

echo "=== Disk Space ==="
df -h / /Volumes/SSD /Volumes/MYUSB 2>/dev/null || df -h /
echo

echo "=== Reference Repos ==="
for d in hao HAO-X299 HaoPatcher-HP-Prodesk-400-G3-Mini liberator; do
  p="$HOME/repos/macos27-refs/$d"
  if [ -d "$p/.git" ]; then
    printf "  [OK]   %-36s %s\n" "$d" "$(git -C "$p" rev-parse --short HEAD)"
  else
    printf "  [MISS] %-36s\n" "$d"
  fi
done

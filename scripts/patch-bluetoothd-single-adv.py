#!/usr/bin/env python3
"""
Patch macOS 27.2.1 (26B131) /usr/sbin/bluetoothd (x86_64 slice) so that
LeBroadcaster::buildAdvParams writes advInterval into slot 0 under
single-instance legacy BLE advertising (LE.SupportsMultipleAdvertising = NO).

Root cause:
  When LE.SupportsMultipleAdvertising = NO (needed on Bluetooth 4.x legacy
  controllers like Intel 8087:0aa7 / AC 3168), LeBroadcaster runs with
  numOfInstances = 1. buildAdvParams remaps session->instance to 0 when
  packing advertising payload data (cmpb $2, numOfInstances), but forgets to
  remap the index when recording advInterval[instance] at 4 sites.
  Non-connectable AirDrop wakeup advertisements (instance = 1) therefore write
  0x30 into advInterval[1], leaving advInterval[0] = 0x4000 (sentinel).
  LE_StartAdvertising then skips instance 0 and fails every start with
  result 101 (0x65), preventing Mac -> iPhone AirDrop discovery when no
  connectable instance-0 session is active.

Usage:
  sudo python3 scripts/patch-bluetoothd-single-adv.py /Volumes/macOS/usr/sbin/bluetoothd
"""

import os
import shutil
import struct
import subprocess
import sys
import tempfile

# Universal Mach-O fat magic
FAT_MAGIC = 0xCAFEBABE
FAT_CIGAM = 0xBEBAFECA
CPU_TYPE_X86_64 = 0x01000007

# Each patch: (label, x86_64_file_offset, expected_context_offset, expected_context_bytes, patch_old_bytes, patch_new_bytes)
# All 4 sites are unique (count == 1) in macOS 27.2.1 (26B131) bluetoothd x86_64.
PATCHES = [
    (
        "site1_apple_mfg_0x729a56",
        0x729A56,
        0x729A52,
        bytes.fromhex("66b93000 488bb54892ffff 83fe027211"),
        bytes.fromhex("488bb54892ffff"),  # movq -0x6db8(%rbp), %rsi
        bytes.fromhex("31f69090909090"),  # xorl %esi, %esi; nop*5
    ),
    (
        "site2_normal_0x729c9a",
        0x729C9A,
        0x729C94,
        bytes.fromhex("8b88fc000000 8b9030010000 0fb77455c0"),
        bytes.fromhex("8b9030010000"),    # movl 0x130(%rax), %edx
        bytes.fromhex("31d290909090"),    # xorl %edx, %edx; nop*4
    ),
    (
        "site3_type15_0x72a613",
        0x72A613,
        0x72A60D,
        bytes.fromhex("0f852a010000 488b954892ffff 0fb74455c0"),
        bytes.fromhex("488b954892ffff"),  # movq -0x6db8(%rbp), %rdx
        bytes.fromhex("31d29090909090"),  # xorl %edx, %edx; nop*5
    ),
    (
        "site4_type0f_0x72d736",
        0x72D736,
        0x72D72E,
        bytes.fromhex("81f900000f00 7545 440fb6a830010000 460fb7746dc0"),
        bytes.fromhex("440fb6a830010000"),  # movzbl 0x130(%rax), %r13d
        bytes.fromhex("4531ed9090909090"),  # xorl %r13d, %r13d; nop*5
    ),
]


def find_x86_64_slice(data: bytes) -> tuple[int, int]:
    magic = struct.unpack(">I", data[:4])[0]
    if magic == FAT_MAGIC:
        nfat = struct.unpack(">I", data[4:8])[0]
        for i in range(nfat):
            off = 8 + i * 20
            cputype, cpusubtype, slice_off, slice_size, align = struct.unpack(
                ">IIIII", data[off : off + 20]
            )
            if cputype == CPU_TYPE_X86_64:
                return slice_off, slice_size
        raise RuntimeError("No x86_64 slice found in universal binary")
    # Thin Mach-O 64-bit little-endian
    if data[:4] == b"\xcf\xfa\xed\xfe":
        return 0, len(data)
    raise RuntimeError(f"Unsupported Mach-O magic: {data[:4].hex()}")


def main() -> int:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <path-to-bluetoothd>", file=sys.stderr)
        return 2

    target = sys.argv[1]
    raw = bytearray(open(target, "rb").read())
    slice_off, slice_size = find_x86_64_slice(raw)
    print(f"[*] Found x86_64 slice at offset {hex(slice_off)}, size {slice_size} bytes")

    # Verify all 4 sites before touching anything
    already_patched = 0
    for label, patch_off, ctx_off, ctx_bytes, old_bytes, new_bytes in PATCHES:
        assert len(old_bytes) == len(new_bytes)
        abs_patch = slice_off + patch_off
        abs_ctx = slice_off + ctx_off
        cur = bytes(raw[abs_patch : abs_patch + len(old_bytes)])
        if cur == new_bytes:
            already_patched += 1
            print(f"[=] {label}: already patched")
            continue
        cur_ctx = bytes(raw[abs_ctx : abs_ctx + len(ctx_bytes)])
        if cur_ctx != ctx_bytes or cur != old_bytes:
            raise RuntimeError(
                f"Build mismatch at {label} ({hex(patch_off)}): "
                f"expected {old_bytes.hex()}, found {cur.hex()}. "
                f"Refusing to patch non-26B131 bluetoothd!"
            )
        print(f"[+] {label}: verified at file offset {hex(abs_patch)}")

    if already_patched == len(PATCHES):
        print("[*] All 4 sites are already patched; nothing to do.")
        return 0
    if already_patched != 0:
        raise RuntimeError("Binary is partially patched; restore clean backup first.")

    # Extract entitlements from original binary before modifying
    ent_xml = subprocess.check_output(
        ["codesign", "-d", "--entitlements", ":-", target],
        stderr=subprocess.DEVNULL,
    )
    if b"com.apple.bluetoothd" not in ent_xml:
        raise RuntimeError("Failed to extract bluetoothd entitlements")

    # Apply the 4 patches to the x86_64 slice
    for label, patch_off, _, _, old_bytes, new_bytes in PATCHES:
        abs_patch = slice_off + patch_off
        raw[abs_patch : abs_patch + len(new_bytes)] = new_bytes
        print(f"[+] Patched {label}: {old_bytes.hex()} -> {new_bytes.hex()}")

    # Write atomically via temp file in same dir, re-sign ad-hoc with original entitlements
    parent = os.path.dirname(os.path.abspath(target))
    fd, tmp_bin = tempfile.mkstemp(prefix=".bluetoothd-patch-", dir=parent)
    os.close(fd)
    fd_ent, tmp_ent = tempfile.mkstemp(prefix=".bluetoothd-ent-", suffix=".plist")
    os.close(fd_ent)
    try:
        with open(tmp_bin, "wb") as f:
            f.write(raw)
        with open(tmp_ent, "wb") as f:
            f.write(ent_xml)

        os.chmod(tmp_bin, 0o755)
        subprocess.check_call(
            [
                "codesign",
                "--force",
                "--sign",
                "-",
                "--identifier",
                "com.apple.bluetoothd",
                "--entitlements",
                tmp_ent,
                tmp_bin,
            ]
        )
        subprocess.check_call(["codesign", "--verify", "--strict", tmp_bin])

        st = os.stat(target)
        os.chown(tmp_bin, st.st_uid, st.st_gid)
        os.chmod(tmp_bin, st.st_mode & 0o7777)
        os.replace(tmp_bin, target)
        print(f"[+] Installed and verified patched bluetoothd at {target}")
    finally:
        if os.path.exists(tmp_bin):
            os.unlink(tmp_bin)
        if os.path.exists(tmp_ent):
            os.unlink(tmp_ent)

    return 0


if __name__ == "__main__":
    sys.exit(main())

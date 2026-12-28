#!/usr/bin/env python3
"""Build the macOS 27 (Golden Gate) USB OpenCore EFI by merging:
  1. The laptop's working Tahoe/Sequoia OpenCore EFI (ACPI, DeviceProperties, SMBIOS, quirks, laptop kexts)
  2. The assembled Golden Gate target.img ESP (BootKC-bound Kernel.Patch, IntelCommpage.kext,
     UUID-stamped HaoExec.kext, CryptexFixup.kext, apfs_aligned.efi, HAO boot-args & CSR config)

Phase 1 (default): minimal safe boot to desktop (disables Wi-Fi, Bluetooth, Audio, AMFIPass).
Phase 2 (--phase2): re-enables Audio (Lilu -> AppleALC -> SimpleHDA + shda-lang=en), Wi-Fi, and BT.

NEVER touches the internal disk EFI (disk0s2). Writes only to --out.
"""
import argparse
import copy
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

APPLE_GUID = "7C436110-AB2A-4BBB-A880-FE41995C9F82"

PHASE1_DISABLE_KEXTS = {
    "AppleIntelCPUPowerManagement.kext",
    "AppleIntelCPUPowerManagementClient.kext",
    "AMFIPass.kext",
    "AppleALC.kext",
    "SimpleHDA.kext",
    "ForbiddenItlwm.kext",
    "ForbiddenItlwm-Tahoe.kext",
    "IntelBluetoothFirmware.kext",
    "IntelBTPatcher.kext",
    "IntelBTPatcher-Tahoe.kext",
    "BlueToolFixup.kext",
    "BTLEAdvFixup.kext",
    "BTLEAdvFixup-Sequoia.kext",
    # Proven macOS 27 WindowServer self-deadlock (ws-sample.txt):
    # VoodooInput emulates Magic Trackpad 2 -> HSTouchHIDService -> TrackpadActuatorStage
    # -> MTActuatorGetSystemActuationsEnabled -> io_hideventsystem_open back into WindowServer
    # before WindowServer's own IOHIDEventSystemOpen has returned.
    # Also disable VoodooPS2Trackpad so ApplePS2Mouse (VoodooPS2Mouse.kext) claims the Elantech
    # touchpad in basic PS/2 relative mouse mode (ApplePS2Elan only reports via VoodooInput).
    "VoodooPS2Controller.kext/Contents/PlugIns/VoodooInput.kext",
    "VoodooPS2Controller.kext/Contents/PlugIns/VoodooPS2Trackpad.kext",
}

HAO_REQUIRED_KEXTS = (
    "CryptexFixup.kext",
    "IntelCommpage.kext",
    "HaoExec.kext",
)

HAO_REQUIRED_BOOTARGS = (
    "-v",
    "keepsyms=1",
    "debug=0x100",
    "watchdog=0",
    "wdt=-1",
    "-no_compat_check",
    "-crypt_force_avx",
    "-lilubetaall",
    "amfi_get_out_of_my_way=1",
    "amfi_force_policy=8",
    "auxKCAtBoot=false",
)


def copy_clean(src: Path, dst: Path):
    if dst.exists():
        if dst.is_dir():
            shutil.rmtree(dst)
        else:
            dst.unlink()
    if src.is_dir():
        shutil.copytree(src, dst)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def find_kext_entry(entries, bundle_path):
    for e in entries:
        if e.get("BundlePath") == bundle_path:
            return e
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--laptop-efi", required=True, help="Path to working Tahoe-EFI/EFI directory")
    ap.add_argument("--hao-efi", required=True, help="Path to assembled target.img ESP EFI directory")
    ap.add_argument("--oc-debug", help="Optional path to OpenCore-1.0.5-DEBUG/X64/EFI for debug binaries")
    ap.add_argument("--ocvalidate", help="Optional path to ocvalidate binary")
    ap.add_argument("--out", required=True, help="Output staging EFI directory (e.g. work/efi-macos27-usb/EFI)")
    ap.add_argument("--phase2", action="store_true", help="Enable Phase 2 Audio (AppleALC + SimpleHDA)")
    ap.add_argument("--wifi-kext", help="Optional Darwin-27 ForbiddenItlwm.kext path to enable Wi-Fi")
    ap.add_argument("--bt", action="store_true", help="Enable Phase 2D Bluetooth (IntelBluetoothFirmware + BlueToolFixup)")
    ap.add_argument("--awdl", action="store_true", help="Enable ForbiddenItlwm-3168 AWDL boot-args for AirDrop")
    args = ap.parse_args()

    laptop = Path(args.laptop_efi).resolve()
    hao = Path(args.hao_efi).resolve()
    out = Path(args.out).resolve()

    if not (laptop / "OC/config.plist").is_file():
        sys.exit(f"ERROR: missing laptop config.plist at {laptop}/OC/config.plist")
    if not (hao / "OC/config.plist").is_file():
        sys.exit(f"ERROR: missing HAO config.plist at {hao}/OC/config.plist")

    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(laptop, out)

    # Replace OpenCore core binaries with OpenCore 1.0.5 (DEBUG if provided, else HAO's 1.0.5 RELEASE)
    oc_src = Path(args.oc_debug).resolve() if args.oc_debug else hao
    for rel in ("BOOT/BOOTx64.efi", "OC/OpenCore.efi", "OC/Drivers/OpenRuntime.efi"):
        src_file = oc_src / rel
        if not src_file.is_file():
            src_file = hao / rel
        if src_file.is_file():
            copy_clean(src_file, out / rel)

    # Copy apfs_aligned.efi + HfsPlus.efi from HAO ESP if present
    for drv in ("apfs_aligned.efi", "HfsPlus.efi"):
        if (hao / "OC/Drivers" / drv).is_file():
            copy_clean(hao / "OC/Drivers" / drv, out / "OC/Drivers" / drv)

    # Copy HAO required kexts (CryptexFixup, bound IntelCommpage, stamped HaoExec)
    for kext in HAO_REQUIRED_KEXTS:
        src_k = hao / "OC/Kexts" / kext
        if not src_k.is_dir():
            sys.exit(f"ERROR: missing required HAO kext {src_k}")
        copy_clean(src_k, out / "OC/Kexts" / kext)

    # Load both configs
    with open(out / "OC/config.plist", "rb") as f:
        cfg = plistlib.load(f)
    with open(hao / "OC/config.plist", "rb") as f:
        hcfg = plistlib.load(f)

    # 1. Merge HAO Kernel > Patch (BootKC-bound kernel repairs + AMFI dyld patch)
    hao_patches = copy.deepcopy(hcfg.get("Kernel", {}).get("Patch", []))
    if not hao_patches:
        sys.exit("ERROR: HAO config.plist has no Kernel.Patch entries!")
    cfg["Kernel"]["Patch"] = hao_patches

    # 2. Merge Kernel > Add: keep laptop order, insert CryptexFixup right after Lilu,
    #    append IntelCommpage + HaoExec (exact HAO entries), disable Phase 1 blocked kexts.
    add = cfg["Kernel"]["Add"]
    hao_add = hcfg["Kernel"]["Add"]

    # Remove any pre-existing copies of HAO kexts before inserting fresh entries
    add = [k for k in add if k.get("BundlePath") not in HAO_REQUIRED_KEXTS]

    # Insert CryptexFixup immediately after Lilu
    cf_entry = find_kext_entry(hao_add, "CryptexFixup.kext")
    if cf_entry is None:
        sys.exit("ERROR: CryptexFixup.kext entry missing from HAO config.plist")
    lilu_idx = next((i for i, k in enumerate(add) if k.get("BundlePath") == "Lilu.kext"), 0)
    add.insert(lilu_idx + 1, copy.deepcopy(cf_entry))

    # Append bound IntelCommpage and stamped HaoExec
    for kname in ("IntelCommpage.kext", "HaoExec.kext"):
        ent = find_kext_entry(hao_add, kname)
        if ent is None:
            sys.exit(f"ERROR: {kname} entry missing from HAO config.plist")
        add.append(copy.deepcopy(ent))

    # Disable kexts not used in Phase 1 (and never enable AppleIntelCPUPowerManagement on KBL)
    for k in add:
        bp = k.get("BundlePath", "")
        if bp in PHASE1_DISABLE_KEXTS:
            k["Enabled"] = False

    if args.phase2:
        for k in add:
            bp = k.get("BundlePath", "")
            if bp == "AppleALC.kext":
                k["Enabled"] = True
            elif bp == "SimpleHDA.kext":
                k["Enabled"] = True
                k["MinKernel"] = "27.0.0"
                k["MaxKernel"] = "27.99.99"

    if args.wifi_kext:
        wifi_src = Path(args.wifi_kext).resolve()
        if not (wifi_src / "Contents/Info.plist").is_file():
            sys.exit(f"ERROR: invalid --wifi-kext bundle at {wifi_src}")
        with open(wifi_src / "Contents/Info.plist", "rb") as f:
            winfo = plistlib.load(f)
        wexe = winfo.get("CFBundleExecutable", "ForbiddenItlwm")
        copy_clean(wifi_src, out / "OC/Kexts/ForbiddenItlwm-Tahoe.kext")
        w_ent = find_kext_entry(add, "ForbiddenItlwm-Tahoe.kext")
        if w_ent is None:
            sys.exit("ERROR: ForbiddenItlwm-Tahoe.kext entry missing from laptop config.plist")
        w_ent["Enabled"] = True
        w_ent["ExecutablePath"] = f"Contents/MacOS/{wexe}"
        w_ent["MinKernel"] = "27.0.0"
        w_ent["MaxKernel"] = "27.99.99"

    if args.bt:
        for bt_kext in ("IntelBluetoothFirmware.kext", "BlueToolFixup.kext"):
            bt_ent = find_kext_entry(add, bt_kext)
            if bt_ent is None:
                sys.exit(f"ERROR: {bt_kext} entry missing from laptop config.plist")
            bt_ent["Enabled"] = True
            bt_ent["MaxKernel"] = ""

    cfg["Kernel"]["Add"] = add

    # 3. Kernel > Quirks: ensure DisableLinkeditJettison=True (needed for Lilu plugins)
    cfg["Kernel"]["Quirks"]["DisableLinkeditJettison"] = True

    # 4. UEFI > Drivers & APFS: include apfs_aligned.efi and match HAO's APFS MinDate/MinVersion (-1/-1)
    hao_apfs_drv = next(
        (d for d in hcfg.get("UEFI", {}).get("Drivers", []) if d.get("Path") == "apfs_aligned.efi"),
        None,
    )
    if hao_apfs_drv and not any(d.get("Path") == "apfs_aligned.efi" for d in cfg["UEFI"]["Drivers"]):
        cfg["UEFI"]["Drivers"].append(copy.deepcopy(hao_apfs_drv))
    cfg["UEFI"]["APFS"]["MinDate"] = -1
    cfg["UEFI"]["APFS"]["MinVersion"] = -1
    cfg["UEFI"]["APFS"]["HideVerbose"] = True

    # 5. Misc > Security & Boot & Debug
    # NOTE: Keep Target=0 and SysReport=False on USB FAT32! Flushing 900+ DEBUG lines to a USB flash
    # drive takes ~25ms/line (~23 seconds of blank screen after "Setup ASCII Output - Success").
    cfg["Misc"]["Security"]["SecureBootModel"] = "Disabled"
    cfg["Misc"]["Security"]["DmgLoading"] = "Any"
    cfg["Misc"]["Security"]["ScanPolicy"] = 0
    cfg["Misc"]["Boot"]["ShowPicker"] = True
    cfg["Misc"]["Boot"]["HideAuxiliary"] = True
    cfg["Misc"]["Boot"]["Timeout"] = 15
    cfg["Misc"]["Debug"]["SysReport"] = False
    cfg["Misc"]["Debug"]["Target"] = 0
    if args.oc_debug:
        cfg["Misc"]["Debug"]["AppleDebug"] = True
        cfg["Misc"]["Debug"]["ApplePanic"] = True
        cfg["Misc"]["Debug"]["DisableWatchDog"] = True

    # 6. NVRAM: adopt HAO csr-active-config & clean Phase 1 boot-args; remove prev-lang:kbd from Add
    nv_add = cfg.setdefault("NVRAM", {}).setdefault("Add", {}).setdefault(APPLE_GUID, {})
    hao_nv = hcfg.get("NVRAM", {}).get("Add", {}).get(APPLE_GUID, {})
    if "csr-active-config" in hao_nv:
        nv_add["csr-active-config"] = hao_nv["csr-active-config"]

    boot_args = list(HAO_REQUIRED_BOOTARGS)
    if args.phase2:
        boot_args.append("shda-lang=en")
    if args.bt:
        boot_args.extend(["-btlfxallowanyaddr", "-btlfxboardid"])
    if args.awdl:
        boot_args.extend([
            "-itlawdlcoexprobe",
            "-itlawdlcoexrx",
            "-itlawdliface",
            "-itlawdlnativeup",
            "-itlawdlcoextx",
            "-itlawdlcoexdata",
            "-itlawdlmitx",
            "-itlawdlelicit",
            "-itlawdlcaps",
        ])
    nv_add["boot-args"] = " ".join(boot_args)
    nv_add.pop("prev-lang:kbd", None)

    # Ensure NVRAM > Delete clears boot-args, csr-active-config, prev-lang:kbd on boot from USB
    nv_del = cfg.setdefault("NVRAM", {}).setdefault("Delete", {}).setdefault(APPLE_GUID, [])
    for key in ("boot-args", "csr-active-config", "prev-lang:kbd"):
        if key not in nv_del:
            nv_del.append(key)

    # Bluetooth NVRAM keys: set cleanly when --bt is enabled; drop in Phase 1
    if args.bt:
        nv_add["bluetoothExternalDongleFailed"] = b"\x00"
        nv_add["bluetoothInternalControllerInfo"] = b"\x00" * 14
    elif not args.phase2:
        nv_add.pop("bluetoothExternalDongleFailed", None)
        nv_add.pop("bluetoothInternalControllerInfo", None)

    with open(out / "OC/config.plist", "wb") as f:
        plistlib.dump(cfg, f, sort_keys=False)

    # Lint with plutil and optionally ocvalidate
    subprocess.run(["plutil", "-lint", str(out / "OC/config.plist")], check=True)
    if args.ocvalidate:
        subprocess.run([args.ocvalidate, str(out / "OC/config.plist")], check=True)

    print(f"Built macOS 27 USB EFI at: {out}")
    print(f"  Kernel.Patch entries: {len(cfg['Kernel']['Patch'])}")
    print(f"  Enabled kexts ({sum(1 for k in cfg['Kernel']['Add'] if k.get('Enabled'))}):")
    for k in cfg["Kernel"]["Add"]:
        if k.get("Enabled"):
            print(f"    + {k['BundlePath']} (Min={k.get('MinKernel','')}, Max={k.get('MaxKernel','')})")
    print(f"  boot-args: {nv_add['boot-args']}")
    print(f"  csr-active-config: {nv_add.get('csr-active-config', b'').hex()}")


if __name__ == "__main__":
    main()

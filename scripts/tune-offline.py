#!/usr/bin/env python3
"""Offline performance tuning for macOS 27 (Golden Gate) on Intel Kaby Lake.

Reversibly disables the heavy background storms proven in unified logs on a
2-core/4-thread Kaby Lake laptop (mediaanalysisd failing Metal shader compiles,
Spotlight indexing, Siri/Apple Intelligence daemons, crash-looping desktop
widgets, and the Phase 1 bluetoothd/BlueTool restart loop), switches Dock
minimize animation to 'scale', and disables temporary Enable-Private-Data
debug logging.

Usage:
  sudo python3 scripts/tune-offline.py tune --data "/Volumes/macOS - Data" [--sys /Volumes/macOS]
  sudo python3 scripts/tune-offline.py undo --data "/Volumes/macOS - Data" [--sys /Volumes/macOS]
  sudo python3 scripts/tune-offline.py enable-bt --data "/Volumes/macOS - Data"
"""
import argparse
import glob
import os
import plistlib
import subprocess
import sys
from pathlib import Path

# Always kept disabled (set by upstream HAO image)
PROJECT_OFF = {
    "com.apple.modelmanagerd",
    "com.apple.modelcatalogd",
    "com.apple.prngseedd",
}

# Heavy background / AI / indexing daemons that thrash CPU, GPU, and disk on KBL
TUNE_OFF = [
    "com.apple.mediaanalysisd",
    "com.apple.photoanalysisd",
    "com.apple.assistantd",
    "com.apple.Siri.agent",
    "com.apple.siriknowledged",
    "com.apple.siriinferenced",
    "com.apple.siriactionsd",
    "com.apple.assistant_service",
    "com.apple.intelligenceplatformd",
    "com.apple.intelligencecontextd",
    "com.apple.generativeexperiencesd",
    "com.apple.knowledgeconstructiond",
    "com.apple.suggestd",
    "com.apple.parsecd",
    "com.apple.triald",
    "com.apple.duetexpertd",
    "com.apple.corespotlightd",
    "com.apple.spotlightknowledged",
    "com.apple.spotlightknowledged.updater",
    "com.apple.findmy.findmylocateagent",
    "com.apple.findmylocateagent",
    "com.apple.icloud.findmydeviced",
    "com.apple.findmymacmessenger",
]

# Phase 1 BT crash-loop daemons (re-enabled in Phase 2 via `enable-bt` or `undo`)
BT_OFF = [
    "com.apple.bluetoothd",
    "com.apple.BlueTool",
    "com.apple.audioaccessoryd",
]

SCAN_PROGRAM_SUBSTRINGS = (
    "Siri AI",
    "visualintelligenced",
    "sirittsd",
    "chronod",
    "searchpartyuseragent",
    "spotlightknowledged",
    "corespotlightd",
    "mediaanalysisd",
)


def load_plist(path: Path) -> dict:
    if path.exists():
        with open(path, "rb") as f:
            return plistlib.load(f)
    return {}


def dump_plist(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        plistlib.dump(data, f, fmt=plistlib.FMT_BINARY)


def discover_sys_labels(sysroot: Path) -> list[str]:
    found = set()
    if not sysroot.is_dir():
        return []
    subdirs = (
        "System/Library/LaunchDaemons",
        "System/Library/LaunchAgents",
        "Library/Apple/System/Library/LaunchDaemons",
        "Library/Apple/System/Library/LaunchAgents",
    )
    for sub in subdirs:
        for pp in glob.glob(str(sysroot / sub / "*.plist")):
            try:
                pl = plistlib.load(open(pp, "rb"))
            except Exception:
                continue
            prog = " ".join(
                [str(pl.get("Program", ""))]
                + [str(x) for x in pl.get("ProgramArguments", [])]
            )
            lbl = pl.get("Label")
            if lbl and any(t in prog for t in SCAN_PROGRAM_SUBSTRINGS):
                found.add(lbl)
    return sorted(found)


def find_users(data: Path) -> list[tuple[str, int]]:
    users = []
    for p in sorted((data / "private/var/db/dslocal/nodes/Default/users").glob("*.plist")):
        try:
            rec = load_plist(p)
        except Exception:
            continue
        uids = [int(u) for u in rec.get("uid", []) if str(u).isdigit()]
        names = rec.get("name", [])
        if uids and names and uids[0] >= 500:
            users.append((names[0], uids[0]))
    return users


def edit_disabled_plist(path: Path, labels: list[str], disable: bool):
    d = load_plist(path)
    for lbl in labels:
        if disable:
            d[lbl] = True
        elif lbl not in PROJECT_OFF:
            d.pop(lbl, None)
    dump_plist(path, d)
    os.chown(path, 0, 0)
    os.chmod(path, 0o644)


def main():
    if os.geteuid() != 0:
        sys.exit("ERROR: run with sudo.")

    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("tune", "undo", "enable-bt"))
    ap.add_argument("--data", default="/Volumes/macOS - Data")
    ap.add_argument("--sys", default="/Volumes/macOS")
    # WARNING: Never disable bluetoothd/audioaccessoryd by default on macOS 27!
    # When com.apple.bluetoothd is disabled, coreaudiod (com.apple.BTAudioHALPlugin.xpc)
    # and ContextStoreAgent (com.apple.server.bluetooth.general.xpc) spin in a zero-backoff
    # XPC lookup loop (~3,600 lookups/sec = 433k launchd log lines per 2 min), pinning
    # launchd (39% CPU) + logd (17% CPU) + coreaudiod (7% CPU) = 63% total idle CPU!
    ap.add_argument("--disable-bt", action="store_true", help="NOT recommended: also disable bluetoothd/BlueTool/audioaccessoryd")
    args = ap.parse_args()

    data = Path(args.data)
    sysroot = Path(args.sys)
    if not (data / "private/var/db").is_dir():
        sys.exit(f"ERROR: Golden Gate Data volume not found at {data}")

    users = find_users(data)
    uids = sorted({u for _, u in users}) or [501]
    ld = data / "private/var/db/com.apple.xpc.launchd"
    ld.mkdir(parents=True, exist_ok=True)
    plist_paths = [ld / "disabled.plist"] + [ld / f"disabled.{u}.plist" for u in uids]

    if args.action == "enable-bt":
        for pp in plist_paths:
            edit_disabled_plist(pp, BT_OFF, disable=False)
        subprocess.run(["sync"], check=False)
        print(f"Re-enabled Bluetooth daemons ({', '.join(BT_OFF)}) for uids {uids}.")
        return

    extra = discover_sys_labels(sysroot)
    labels = list(dict.fromkeys(list(PROJECT_OFF) + TUNE_OFF + extra + (BT_OFF if args.disable_bt else [])))
    disable = args.action == "tune"

    print(f"Discovered {len(extra)} labels from {sysroot}: {', '.join(extra) or '(none)'}")
    for pp in plist_paths:
        edit_disabled_plist(pp, labels, disable=disable)

    # User UI preferences: hide crash-looping widgets + lighter Dock scale minimize effect
    for uname, uid in users:
        prefs = data / "Users" / uname / "Library/Preferences"
        if not prefs.is_dir():
            continue

        wm_path = prefs / "com.apple.WindowManager.plist"
        wm = load_plist(wm_path)
        for key in ("StandardHideWidgets", "StageManagerHideWidgets"):
            if disable:
                wm[key] = True
            else:
                wm.pop(key, None)
        dump_plist(wm_path, wm)
        os.chown(wm_path, uid, 20)
        os.chmod(wm_path, 0o600)

        dock_path = prefs / "com.apple.dock.plist"
        dock = load_plist(dock_path)
        if disable:
            dock["mineffect"] = "scale"
        else:
            dock.pop("mineffect", None)
        dump_plist(dock_path, dock)
        os.chown(dock_path, uid, 20)
        os.chmod(dock_path, 0o600)

    # Spotlight indexing marker + best-effort mdutil (bounded timeout for nobrowse APFS volumes)
    marker = data / ".metadata_never_index"
    if disable:
        marker.touch()
        os.chown(marker, 0, 0)
        os.chmod(marker, 0o644)
        try:
            subprocess.run(["mdutil", "-i", "off", str(data)], check=False, timeout=5)
        except subprocess.TimeoutExpired:
            print("Note: mdutil timed out (normal for nobrowse Data volume); .metadata_never_index is set.")
    else:
        if marker.exists():
            marker.unlink()
        try:
            subprocess.run(["mdutil", "-i", "on", str(data)], check=False, timeout=5)
        except subprocess.TimeoutExpired:
            print("Note: mdutil timed out; .metadata_never_index removed.")

    # Remove temporary Enable-Private-Data debug logging plist when tuning
    log_plist = data / "Library/Preferences/Logging/com.apple.system.logging.plist"
    if disable and log_plist.exists():
        log_plist.unlink()
        print(f"Removed temporary private logging plist: {log_plist}")

    subprocess.run(["sync"], check=False)
    print(f"Action '{args.action}' complete for users {users} ({len(labels)} launchd labels).")


if __name__ == "__main__":
    main()

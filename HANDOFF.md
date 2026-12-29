# Handoff: macOS 27 (Golden Gate `26B131`) on Intel Kaby Lake

**Status:** Parked as of **2026-12-29** — initial goal exceeded (booting Apple-Silicon-only macOS 27.2.1 on Core i3-7020U / Intel HD 620 with hardware Metal, Liquid Glass, Safari YouTube, Audio, Ethernet, Intel 3168 Wi-Fi + AWDL, Bluetooth 4.2 + single-instance LE advertising, and working iPhone → Mac AirDrop).

macOS 27 on a 2C/4T Kaby Lake laptop is an experimental proof-of-concept rather than a daily driver, so work is paused cleanly here until upstream HAO / Hackintosh tooling evolves further.

---

## Current Bare-Metal State

- **OS:** macOS 27.2.1 ("Golden Gate", build `26B131`, Darwin `27.2.0`, `xnu-13432.41.4~25/RELEASE_X86_64`)
- **APFS Container:** Dedicated NVMe container (`disk0s2` -> `disk1`: `disk1s1` = `macOS - Data`, `disk1s2` = `macOS`). Internal Sequoia (`disk0s1`) and internal triple-boot GRUB EFI (`disk0s3`) are completely untouched.
- **Boot method:** External USB stick FAT32 EFI partition (OpenCore 1.0.5 RELEASE, `Target = 0`, `SysReport = False`). Unplug USB to boot Sequoia / Linux / Windows normally.
- **Active blessed APFS snapshot on `disk1s2`:**
  - `7A27C25C-E759-448E-BAAF-48B7A9DD70C0` (`XID: 678526`) — includes:
    - `hao-runtime` `d25585f7` + `patches/hao-runtime-d25585f7-stackargs.patch` + `patches/hao-runtime-d25585f7-sfprocess.patch` at `/usr/lib/hao/libhao.dylib`
    - Patched `bluetoothd` (`scripts/patch-bluetoothd-single-adv.py`) at `/usr/sbin/bluetoothd`
    - 956 `.aot` caches generated via `hao aot`
    - Tahoe `25G342` KBL Metal/GL drivers + `IO80211Tahoe.dylib` compat wrapper
    - `LE.SupportsMultipleAdvertising = NO` in `/Library/Preferences/com.apple.MobileBluetooth.debug.plist`
- **Previous known-good rollback snapshot:**
  - `C044F22E-C2CB-4520-A52D-C7561A30914D` (`XID: 8787`) — pre-`bluetoothd` & pre-`_SFProcessCanShareURL` patch (working iPhone → Mac AirDrop)
- **Local backups (gitignored under `work/backups/`):**
  - `bluetoothd.26B131.orig`
  - `libhao.dylib.d25585f7-pre-stackargs`
  - `libhao.dylib.d25585f7-pre-sfprocess`

---

## Verified Working Matrix

| Feature | Status | Notes |
|---|---|---|
| Boot via external USB OpenCore | Working | Instant picker; full Shut Down (~5s) → Power On recommended when switching OS so Intel 3168 resets cleanly |
| Intel HD 620 HW Metal / Liquid Glass | Working | `AppleIntelKBLGraphicsMTLDriver` + `AppleIntelKBLGraphicsGLDriver` from Tahoe `25G342` |
| Video playback (local + Safari YouTube) | Working | Smooth playback on both |
| Idle CPU / thermals | Working | Cool idle (`bluetoothd` kept enabled to avoid 63% `launchd` XPC storm) |
| Audio (`AppleALC` + `SimpleHDA`) | Working | `layout-id = 1` |
| Ethernet (`RealtekRTL8111`) | Working | |
| Wi-Fi + AWDL (`Intel AC 3168`) | Working | `ForbiddenItlwm-GG27.kext` + `IO80211Tahoe.dylib` |
| Bluetooth 4.2 (`Intel 8087:0aa7`) | Working | `IntelBluetoothFirmware 2.4.0` + `BlueToolFixup 2.7.2` + `-btlfxallowanyaddr -btlfxboardid` |
| AirDrop: iPhone → Mac | Working | Discovery + full file transfer confirmed |
| AirDrop: Mac → iPhone | Discovery works; send stalls | Mac discovers iPhone cleanly; transfer spins indefinitely on iPhone until cancelled |
| Window dragging / animations | Usable | Close to Tahoe, not 120 Hz; better with external-only display |
| Multitouch trackpad (`VoodooInput`) | Disabled | Disabled to prevent macOS 27 `WindowServer` `IOHIDEventSystemOpen` deadlock (`VoodooPS2Mouse` used instead) |

---

## Where We Left Off (If Revisiting Later)

### 1. Mac → iPhone AirDrop transfer stall
- **What changed on the last test:** After applying `scripts/patch-bluetoothd-single-adv.py` and `patches/hao-runtime-d25585f7-sfprocess.patch`, the Mac successfully discovered the iPhone in AirDrop (confirming BLE Type 5 single-instance advertising + AWDL browse both work). Sending a file initiated on the iPhone, but the progress spinner on the iPhone never completed.
- **How to diagnose immediately if picked back up:**
  1. From Sequoia, read the last Golden Gate boot's unified log from `/Volumes/macOS - Data/private/var/db/diagnostics/Persist/` (copy to `/tmp` as a `.logarchive` and run `/usr/bin/log show`) and check `/Volumes/macOS - Data/Library/Logs/DiagnosticReports/` for any new `sharingd` / `AirDrop` / `wifip2pd` `.ips` crash reports.
  2. Filter `sharingd` for `Send StateMachine`, `Ask`, `Upload`, `NWError`, `QUIC`, `HTTP`, and `awdl0` during the send attempt.
  3. Likely suspects:
     - Another HAO ABI/bridge bug in `sharingd`'s AirDrop **Send** path (either Swift calling convention or an `aggspi_gen.inc` entry, similar to the `AskRequest` >16-stackarg and `_SFProcessCanShareURL` bugs we fixed), **or**
     - AWDL TX / QUIC / HTTP upload stalling on `ForbiddenItlwm-GG27` (check `ForbiddenItlwm` TX stats or `NWError -65553` / socket reset in `sharingd`).

### 2. Upstream HAO updates
- Check [`lythka/hao`](https://github.com/lythka/hao) for newer `hao-runtime` commits (frame pacing / WindowServer / Swift ABI fixes) and whether `patches/hao-runtime-d25585f7-stackargs.patch` or `patches/hao-runtime-d25585f7-sfprocess.patch` have been fixed upstream.

### 3. `VoodooInput` / Multitouch Trackpad
- If `VoodooInput.kext` is ever fixed upstream (or patched to skip/defer `MTActuatorGetSystemActuationsEnabled` during `WindowServer`'s initial `IOHIDEventSystemOpen`), re-enabling `VoodooInput` + `VoodooPS2Trackpad` would restore full multitouch gestures.

### 4. Reclaiming NVMe space (if ever needed)
- Because Golden Gate lives in its own APFS container (`disk0s2`) and boots exclusively from the external USB EFI, removing it cleanly later only requires deleting `disk0s2` in Disk Utility / `diskutil apfs deleteContainer` and resizing Sequoia (`disk0s1`) if desired — Sequoia and the internal triple-boot EFI (`disk0s3`) remain completely unaffected.

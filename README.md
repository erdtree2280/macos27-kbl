# macOS 27 (Golden Gate) on Intel Kaby Lake Laptop (`macos27-kbl`)

Build scripts, patches, and bring-up notes for running **macOS 27.2.1 ("Golden Gate", build `26B131`, Darwin `27.2.0`)** on an **Intel Core i3-7020U (7th Gen Kaby Lake) laptop with Intel HD Graphics 620** — built entirely from macOS 15.8.5 Sequoia on the same machine via QEMU/HVF without requiring an Apple Silicon Mac or macOS 26 installed on bare metal.

> **Current Status (Parked — 2026-12-29):** Full hardware-accelerated desktop (Intel HD 620 Metal / Liquid Glass), cool idle CPU, Safari YouTube playback, Audio, Ethernet, Intel 3168 Wi-Fi + AWDL, Bluetooth 4.2 + single-instance LE advertising, and **iPhone → Mac AirDrop** all working on bare metal. **Mac → iPhone AirDrop** detects the iPhone cleanly, with transfer completion left open for a future revisit. See [`HANDOFF.md`](HANDOFF.md) for where we left off.

## What Works & Known Issues

| Area | Status | Notes |
|---|---|---|
| Kernel & HAO runtime (`26B131`) | **Working** | Darwin `27.2.0`, `IntelCommpage`, `HaoExec`, `CryptexFixup`, `hao-runtime` `d25585f7` + local Swift stackargs & `_SFProcessCanShareURL` fixes, 956 `.aot` caches |
| Intel HD Graphics 620 (`8086:5916`) | **Working** | Hardware Metal (`AppleIntelKBLGraphicsMTLDriver` + `AppleIntelKBLGraphicsGLDriver` extracted from Tahoe `25G342` dyld cache, deep ad-hoc signed, `libMTLIGCCompilerPlugin.dylib` relabeled `x86_64h -> x86_64`) |
| Liquid Glass & Video (Local + Safari YouTube) | **Working** | Local video and Safari YouTube playback both work smoothly |
| Idle CPU & Thermals | **Working** | Cool idle after keeping `bluetoothd` enabled (eliminated 63% idle `launchd` XPC storm) + `hao-runtime` `d25585f7` + offline background daemon tuning |
| Window drag / minimize / maximize | **Usable (not 120 Hz)** | Major improvement after `hao-runtime` `d25585f7` and fixing the `bluetoothd` XPC storm; close to Tahoe, noticeably smoother with external-only display |
| Audio (`AppleALC` + `SimpleHDA`) | **Working** | `Lilu -> AppleALC -> SimpleHDA` (`layout-id = 1`) |
| Ethernet (`RealtekRTL8111`) | **Working** | Loaded cleanly from Phase 1 |
| Wi-Fi (`Intel Wireless-AC 3168`, `8086:24fb`) | **Working** | `ForbiddenItlwm-GG27.kext` (`patches/forbiddenitlwm-darwin27.patch`) + `IO80211Tahoe.dylib` compat wrapper (`patches/io80211-tahoe-compat/`) |
| Bluetooth (`Intel BT 4.2`, `8087:0aa7`) | **Working** | `IntelBluetoothFirmware 2.4.0` + `BlueToolFixup 2.7.2` + `-btlfxallowanyaddr -btlfxboardid` + `LE.SupportsMultipleAdvertising = NO` + `bluetoothd` single-instance `advInterval` patch |
| AirDrop — iPhone → Mac | **Working** | Discovery + full file transfer confirmed on bare metal |
| AirDrop — Mac → iPhone | **Partial (Parked)** | Mac detects iPhone over BLE Type 5 + AWDL; file transfer stalls on the iPhone loading spinner (see [`HANDOFF.md`](HANDOFF.md)) |
| Built-in Keyboard & Pointer | **Working (basic)** | `VoodooPS2Keyboard` + `VoodooPS2Mouse` (PS/2 mouse mode; `VoodooInput` disabled due to macOS 27 `WindowServer` deadlock below) |
| Multitouch Trackpad (`VoodooInput`) | **Disabled** | Disabled to avoid `WindowServer` `IOHIDEventSystemOpen` self-deadlock on macOS 27 |

## Key Technical Breakthroughs Solved Here

1. **`WindowServer` Self-Deadlock with `VoodooInput.kext` on macOS 27:**
   - `WindowServer` main thread blocks in `IOHIDEventSystemOpen -> IOHIDSessionOpen` waiting on its HID worker thread, while that worker matches `VoodooInput.kext`'s emulated Magic Trackpad 2 (`MTActuatorGetSystemActuationsEnabled -> io_hideventsystem_open`) and makes a synchronous Mach RPC back to `WindowServer`.
   - Fix: Disable `VoodooInput.kext` and `VoodooPS2Trackpad.kext` so `VoodooPS2Mouse.kext` drives the touchpad in PS/2 mode.

2. **Xcode 26.3 (`Apple clang 17.0.0`) Relocation Bug in `codeid_carrier.py` & `hao-runtime` SDK Fixes:**
   - Clang 17 emits `X86_64_RELOC_SUBTRACTOR` + non-extern `X86_64_RELOC_UNSIGNED` with target addresses stored directly in the field (`patches/codeid_carrier-clang17.patch`).
   - Added Xcode 26.3 SDK compatibility patch for building `hao-runtime` `d25585f7` from Sequoia (`patches/hao-runtime-d25585f7-xcode26.patch`).

3. **Cache-Only Tahoe `25G342` Kaby Lake Metal & OpenGL Userspace Drivers:**
   - Extracted `AppleIntelKBLGraphicsMTLDriver` and `AppleIntelKBLGraphicsGLDriver` from Tahoe's `dyld_shared_cache_x86_64h` with `cache_dylib.py`, relabeled `libMTLIGCCompilerPlugin.dylib` (`x86_64h -> x86_64`), deep ad-hoc signed both bundles, installed HAO's SkyLight Dock/Option unit, and swapped `iconservicesagent` with Apple-signed Tahoe `25G342` `x86_64` (`scripts/apply-kbl-fixes.sh`).

4. **Intel 3168 Wi-Fi + AWDL on Darwin 27 (`26B131`):**
   - Ported `ForbiddenItlwm-3168` to Darwin 27 (`patches/forbiddenitlwm-darwin27.patch`, including `26B131` build guard support) and built an `IO80211` Tahoe `25G342` compatibility wrapper (`patches/io80211-tahoe-compat/`) so `airportd` / `wifip2pd` / `awdl0` operate cleanly on `26B131`.

5. **HAO Runtime Fixes for AirDrop (`sharingd`):**
   - **>16 Swift stack arguments (`patches/hao-runtime-d25585f7-stackargs.patch`):** `SFAirDropReceive.AskRequest.init(...)` passes 32 8-byte aligned stack words; `sitepack_scan` previously returned `0` for aligned slots, causing `native_call` to fall back to 16 slots and crash `sharingd` with `SIGBUS` in `swift_retain(&_unknown_import_sitepack)`. Fixing this enabled full iPhone → Mac AirDrop transfers.
   - **Reversed `_SFProcessCanShareURL` signature (`patches/hao-runtime-d25585f7-sfprocess.patch`):** Fixed `src/aggspi_gen.inc` from `"B" AUDIT_TOKEN "^v"` to `"B^v" AUDIT_TOKEN`, fixing a `SIGSEGV` in `SFProcessCanShareURL` when opening Share Sheet → AirDrop.

6. **`bluetoothd` Single-Instance Legacy LE Advertising Bug (`26B131`):**
   - Under `LE.SupportsMultipleAdvertising = NO` (`numOfInstances = 1`, required on Bluetooth 4.2 controllers without extended advertising), `LeBroadcaster::buildAdvParams` remapped `session->instance` to `0` for payload packing but wrote `advInterval[instance]` to slot `1`, leaving `advInterval[0] = 0x4000` and failing every AirDrop Type 5 broadcast with `result 101` (`0x65`) when no iCloud connectable instance-0 session was active.
   - Fixed via [`scripts/patch-bluetoothd-single-adv.py`](scripts/patch-bluetoothd-single-adv.py), enabling `Advertising(2) stack:ON` and Mac → iPhone AirDrop discovery.

7. **USB FAT32 OpenCore Blank Screen Delay (~23s) & Setup Assistant Language Picker Hang:**
   - OpenCore 1.0.5 RELEASE with `Debug > Target = 0` and `SysReport = False` gives an instant boot picker.
   - [`scripts/setup-offline-user.py`](scripts/setup-offline-user.py) creates the admin user offline on `/Volumes/macOS - Data` and bypasses Setup Assistant cleanly.

## Safety & Boot Design

- **Internal ESP stays untouched** (triple-boot GRUB + Sequoia/Linux/Windows).
- **Golden Gate boots strictly from an external USB stick's EFI partition.** Unplugging the USB returns immediately to Sequoia/Linux/Windows.
- **Dedicated APFS container** on NVMe (`disk0s2`), separate from Sequoia (`disk0s1`).

## Target Hardware

| Component | Hardware | Notes |
|---|---|---|
| CPU | Intel Core i3-7020U @ 2.30 GHz (Kaby Lake, 2C/4T) | SSE4.2, POPCNT, AVX2, BMI2, VMX (`kern.hv_support = 1`) |
| iGPU | Intel HD Graphics 620 (`8086:5916`) | `AAPL,ig-platform-id = 00001b59`, eDP 1366x768 + HDMI 1080p@120Hz |
| RAM | 16 GB | |
| Storage | Samsung NVMe (`144d:a809`, 500 GB) | `NVMeFix.kext` |
| Ethernet | Realtek RTL8111/8168 (`10ec:8168`) | `RealtekRTL8111.kext` |
| Wi-Fi | Intel Wireless-AC 3168 (`8086:24fb`) | `ForbiddenItlwm-GG27.kext` + `IO80211Tahoe.dylib` |
| Bluetooth | Intel BT 4.2 (`8087:0aa7`) | `IntelBluetoothFirmware 2.4.0` + `BlueToolFixup 2.7.2` + single-instance adv patch |
| Audio | HDA (`layout-id = 1`) | `Lilu -> AppleALC -> SimpleHDA` |
| SMBIOS | `MacBookPro14,1` | |

## Repository Layout

- [`HANDOFF.md`](HANDOFF.md) — snapshot of where the project was parked and how to resume
- [`scripts/check-env.sh`](scripts/check-env.sh) — read-only host environment & disk space preflight
- [`scripts/register-inputs.py`](scripts/register-inputs.py) — register & hash-verify local HAO pipeline inputs
- [`scripts/apply-kbl-fixes.sh`](scripts/apply-kbl-fixes.sh) — offline KBL Metal/GL driver install, signing, `libMTLIGCCompilerPlugin` relabel, SkyLight unit, `iconservicesagent` swap, and APFS snapshot bless
- [`scripts/build-usb-efi.py`](scripts/build-usb-efi.py) — merge laptop OpenCore EFI + HAO assembled ESP into a safe USB-only EFI (`--phase2`, `--wifi-kext`, `--phase2d-bt`)
- [`scripts/setup-offline-user.py`](scripts/setup-offline-user.py) — offline admin account creation + Setup Assistant bypass
- [`scripts/tune-offline.py`](scripts/tune-offline.py) — reversible offline performance tuning for Golden Gate
- [`scripts/patch-bluetoothd-single-adv.py`](scripts/patch-bluetoothd-single-adv.py) — build-verified `26B131` `bluetoothd` single-instance `advInterval` patcher
- [`patches/codeid_carrier-clang17.patch`](patches/codeid_carrier-clang17.patch) — Xcode 26.3 / clang 17 relocation fix for `codeid_carrier.py`
- [`patches/hao-runtime-d25585f7-xcode26.patch`](patches/hao-runtime-d25585f7-xcode26.patch) — Xcode 26.3 SDK build fix for `hao-runtime`
- [`patches/hao-runtime-d25585f7-stackargs.patch`](patches/hao-runtime-d25585f7-stackargs.patch) — >16 Swift stack-argument fix (`sharingd` AirDrop Receive `SIGBUS`)
- [`patches/hao-runtime-d25585f7-sfprocess.patch`](patches/hao-runtime-d25585f7-sfprocess.patch) — `_SFProcessCanShareURL` signature fix (Share Sheet `SIGSEGV`)
- [`patches/forbiddenitlwm-darwin27.patch`](patches/forbiddenitlwm-darwin27.patch) — Darwin 27 / `26B131` AWDL port for `ForbiddenItlwm-3168`
- [`patches/io80211-tahoe-compat/`](patches/io80211-tahoe-compat/) — Tahoe `25G342` `IO80211` compatibility wrapper for `26B131`
- [`docs/HARDWARE-AND-EFI.md`](docs/HARDWARE-AND-EFI.md) — baseline hardware & OpenCore delta checklist
- [`docs/BUILD-PLAN.md`](docs/BUILD-PLAN.md) — phased build, deployment, and bring-up plan

## Credits & Upstream Projects

- [`lythka/hao`](https://github.com/lythka/hao) — HAO runtime, patches, and Golden Gate x86_64 assembly pipeline
- [`kgp-macPro/HAO-X299`](https://github.com/kgp-macPro/HAO-X299) — Intel-only QEMU/HVF build workflow and `26B131` pins
- [`Litemint09/HaoPatcher-HP-Prodesk-400-G3-Mini`](https://github.com/Litemint09/HaoPatcher-HP-Prodesk-400-G3-Mini) — Kaby Lake iGPU fixes, offline diagnostics, and Setup Assistant user bypass reference
- [`nullmoth/liberator`](https://github.com/nullmoth/liberator) — Golden Gate research reference

# macOS 27 (Golden Gate) on Intel Kaby Lake Laptop (`macos27-kbl`)

Build scripts, patches, and bring-up notes for running **macOS 27.2.1 ("Golden Gate", build `26B131`, Darwin `27.2.0`)** on an **Intel Core i3-7020U (7th Gen Kaby Lake) laptop with Intel HD Graphics 620** — built entirely from macOS 15.8.5 Sequoia on the same machine via QEMU/HVF without requiring an Apple Silicon Mac or macOS 26 installed on bare metal.

> **Current Status: Booting to full desktop with hardware-accelerated Intel HD 620 Metal / Liquid Glass (`AppleIntelKBLGraphicsMTLDriver`), `hao aot` completed, and local video playback working!**

## What Works & Known Issues

| Area | Status | Notes |
|---|---|---|
| Kernel & HAO runtime (`26B131`) | **Working** | Darwin `27.2.0`, `IntelCommpage`, `HaoExec`, `CryptexFixup`, `hao aot` completed |
| Intel HD Graphics 620 (`8086:5916`) | **Working** | Hardware Metal (`AppleIntelKBLGraphicsMTLDriver` + `AppleIntelKBLGraphicsGLDriver` extracted from Tahoe `25G342` dyld cache, deep ad-hoc signed, `libMTLIGCCompilerPlugin.dylib` relabeled `x86_64h -> x86_64`) |
| Liquid Glass & Local Video | **Working** | Smooth Liquid Glass rendering and local video playback |
| Ethernet (`RealtekRTL8111`) | **Working** | Loaded cleanly in Phase 1 |
| Built-in Keyboard & Pointer | **Working (basic)** | `VoodooPS2Keyboard` + `VoodooPS2Mouse` (PS/2 mouse mode; `VoodooInput` disabled due to macOS 27 `WindowServer` deadlock below) |
| Window drag / minimize / maximize | **Laggy / stuttering** | App internals run smoothly; investigating `MenuBarAgent` CPU / `AGPM` / shader cache / frame pacing |
| Safari YouTube playback | **Not working** | Local video works; Safari web video fails (other browsers untested) |
| Multitouch Trackpad (`VoodooInput`) | **Phase 2 (WIP)** | Disabled in Phase 1 to fix `WindowServer` deadlock |
| Audio (`AppleALC` + `SimpleHDA`) | **Phase 2** | Ready to enable via `scripts/build-usb-efi.py --phase2` |
| Wi-Fi / AirDrop (`Intel 3168`) | **Phase 2** | Planned with `ForbiddenItlwm-3168` |
| Bluetooth (`Intel 8087:0aa7`) | **Phase 2** | Planned with `IntelBluetoothFirmware` + `BlueToolFixup` + `tahoe-btle` |

## Key Technical Breakthroughs Solved Here

1. **`WindowServer` Self-Deadlock with `VoodooInput.kext` on macOS 27 (Root-Caused & Fixed):**
   - Symptom: Kernel and GPU drivers load cleanly, then boot hangs indefinitely on verbose console with zero panics.
   - Root cause (captured via `sample WindowServer`): `WindowServer` main thread blocks in `IOHIDEventSystemOpen -> IOHIDSessionOpen` waiting on the HID session worker thread, while that worker thread matches `VoodooInput.kext`'s emulated Magic Trackpad 2 (`HSTouchHIDService -> TrackpadActuatorStage -> MTActuatorGetSystemActuationsEnabled -> io_hideventsystem_open`), making a synchronous Mach RPC back to `WindowServer` before `IOHIDEventSystemOpen` has returned.
   - Fix: Disable `VoodooInput.kext` and `VoodooPS2Trackpad.kext` in `Kernel > Add` so `VoodooPS2Mouse.kext` drives the Elantech touchpad in standard PS/2 mode while keeping `VoodooPS2Keyboard.kext` active.

2. **Xcode 26.3 (`Apple clang 17.0.0`) Relocation Bug in `codeid_carrier.py`:**
   - Symptom: `idlist.o: no section holds 0x1c68` during `codeid-carrier` assembly inside the Recovery VM.
   - Root cause: Clang 17 emits `X86_64_RELOC_SUBTRACTOR` + non-extern `X86_64_RELOC_UNSIGNED` with the target object address stored directly in the field instead of `T - S`.
   - Fix: [`patches/codeid_carrier-clang17.patch`](patches/codeid_carrier-clang17.patch).

3. **Cache-Only Tahoe `25G342` Kaby Lake Metal & OpenGL Userspace Drivers:**
   - Upstream `intel-donors.json` does not extract `AppleIntelKBLGraphicsMTLDriver` or `AppleIntelKBLGraphicsGLDriver` from Tahoe's `dyld_shared_cache_x86_64h`.
   - Extracted both cache-only Mach-O executables with HAO's `cache_dylib.py` (`0` structural errors), relabeled `libMTLIGCCompilerPlugin.dylib` (`x86_64h -> x86_64`), deep ad-hoc signed both bundles, installed HAO's SkyLight Dock/Option unit, swapped `iconservicesagent` with Apple-signed Tahoe `25G342` `x86_64`, and blessed a new APFS root snapshot (`scripts/apply-kbl-fixes.sh`).

4. **USB FAT32 OpenCore Blank Screen Delay (~23s):**
   - `Misc > Debug > Target = 67` + `SysReport = True` flushes 900+ lines synchronously to slow USB flash (~25 ms/line). Switching to OpenCore 1.0.5 RELEASE with `Target = 0` and `SysReport = False` gives an instant boot picker.

5. **Setup Assistant Language Picker Hang:**
   - Selecting English in Setup Assistant spins indefinitely. [`scripts/setup-offline-user.py`](scripts/setup-offline-user.py) creates the admin user offline on `/Volumes/macOS - Data` (optionally cloning only the `SALTED-SHA512-PBKDF2` hash from the host macOS user), writes `.AppleSetupDone` + `com.apple.SetupAssistant.plist`, and optionally enables SSH so Golden Gate boots straight to the login screen.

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
| Wi-Fi | Intel Wireless-AC 3168 (`8086:24fb`) | Phase 2 |
| Bluetooth | Intel BT 4.2 (`8087:0aa7`) | Phase 2 |
| Audio | HDA (`layout-id = 1`) | Phase 2 (`Lilu -> AppleALC -> SimpleHDA`) |
| SMBIOS | `MacBookPro14,1` | |

## Repository Layout

- [`scripts/check-env.sh`](scripts/check-env.sh) — read-only host environment & disk space preflight
- [`scripts/register-inputs.py`](scripts/register-inputs.py) — register & hash-verify local HAO pipeline inputs
- [`scripts/apply-kbl-fixes.sh`](scripts/apply-kbl-fixes.sh) — offline KBL Metal/GL driver install, signing, `libMTLIGCCompilerPlugin` relabel, SkyLight unit, `iconservicesagent` swap, and APFS snapshot bless
- [`scripts/build-usb-efi.py`](scripts/build-usb-efi.py) — merge laptop OpenCore EFI + HAO assembled ESP into a safe USB-only EFI (`--phase2` for Audio)
- [`scripts/setup-offline-user.py`](scripts/setup-offline-user.py) — offline admin account creation + Setup Assistant bypass
- [`patches/codeid_carrier-clang17.patch`](patches/codeid_carrier-clang17.patch) — Xcode 26.3 / clang 17 relocation fix for `codeid_carrier.py`
- [`docs/HARDWARE-AND-EFI.md`](docs/HARDWARE-AND-EFI.md) — baseline hardware & OpenCore delta checklist
- [`docs/BUILD-PLAN.md`](docs/BUILD-PLAN.md) — phased build, deployment, and bring-up plan

## Credits & Upstream Projects

- [`lythka/hao`](https://github.com/lythka/hao) — HAO runtime, patches, and Golden Gate x86_64 assembly pipeline
- [`kgp-macPro/HAO-X299`](https://github.com/kgp-macPro/HAO-X299) — Intel-only QEMU/HVF build workflow and `26B131` pins
- [`Litemint09/HaoPatcher-HP-Prodesk-400-G3-Mini`](https://github.com/Litemint09/HaoPatcher-HP-Prodesk-400-G3-Mini) — Kaby Lake iGPU fixes, offline diagnostics, and Setup Assistant user bypass reference
- [`nullmoth/liberator`](https://github.com/nullmoth/liberator) — Golden Gate research reference

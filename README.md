# macOS 27 (Golden Gate) on Kaby Lake Laptop (`macos27-kbl`)

Project workspace for building, booting, and bringing up **macOS 27.2.1 (`26B131`, Darwin 27.2.0)** on an Intel Kaby Lake laptop using **Track A**: the HAO (`lythka/hao` + `kgp-macPro/HAO-X299` Intel-only build path) pipeline plus Kaby Lake iGPU fixes (`HaoPatcher-HP-Prodesk-400-G3-Mini`).

## Safety & Boot Design

- **Internal ESP (`disk0s2`) stays untouched.** It hosts GRUB + OpenCore for triple-boot (macOS 15 Sequoia, Linux, Windows). Never write `EFI/BOOT` or test OpenCore configs to `disk0s2`.
- **Golden Gate boots from USB (`disk3s1`).** All macOS 27 OpenCore binaries, kexts, and BootKC-bound patches live on the USB stick's EFI partition. Unplugging the USB stick returns the laptop to normal Sequoia/Linux/Windows boot.
- **Golden Gate installs onto its own dedicated APFS partition** (its own APFS container, separate from Sequoia's `disk1`).
- **Offline log-driven debugging.** After any failed boot, boot back into Sequoia 15.8.5, mount Golden Gate's Data volume, and inspect panics, crash reports, and unified logs before making the next change.

## Target Hardware

| Component | Hardware | Notes |
|---|---|---|
| CPU | Intel Core i3-7020U @ 2.30 GHz (Kaby Lake, 2C/4T) | SSE4.2, POPCNT, AVX2, BMI2, VMX (`kern.hv_support = 1`) |
| iGPU | Intel HD Graphics 620 (`8086:5916`) | `AAPL,ig-platform-id = 00001b59`, eDP 1366x768 + external 1080p@120Hz |
| RAM | 16 GB | |
| Chipset | Intel SPT-LP (100/200-series) | |
| NVMe / SATA | Samsung NVMe (`144d:a809`, `disk0`, 500 GB) + SATA SSD (`disk2`, 1 TB) | `NVMeFix.kext` |
| Ethernet | Realtek RTL8111/8168 (`10ec:8168`) | `RealtekRTL8111.kext` |
| Wi-Fi | Intel Wireless-AC 3168 (`8086:24fb`) | Phase 2: `ForbiddenItlwm-3168` (`iwm-awdl-3168`) / `AirportItlwm` |
| Bluetooth | Intel BT 4.2 (`8087:0aa7`) | Phase 2: `IntelBluetoothFirmware` + `BlueToolFixup` + `tahoe-btle` |
| Audio | HDA (`layout-id = 1`) | `Lilu` -> `AppleALC` -> `SimpleHDA` (`shda-lang=en`, Darwin 27 range) |
| Input / Laptop | PS/2 keyboard + trackpad, battery, lid, brightness | `VoodooPS2Controller`, `SMCBatteryManager`, `BrightnessKeys`, `FakeLid` |
| SMBIOS | `MacBookPro14,1` | Working on Sequoia 15.8.5 and Tahoe 26.7.3 |

## Build Host (This Laptop)

- **OS:** macOS 15.8.5 (`24H350`, x86_64)
- **Toolchain:** Xcode 26.3 (`Apple clang 17.0.0`), Python 3.14.11 (MacPorts), `kern.hv_support = 1`
- **Does this require macOS 26 installed?** No. Apple's macOS 26.7.3 (`25G342`) installer and KDK are downloaded as donor inputs, and the assembly runs inside a disposable `25G342` Recovery VM under QEMU/HVF.

## Reference Repositories (`~/repos/macos27-refs/`)

- `hao` — upstream `lythka/hao` (`hao-patcher`)
- `HAO-X299` — `kgp-macPro/HAO-X299` (Intel-only QEMU/HVF build pipeline & `26B131` pins)
- `HaoPatcher-HP-Prodesk-400-G3-Mini` — Kaby Lake iGPU (`HD 630`) post-install fixes & scripts
- `liberator` — `nullmoth/liberator` (Beta 12 reference for Kaby Lake Metal/APFS tooling)

## Layout

- `docs/HARDWARE-AND-EFI.md` — baseline Sequoia/Tahoe EFI inventory and macOS 27 delta checklist
- `docs/BUILD-PLAN.md` — phased build, partition transfer, and bring-up plan
- `scripts/check-env.sh` — read-only host environment & disk space preflight
- `efi/` — macOS 27 USB test OpenCore configs (no private serials committed)
- `patches/` — laptop-specific scripts and post-install patches
- `work/` — gitignored local downloads, VM images, and build scratch

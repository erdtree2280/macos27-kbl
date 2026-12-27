# Hardware & OpenCore EFI Baseline

Captured from live internal EFI (`disk0s2`, OpenCore `DBG-107-2026-03-20`) running macOS 15.8.5 (`24H350`) and previously verified on Tahoe 26.7.3 (`25G342`).

## ACPI Tables (`EFI/OC/ACPI/`)

All six SSDTs carry over to the macOS 27 USB EFI:
- `SSDT-EC-USBX-LAPTOP.aml`
- `SSDT-PLUG-DRTNIA.aml`
- `SSDT-PNLF.aml`
- `SSDT-XOSI.aml`
- `SSDT-FAKELID.aml`
- `SSDT-PS2K-REMAP.aml`

## DeviceProperties

- **`PciRoot(0x0)/Pci(0x2,0x0)` (Intel HD Graphics 620, `8086:5916`):**
  - `AAPL,ig-platform-id`: `00001b59`
  - `framebuffer-patch-enable`: `01000000`
  - `framebuffer-con1-enable`: `1`
  - `framebuffer-con1-alldata`: `01050a00 00080000 87010000`
- **`PciRoot(0x0)/Pci(0x1f,0x3)` (Audio):**
  - `layout-id`: `01000000`

## Kernel Extensions & macOS 27 Bring-Up Plan

| Kext | Current Range | macOS 27 Phase | Notes |
|---|---|---|---|
| `Lilu.kext` | all | Phase 1 | First in `Kernel > Add` |
| `VirtualSMC.kext`, `SMCBatteryManager.kext`, `SMCProcessor.kext` | all | Phase 1 | Core laptop SMC |
| `WhateverGreen.kext` | all | Phase 1 | Required for HD 620 framebuffer bring-up |
| `USBToolBox.kext`, `UTBMap.kext` | all | Phase 1 | Keep 15-port USB map intact |
| `VoodooPS2Controller.kext` (+ plugins) | all | Phase 1 | Internal keyboard & trackpad |
| `NVMeFix.kext` | all | Phase 1 | Samsung NVMe `144d:a809` |
| `RealtekRTL8111.kext` | all | Phase 1 | Wired Ethernet for safe initial bring-up |
| `BrightnessKeys.kext`, `FakeLid.kext` | all / `24.0.0+` | Phase 1 | Test `FakeLid.kext` on Darwin 27; disable if it panics |
| `RestrictEvents.kext` | `20.0.0+` | Phase 1 | Keep `revpatch=sbvmm` if needed |
| `CryptexFixup.kext` (1.0.5) | Darwin 27 | **New (Phase 1)** | Required with `-crypt_force_avx` on AVX2 Kaby Lake for modified OS cryptex |
| `HaoExec.kext`, `IntelCommpage.kext` (from HAO build) | Darwin 27 | **New (Phase 1)** | Stamped/bound against **our final BootKC** |
| `AppleIntelCPUPowerManagement(+Client).kext` | (HAO generic adds these) | **MUST DISABLE** | Panics Kaby Lake with `CPU N has no HPET assigned` |
| `AppleALC.kext` + `SimpleHDA.kext` | `SimpleHDA` currently `25.0.0–25.99.99` | Phase 2 | Load order `Lilu -> AppleALC -> SimpleHDA`, `DisableLinkeditJettison = true`, `shda-lang=en`, raise `MaxKernel` to `27.99.99` |
| `ForbiddenItlwm-Tahoe.kext` | `25.0.0–25.99.99` | Phase 2 | Test with `MaxKernel` raised; rebuild from `~/repos/ForbiddenItlwm-3168` if Darwin 27 KPIs differ |
| `IntelBluetoothFirmware.kext`, `BlueToolFixup.kext`, `BTLEAdvFixup.kext` | `BTLEAdvFixup` currently `25.0.0–25.99.99` | Phase 2 | Pair with `~/repos/tahoe-btle` (`SupportsMultipleAdvertising = NO`) to investigate `bluetoothd` loop |

## Critical OpenCore Quirks & NVRAM Notes for macOS 27

- Keep `DisableLinkeditJettison = true`, `AppleXcpmCfgLock = true`, `DisableIoMapper = true`, `SetupVirtualMap = true`, `EnableWriteUnprotector = true`, `ProvideCustomSlide = true`, `AvoidRuntimeDefrag = true`, `SecureBootModel = Disabled`.
- Use Tahoe `25G342` `apfs_aligned.efi` (with `GlobalConnect` if needed) per `HAO-X299` findings.
- Phase 1 debug boot-args: `-v keepsyms=1 debug=0x100 watchdog=0 wdt=-1 -crypt_force_avx` (remove `watchdog=0 wdt=-1` once WindowServer is stable).
- Check `prev-lang:kbd` behavior on first Setup Assistant boot (HAO-X299 notes keeping it deleted in `NVRAM/Delete` if Setup stalls).
- **Backup rule:** Always back up `disk0s2` before anything touches EFI partitions, and write macOS 27's EFI strictly to the USB stick (`disk3s1`).

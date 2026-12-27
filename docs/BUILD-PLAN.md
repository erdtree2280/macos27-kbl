# Build & Bring-Up Plan (Track A: HAO + Kaby Lake Fixes)

## Storage Strategy (No Second SSD Required)

Because upstream `hao` builds into a **file-backed raw GPT disk image (`target.img`, ~85 GB sparse)** inside a QEMU/HVF VM, we do **not** need to erase an entire internal SSD:

1. **Build workspace (~160 GB temporary scratch):**
   - `disk1` (Sequoia) currently has **197 GB free**, which is tight once downloads (~33 GB) + unpacked trees + build VM workspace (~85 GB sparse) are created.
   - **Recommended:** Carve out space on `disk2` (1 TB SATA SSD, `disk2s3` NTFS has **536 GB free**) from Windows/Linux into:
     - Either a **~120 GB APFS partition** dedicated as the Golden Gate target (fast, clean, leaves `disk0` untouched), **and/or**
     - A **~200 GB APFS scratch partition** on `disk2` for downloads & VM build workspace so Sequoia (`disk0s1`) keeps plenty of free space.
   - **Alternative (NVMe speed, no Windows/Linux resize needed):** After building the image (or using `disk2` as scratch), shrink `disk0s1` (372 GB, 197 GB free) by ~110–120 GB via `diskutil apfs resizeContainer` to create `disk0s4` as a dedicated APFS partition for Golden Gate.
2. **Deploying the built image to a dedicated partition:**
   - The assembled `target.img` has `s1` (200 MB FAT32 EFI) and `s2` (~85 GB APFS container with `System` + `Data` + `Preboot` + `Recovery` + `VM` + root snapshot).
   - Copy `s1` (merged with our laptop's OpenCore config and BootKC-bound patches) to the **USB stick (`disk3s1`)**.
   - Restore ONLY `s2` (the APFS container slice) into the dedicated target partition (`disk0s4` or `disk2s5`) via raw block copy (`dd`) + `diskutil apfs resizeContainer` to expand to full partition size, then `diskutil verifyVolume`.

## Phase 0 — Host Toolchain & Pinned Downloads

1. Run `bash scripts/check-env.sh` to verify tools & disk space.
2. Install missing build tools via MacPorts (`meson`, `ninja`, `pixman`, `glib2`, `pkgconfig`, `go` if needed) + download pinned `blacktop/ipsw` `3.1.737`.
3. Build **QEMU 11.1.3** (`x86_64-softmmu` with `--enable-hvf --enable-pixman`) and extract its bundled OVMF (`edk2-x86_64-code.fd`, `edk2-i386-vars.fd`), per `~/repos/macos27-refs/HAO-X299/docs/QEMU-INTEL-HVF-BUILD.md`.
4. Download and SHA-256 verify the pinned inputs (no macOS 26 install required):
   - **Golden Gate `27.2.1 (26B131)` IPSW** (`UniversalMac_27.2.1_26B131_Restore.ipsw`) — `233e85a09887579d47d0b195e7db72be7f204261059c6946f719acf6b300814f`
   - **Tahoe `26.7.3 (25G342)` `InstallAssistant.pkg`** (product `142-54128`) — `3d9551b7a18c1fa2f86e7002a132ec3db34d7915fa842cb1e890480b51be4ef3`
   - **Tahoe `25G342` KDK** (`Kernel_Debug_Kit_26.7.3_build_25G342.dmg`) — `219f27c7e039b6ab3426496e0d5852d55a31d00b3d3984d855cba04377c5dba0`
   - **PatcherSupportPkg `2.0.5`** (`Universal-Binaries.dmg`) — `1c290781bc726759ff37a110ffcb7182a6c6fd3d8ebce112d134d482c8de52a3`
   - **OpenCore `1.0.5`** (`DEBUG` + `RELEASE`)

## Phase 1 — Assemble Base `26B131` Image in Intel Recovery VM

1. Check out pinned `hao-patcher` (`b3367205d7244fb4289a186cb487fea3f3a40235`) and `hao-runtime` (`5a7d3fc49758f1555042a5a6f0fb6523a56b124b`), or inspect `kgp-macPro/HAO-Graphics-Stacks` Kaby Lake role (`roles/kaby`).
2. Extract Tahoe `25G342` donor roles (`native`, `extensions`, `boot`, `driverkit`, `recovery`) + `BaseSystem-x86_64.dmg`.
3. Build the disposable Tahoe `25G342` Recovery VM image and verify it boots under QEMU/HVF (note: if `-cpu host` stalls after `HANDOFF TO XNU`, use `--cpu-model Skylake-Client`).
4. Build the local `hao-runtime` payload and shims (`CodeID`, display, WindowServer, CoreSpotlight).
5. Assemble the file-backed `target.img` inside the Recovery VM, link BootKC/SystemKC, and bind OpenCore kernel patches + `IntelCommpage` + `HaoExec` stamp against **our final BootKC**.

## Phase 2 — Kaby Lake Laptop Fixes & First Physical Boot

1. Restore `target.img`'s `s2` APFS slice onto our dedicated Golden Gate partition.
2. Build our USB EFI (`disk3s1`) merging our laptop's ACPI/iGPU (`00001b59`)/PS2/USBMap/Ethernet with the BootKC-bound HAO kernel patches, `HaoExec.kext`, `IntelCommpage.kext`, `CryptexFixup.kext` + `-crypt_force_avx`, and **disabling** `AppleIntelCPUPowerManagement(+Client)`.
3. Apply the proven Kaby Lake System-volume fixes offline from Sequoia (followed by `bless --create-snapshot`):
   - `libMTLIGCCompilerPlugin.dylib`: patch Mach-O `cpusubtype` `x86_64h` (8) -> `x86_64` (3) and ad-hoc sign.
   - Ad-hoc sign `AppleIntelKBLGraphicsMTLDriver` (and any unsigned Intel userspace Metal binaries).
   - Swap `iconservicesagent` with Tahoe `25G342`'s Apple-signed Intel binary (extracted directly from the downloaded `25G342` donor tree).
   - Install SkyLight Dock magnification HAO interface unit (if `libhao` supports it).
   - Enable `Enable-Private-Data = true` in Golden Gate's logging plist so any boot failure shows unredacted `dlerror` lines.
4. Boot from USB (`disk3s1`), reach accelerated Metal desktop on HD 620, run `sudo hao aot`.

## Phase 3 — Peripherals, Wi-Fi AirDrop & Bluetooth

1. **Audio:** Enable `Lilu -> AppleALC -> SimpleHDA` (`shda-lang=en`, Darwin 27 range).
2. **Wi-Fi / AirDrop:** Test `ForbiddenItlwm-Tahoe.kext` (Darwin 27 range) and port/rebuild `~/repos/ForbiddenItlwm-3168` against Darwin 27 KPIs as needed.
3. **Bluetooth:** Enable `IntelBluetoothFirmware` + `BlueToolFixup` + `BTLEAdvFixup` and apply `~/repos/tahoe-btle` (`SupportsMultipleAdvertising = NO`) to test LE advertising and diagnose any `bluetoothd` loop on macOS 27.

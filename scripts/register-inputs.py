#!/usr/bin/env python3.14
"""Register all locally built/verified artifacts in work/build/hao-kbl-source/pipeline/inputs/."""
import json
import os
from pathlib import Path
import runpy

WORK = Path.home() / 'repos/macos27-kbl/work'
UP = WORK / 'upstream/hao-patcher'
STAGE = WORK / 'build/hao-kbl-source'
ART = WORK / 'artifacts'
DL = WORK / 'downloads'
PINS = ('golden/26B131', '25G342', 'common')
LOCK = runpy.run_path(str(STAGE / 'pipeline/lock.py'))


def lock_row(name, path):
    path = Path(path).resolve()
    base = next(group for group in PINS if (UP / 'pipeline/inputs' / group / name).is_file())
    original = UP / 'pipeline/inputs' / base / name
    variant = STAGE / 'pipeline/inputs' / base / name
    rel = os.path.relpath(path, STAGE)
    assert ' ' not in rel, f'space in relative path: {rel}'
    old = original.read_text().splitlines()
    canonical = next(line.split()[0] for line in old if line and not line.lstrip().startswith('#'))
    opts = [line for line in old if line.startswith(('# check:', '# hash:'))]
    if name == 'hao_runtime':
        manifest = LOCK['sha256'](path / 'payload-manifest.json')
        opts = [
            line.split(' manifest_sha256=')[0] + ' manifest_sha256=' + manifest
            if line.startswith('# check:') else line
            for line in opts
        ]
    digest = LOCK['row_hash'](UP / 'pipeline/inputs' / base, name, path)
    if digest == canonical:
        label = '# Reproduced locally and matches canonical SHA-256.'
    else:
        label = f'# Local KBL build. Canonical SHA-256 {canonical} retained in upstream.'
    variant.write_text('\n'.join([label, *opts, f'{digest} {rel}']) + '\n')
    verified = LOCK['path'](str(variant.parent), name)
    assert Path(verified).resolve() == path, f'{name}: {verified} != {path}'
    tag = 'EXACT' if digest == canonical else 'LOCAL'
    print(f'[{tag:5s}] {name:28s} {digest[:16]}... -> {rel}', flush=True)
    return dict(path=str(path), sha256=digest, upstream_sha256=canonical, exact=digest == canonical)


def main():
    rows = {
        # Base downloads & tools
        'kdk': DL / 'Kernel_Debug_Kit_26.7.3_build_25G342.dmg',
        'psp_2.0.5': DL / 'PatcherSupportPkg-2.0.5-Universal-Binaries.dmg',
        'opencore_release': DL / 'OpenCore-1.0.5-RELEASE.zip',
        'opencore_debug': DL / 'OpenCore-1.0.5-DEBUG.zip',
        'python_arm64': DL / 'cpython-3.12.14+20260924-aarch64-apple-darwin-install_only.tar.gz',
        'python_x86_64': DL / 'cpython-3.12.14+20260924-x86_64-apple-darwin-install_only.tar.gz',
        'ocbinarydata_hfsplus': DL / 'HfsPlus.efi',
        'virtualsmc_release': DL / 'VirtualSMC-1.3.8-RELEASE.zip',
        'python_site': ART / 'python-site/site',
        'fl': ART / 'fl-local/fl',
        'autool': ART / 'pristine-tools/autool',
        'hmeta': ART / 'pristine-tools/hmeta',
        'oclp_source': ART / 'oclp-source/oclp-source.tar',
        'qemu_reference_efi': ART / 'qemu-reference-efi',
        # Golden Gate 26B131 userspace + kernel
        'golden_gate_userspace': ART / 'golden-gate-userspace-26B131/payload',
        'darwin27_kernel': ART / 'kernel-foundation-26B131/payload/kernel',
        # Tahoe 25G342 donors & kmutil
        'tahoe_kmutil': WORK / 'tahoe-25G342-minimal/tree/usr/bin/kmutil',
        'tahoe_kc_builder': ART / 'tahoe-kc-builder/libKernelCollectionBuilder.dylib',
        'tahoe_native_donors': ART / 'tahoe-donors/native',
        'tahoe_extensions_donors': ART / 'tahoe-donors/extensions',
        'tahoe_driverkit_donors': ART / 'tahoe-donors/driverkit',
        'tahoe_boot_donors': ART / 'tahoe-donors/boot',
        'tahoe_recovery_donors': ART / 'tahoe-donors/recovery',
        # Runtime & shims
        'hao_runtime': ART / 'hao-runtime-26B131-5a7d3fc49758/payload',
        'codeid_carrier': next(ART.glob('codeid-carrier-*')),
        'display_state_shim': ART / 'dss-shim-26B131-local/dss_shim.dylib',
        'windowserver_filter_shim': next(ART.glob('windowserver-filter-*/windowserver_filter.dylib')),
        'corespotlight_compat_shim': next(ART.glob('corespotlight-compat-*/corespotlight_compat.dylib')),
        'corewifi_compat': next((ART / 'wifi-compat').glob('corewifi-compat-*/corewifi_compat.dylib')),
        # Kernel repairs
        'intel_commpage_abi': ART / 'kernel-repairs-26B131/commpage/build/commpage_abi.hpp',
        'kernel_repair_efi': ART / 'kernel-repairs-26B131/repairs',
        'kernel_repair_binding': ART / 'kernel-repairs-26B131/binding',
    }
    record = {}
    for name, path in rows.items():
        record[name] = lock_row(name, path)
    out = WORK / 'build/registered-inputs.json'
    out.write_text(json.dumps(record, indent=2) + '\n')
    print(f'\nRegistered and verified {len(record)} input rows -> {out}')


if __name__ == '__main__':
    main()

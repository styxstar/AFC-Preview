"""Assemble the release receipt only after this Windows run's gates passed."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform

from build_preview import BASE_ZIP, SRS_ZIP, TAG, encode

EXE = 'AFC-Preview-2.0.0-alpha.52-Setup.exe'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build-root', type=Path, required=True)
    a = p.parse_args()
    if platform.system() != 'Windows':
        raise SystemExit('A Windows release receipt must be produced on Windows.')
    root = a.build_root.resolve()
    report_dir = root / 'reports'
    data = {n: json.loads((report_dir / (n + '.json')).read_text(encoding='utf-8-sig'))
            for n in ('build', 'validation', 'compile', 'smoke', 'runtime')}
    for name in ('compile', 'smoke', 'runtime'):
        if data[name].get('passed') is not True or data[name].get('windows') is not True:
            raise SystemExit('Missing successful Windows gate: ' + name)
    if not data['validation']['platform'].startswith('Windows') or not all(data['validation']['checks'].values()):
        raise SystemExit('Fresh Windows package validation is missing.')
    if data['validation']['payload_sha256'] != data['build']['navigation_payload_sha256']:
        raise SystemExit('Validated payload differs from the built payload.')
    if (data['build'].get('documentation_files') != 0
            or data['build']['checks'].get('no_manuals_or_PDFs_in_program_packages') is not True
            or data['compile'].get('packaged_PDFs') != 0 or data['smoke'].get('installed_PDFs') != 0):
        raise SystemExit('Program-only package and native-install documentation boundary is not verified.')
    release = root / 'release'
    if set(data['build']['assets']) != {BASE_ZIP, BASE_ZIP + '.sha256', SRS_ZIP, SRS_ZIP + '.sha256'}:
        raise SystemExit('Expected only the program ZIPs and adjacent checksums before Windows finalization.')
    expected = set(data['build']['assets']) | {'PREVIEW-BUILD-REPORT.json', EXE}
    if {x.name for x in release.iterdir() if x.is_file()} != expected:
        raise SystemExit('Unexpected or missing release file before finalization.')
    for name, row in data['build']['assets'].items():
        if sha(release / name) != row['sha256']:
            raise SystemExit('A built asset changed before release: ' + name)
    exe_sha = sha(release / EXE)
    if exe_sha != data['compile']['production_exe_sha256']:
        raise SystemExit('Production EXE differs from compiler output.')
    (release / (EXE + '.sha256')).write_text(exe_sha + '  ' + EXE + '\n', encoding='ascii')
    receipt = {
        'repository': 'styxstar/AFC-Preview', 'tag': TAG,
        'public_commit': os.environ.get('GITHUB_SHA'),
        'workflow_run': os.environ.get('GITHUB_RUN_ID'),
        'platform': platform.platform(), 'python': platform.python_version(),
        'gates': data,
        'installed_packages': json.loads((report_dir / 'runtime-packages.json').read_text(encoding='utf-8-sig')),
        'limitations': ['No Elite game or native AFC GUI launched',
                        'No capture/recognition stream or live flight tested',
                        'Native setup control flow uses the original CI-only bootstrap',
                        'The unchanged production bootstrap is executed separately',
                        'The EXE is unsigned; deterministic-byte guarantee applies to ZIPs'],
    }
    (release / 'PREVIEW-WINDOWS-VALIDATION.json').write_bytes(encode(receipt))
    files = sorted(x for x in release.iterdir() if x.is_file())
    sums = ''.join(sha(x) + '  ' + x.name + '\n' for x in files)
    (release / 'SHA256SUMS.txt').write_text(sums, encoding='ascii')
    assets = [{'name': x.name, 'size': x.stat().st_size, 'sha256': sha(x)}
              for x in sorted(release.iterdir()) if x.is_file()]
    if len(assets) != 9 or any(row['name'].lower().endswith('.pdf') for row in assets):
        raise SystemExit('Final release must contain nine program/report assets and no manuals.')
    (root / 'release-assets.json').write_bytes(encode(assets))
    print(encode({'tag': TAG, 'all_windows_gates_passed': True, 'assets': assets}).decode())


if __name__ == '__main__':
    main()

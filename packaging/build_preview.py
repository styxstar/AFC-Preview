#!/usr/bin/env python3
"""Rebuild the pinned public Preview from this repository only.

No network, application import, launch or game input. The reviewed manifest
selects exact application/resource bytes. Manuals remain in repository docs/.
ZIP_STORED avoids compressor-version differences across Windows and Linux.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tokenize
import zipfile

TAG = 'v2.0.0-alpha.52-preview.2'
BASE_ZIP = 'AFC-Preview-2.0.0-alpha.52-Windows-x64.zip'
SRS_ZIP = 'AFC-SRS-0.1.21-EXPERIMENTAL.zip'
INSTALL_FOLDER = 'AFC-Preview-Alpha52'
INNER_SRS = 'AFC-SRS-0.1.21.zip'
ROOT_MANIFEST = 'packaging/preview-package-manifest.json'
PROGRAM_SUFFIXES = {'.py', '.ps1', '.bat', '.vbs'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8')


def path_inside(root, name):
    p = PurePosixPath(name)
    if not name or '\\' in name or ':' in name or p.is_absolute() or any(x in ('', '.', '..') for x in name.split('/')):
        raise ValueError('Unsafe relative path: ' + name)
    result = root.joinpath(*p.parts)
    if root not in result.resolve().parents or any(part.is_symlink() for part in (result, *result.parents) if part != root):
        raise ValueError('Source or output path escapes root: ' + name)
    return result


def read_group(root, records):
    result = {}
    seen = set()
    for row in records:
        name, src = row['path'], row['source']
        path_inside(root, name)
        if name.casefold() in seen:
            raise ValueError('Duplicate package member: ' + name)
        seen.add(name.casefold())
        data = path_inside(root, src).read_bytes()
        if len(data) != row['size'] or sha(data) != row['sha256']:
            raise ValueError('Reviewed input bytes changed: ' + src)
        if data.startswith(b'version https://git-lfs.github.com/spec/'):
            raise ValueError('Unmaterialized model/resource: ' + src)
        if PurePosixPath(name).suffix == '.py':
            compile(data, name, 'exec')
        result[name] = data
    return result


def check_program_derivation(root, manifest):
    """Reverse only reviewed string tokens and recover the exact baseline bytes."""
    derivation = manifest['program_derivation']
    records = derivation['files']
    if (derivation['baseline_release_tag'] != 'v2.0.0-alpha.52-preview.1'
            or set(records) != {'AFC2SubMode.py', 'AFC2NativeUI.py'}):
        raise ValueError('Unexpected Preview UI translation scope')
    count = 0
    for name, row in records.items():
        data = path_inside(root, name).read_bytes()
        if sha(data) != row['after_sha256'] or len(data) != row['after_size']:
            raise ValueError('Translated program differs from the reviewed input: ' + name)
        original = data.decode('utf-8')
        tokens = [token.string for token in tokenize.generate_tokens(io.StringIO(original).readline)
                  if token.type == tokenize.STRING]
        for change in reversed(row['string_literals']):
            before, after = change['before'], change['after']
            if (not isinstance(ast.literal_eval(before), str)
                    or not isinstance(ast.literal_eval(after), str)
                    or tokens.count(after) != 1 or original.count(after) != 1):
                raise ValueError('UI translation is not one exact string literal: ' + name)
            original = original.replace(after, before, 1)
            count += 1
        restored = original.encode('utf-8')
        if sha(restored) != row['before_sha256'] or len(restored) != row['before_size']:
            raise ValueError('Changes extend beyond the reviewed UI literals: ' + name)
    if count != 22:
        raise ValueError('Unexpected UI translation literal count')
    return derivation


def archive(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as z:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 0
            info.external_attr = 32
            info.compress_type = zipfile.ZIP_STORED
            z.writestr(info, data)
    value = stream.getvalue()
    with zipfile.ZipFile(io.BytesIO(value)) as z:
        if z.testzip() is not None or z.namelist() != sorted(files):
            raise ValueError('Archive integrity/member-list verification failed')
        if any(z.read(name) != data for name, data in files.items()):
            raise ValueError('Archive changed an input file')
    return value


def write_files(root, files):
    root.mkdir(parents=True, exist_ok=True)
    for name, value in sorted(files.items()):
        dest = path_inside(root.resolve(), name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open('xb') as f:
            f.write(value)


def checksum(name, data):
    return (sha(data) + '  ' + name + '\n').encode('ascii')


def root_contract(nav):
    tree = ast.parse(nav['AFC2Upgrade.py'])
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'ROOT_FILES' for t in n.targets):
            names = tuple(ast.literal_eval(n.value))
            if len(names) != 42 or len(set(names)) != 42:
                raise ValueError('Unexpected original installer root contract')
            return names
    raise ValueError('Original ROOT_FILES contract missing')


def check_boundary(files, role):
    banned = ('vssb/', 'modules/', 'services/', 'configs/', 'logs/', 'waypoints/', '.git/')
    if any(name.startswith(banned) for name in files):
        raise ValueError('Research/user/runtime data found in ' + role)
    for name in ('VSSWorker.py', 'VSSBrain.py', 'VSSRuntime.py'):
        if name in files:
            raise ValueError('VSS worker found in ' + role)


def check_no_manuals(files, role):
    for name in files:
        value = name.casefold()
        if value.endswith('.pdf') or value.startswith(('dokumentation/', 'docs/manual-', 'docs/quickstart-')):
            raise ValueError('A user manual or PDF must remain outside the program package: ' + role + '/' + name)


def build(root, out, check_reproducible=True):
    root, out = root.resolve(), out.resolve()
    if out == root or out in root.parents or root in out.parents:
        raise ValueError('Build output must be separate from the source tree')
    if out.exists() and any(out.iterdir()):
        raise ValueError('Use a new empty output directory: ' + str(out))
    manifest_data = (root / ROOT_MANIFEST).read_bytes()
    manifest = json.loads(manifest_data)
    if manifest.get('protocol') != 1 or manifest.get('repository') != 'styxstar/AFC-Preview' or manifest.get('tag') != TAG:
        raise ValueError('Unexpected public Preview manifest')
    derivation = check_program_derivation(root, manifest)
    nav = read_group(root, manifest['navigation'])
    srs = read_group(root, manifest['srs'])
    bundle = read_group(root, manifest['installer'])
    read_group(root, manifest['verification_helpers'])
    roots = root_contract(nav)
    if set(roots) - set(bundle):
        raise ValueError('Original installer root files missing')
    for name in roots:
        if PurePosixPath(name).suffix in PROGRAM_SUFFIXES and bundle[name] != nav[name]:
            raise ValueError('Installer program differs from navigation source: ' + name)
    check_boundary(nav, 'navigation')
    check_boundary(srs, 'SRS')
    if json.loads(nav['docs/AFC2-release.json'])['name'] != 'FC':
        raise ValueError('Fresh-install payload must retain internal FC identity')
    if json.loads(srs['docs/AFC-module.json'])['type'] != 'afc.star-recovery-test':
        raise ValueError('Wrong separate SRS descriptor')
    if manifest.get('documents'):
        raise ValueError('Manuals are published in repository docs/, not program or release packages')
    for role, files in (('navigation', nav), ('SRS', srs), ('installer', bundle)):
        check_no_manuals(files, role)

    payload = archive(nav)
    srs_inner = archive(srs)
    srs_envelope = archive({INNER_SRS: srs_inner, INNER_SRS + '.sha256': checksum(INNER_SRS, srs_inner)})
    provenance = json.loads(bundle['PREVIEW-PROVENANCE.json'])
    old_payload = dict(provenance['navigation_payload'])
    provenance['navigation_payload'].update(sha256=sha(payload), size=len(payload))
    provenance['public_rebuild'] = {
        'manifest': ROOT_MANIFEST, 'manifest_sha256': sha(manifest_data),
        'archive_format': manifest['archive_format'],
        'previous_documented_payload': old_payload,
        'program_bytes_unchanged': False,
        'program_derivation': provenance['program_derivation'],
        'reviewed_UI_string_literal_derivation_verified': True,
        'source_access': 'This public repository only; no development-repository request',
        'runtime_validation': 'The builder does not run AFC. See the Windows workflow gates.',
        'documentation_delivery': 'Repository docs/ only; manuals and PDFs are not embedded in program packages',
    }
    bundle['PREVIEW-PROVENANCE.json'] = encode(provenance)
    bundle['payload/AFC-update.zip'] = payload
    bundle['payload/AFC-update.zip.sha256'] = checksum('AFC-update.zip', payload)
    outer_files = {INSTALL_FOLDER + '/' + name: data for name, data in bundle.items()}
    install_zip = archive(outer_files)
    if check_reproducible and (archive(nav) != payload or archive(srs) != srs_inner
                              or archive(outer_files) != install_zip):
        raise ValueError('Repeated deterministic ZIP generation differed')
    release = {BASE_ZIP: install_zip, BASE_ZIP + '.sha256': checksum(BASE_ZIP, install_zip),
               SRS_ZIP: srs_envelope, SRS_ZIP + '.sha256': checksum(SRS_ZIP, srs_envelope)}
    report = {
        'protocol': 1, 'repository': manifest['repository'], 'release_tag': TAG,
        'original_source_commit': manifest['source_commit'],
        'program_derivation': {
            'baseline_release_tag': derivation['baseline_release_tag'],
            'baseline_public_commit': derivation['baseline_public_commit'],
            'changed_program_files': sorted(derivation['files']),
            'translated_string_literals': 22,
            'verification': 'Reversing the reviewed string tokens recovers both exact baseline file SHA-256 values',
            'flight_control_logic_unchanged': True,
        },
        'manifest_sha256': sha(manifest_data), 'archive_format': manifest['archive_format'],
        'navigation_files': len(nav), 'srs_files': len(srs), 'installer_root_files': len(roots),
        'documentation_files': 0, 'navigation_payload_sha256': sha(payload),
        'documentation_delivery': 'https://github.com/styxstar/AFC-Preview/tree/main/docs',
        'checks': {'reviewed_input_hashes': True, 'python_source_compilation': True,
                   'manifest_pinned_program_bytes': True, 'UI_translation_literals_only': True,
                   'separate_SRS': True,
                   'no_VSS_worker_or_user_data': True, 'no_manuals_or_PDFs_in_program_packages': True,
                   'reproducible_ZIP_bytes': bool(check_reproducible)},
        'assets': {name: {'size': len(data), 'sha256': sha(data)} for name, data in sorted(release.items())},
        'not_tested_by_builder': ['Windows dependency installation', 'GUI', 'capture', 'flight'],
    }
    release['PREVIEW-BUILD-REPORT.json'] = encode(report)
    write_files(out / INSTALL_FOLDER, bundle)
    write_files(out / 'release', release)
    write_files(out / 'navigation', {'AFC-FC-0.1.81-Preview.zip': payload,
                                    'AFC-FC-0.1.81-Preview.zip.sha256': checksum('AFC-FC-0.1.81-Preview.zip', payload)})
    # The smoke bootstrap exists only in compiler staging. It is not in the
    # fresh-install ZIP or the production installer's non-SmokeSetup branch.
    write_files(out / 'inno' / 'alpha', bundle)
    write_files(out / 'inno', {
        'AFC-Preview-Setup.iss': (root / 'packaging/AFC-Preview-Setup.iss').read_bytes(),
        'AFC-Desktop-0.1.0.ico': nav['AFC-Desktop-0.1.0.ico'],
        'alpha/Install-AFC2-Smoke.ps1': (root / 'packaging/Install-AFC2-Smoke.ps1').read_bytes(),
    })
    (out / 'reports').mkdir()
    (out / 'reports/build.json').write_bytes(encode(report))
    print(encode(report).decode('utf-8'))
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    build(a.root, a.out)


if __name__ == '__main__':
    main()

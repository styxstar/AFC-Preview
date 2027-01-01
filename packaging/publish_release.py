"""Publish the explicitly approved, fully validated public Preview via gh only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from build_preview import TAG

REPO = 'styxstar/AFC-Preview'


def gh(*args, missing=False):
    p = subprocess.run(['gh', *args], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if p.returncode:
        if missing and ('HTTP 404' in p.stderr or 'Not Found' in p.stderr):
            return None
        raise RuntimeError(p.stderr.strip() or 'GitHub CLI command failed')
    return p.stdout


def api(path, missing=False):
    value = gh('api', 'repos/' + REPO + '/' + path, missing=missing)
    return json.loads(value) if value is not None else None


def release_for_tag():
    # Get-by-tag returns 404 for an unpublished draft. The authenticated list
    # includes drafts; retain its numeric ID for subsequent verification.
    found = []
    page = 1
    while True:
        rows = api('releases?per_page=100&page=' + str(page))
        found.extend(row for row in rows if row['tag_name'] == TAG)
        if len(rows) < 100:
            break
        page += 1
    if len(found) > 1:
        raise SystemExit('Ambiguous releases for this tag; no assets will be changed.')
    return found[0] if found else None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build-root', type=Path, required=True)
    p.add_argument('--notes', type=Path, required=True)
    a = p.parse_args()
    if (os.environ.get('GITHUB_REPOSITORY') != REPO or os.environ.get('GITHUB_EVENT_NAME') != 'workflow_dispatch'
            or os.environ.get('AFC_PREVIEW_PUBLISH') != 'true'):
        raise SystemExit('Publication requires this public repository and explicit workflow_dispatch publish=true.')
    commit = os.environ['GITHUB_SHA']
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    if actual != commit:
        raise SystemExit('Checkout is not the approved workflow commit.')
    build = a.build_root.resolve()
    receipt = json.loads((build / 'release/PREVIEW-WINDOWS-VALIDATION.json').read_bytes())
    if receipt['public_commit'] != commit or receipt['tag'] != TAG:
        raise SystemExit('Release validation belongs to another commit or tag.')
    assets = json.loads((build / 'release-assets.json').read_bytes())
    for row in assets:
        file = build / 'release' / row['name']
        if file.stat().st_size != row['size'] or hashlib.sha256(file.read_bytes()).hexdigest() != row['sha256']:
            raise SystemExit('Release asset changed after validation: ' + row['name'])
    tag = api('git/ref/tags/' + TAG, missing=True)
    if tag:
        target = tag['object']
        while target['type'] == 'tag':
            target = api('git/tags/' + target['sha'])['object']
        if target['type'] != 'commit' or target['sha'] != commit:
            raise SystemExit('Existing preview tag points to another commit; it will not be moved.')
    release = release_for_tag()
    if release and not release['draft']:
        raise SystemExit('This Preview is already published; published assets are not overwritten.')
    if release is None:
        gh('release', 'create', TAG, '--repo', REPO, '--target', commit,
           '--title', 'AFC Preview Alpha52 · FC 0.1.81', '--draft', '--prerelease',
           '--notes-file', str(a.notes.resolve()))
        release = release_for_tag()
    if not release or not release['draft'] or release['target_commitish'] != commit:
        raise SystemExit('Expected draft for the approved commit was not found; no assets will be changed.')
    release_id = release['id']
    paths = [str(build / 'release' / row['name']) for row in assets]
    gh('release', 'upload', TAG, '--repo', REPO, '--clobber', *paths)
    uploaded = api('releases/' + str(release_id))
    if uploaded['tag_name'] != TAG or not uploaded['draft'] or uploaded['target_commitish'] != commit:
        raise SystemExit('Draft identity changed; it will not be published.')
    found = {row['name']: row['size'] for row in uploaded['assets']}
    expected = {row['name']: row['size'] for row in assets}
    if found != expected:
        raise SystemExit('Uploaded asset list/sizes differ; release remains a draft.')
    gh('release', 'edit', TAG, '--repo', REPO, '--draft=false', '--prerelease',
       '--notes-file', str(a.notes.resolve()))
    print('Published prerelease: https://github.com/' + REPO + '/releases/tag/' + TAG)


if __name__ == '__main__':
    main()

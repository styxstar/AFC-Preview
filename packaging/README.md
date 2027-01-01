# Public Preview build and Windows validation

The public repository contains the program/resource tree at its root. This directory contains delivery tooling only. It never fetches the private development repository and does not change flight program files.

## Inputs and reviewed program bytes

`preview-package-manifest.json` selects and hashes the reviewed inputs: 217 navigation entries, 200 separate SRS entries, the 42-file original installer contract plus delivery documents/licenses, and two original protected-flight test helpers. An added repository file is not automatically included in a package. A selected source byte that differs from its manifest entry fails the build. Preview .2 changes exactly 22 UI string literals in `AFC2SubMode.py` and `AFC2NativeUI.py`; the manifest records both old and new hashes plus each exact string token. Before packaging, the builder reverses only those tokens and must recover both complete Preview .1 file hashes. Flight/control logic and all other program/resource bytes remain unchanged.

The technical navigation and installer READMEs are separate templates, so editing the public repository's landing-page README cannot silently alter a pinned package. The installer provenance input is also a fixed template. The builder writes the actual new navigation archive hash into the resulting `PREVIEW-PROVENANCE.json`; the public root provenance file may be refreshed from this output without creating a circular manifest hash.

`.gitattributes` disables Git text conversion to preserve the manifest-pinned bytes during Windows checkouts. `requirements.txt` retains its original UTF-16 encoding. The production bootstrap and dependency pins are unchanged. Its additional `windows-capture` installation is unpinned in the original script; the Windows receipt records the actual installed version.

User documentation is published separately in repository `docs/`: readable Markdown guides and four PDF files under `docs/pdf/`. The program builder does not read or package those files. Neither the installation ZIP/EXE nor the release asset list contains manuals or PDFs. Technical installation notices, licenses and machine-readable provenance remain part of the program delivery.

## Local reconstruction

Run with Python 3.11 or newer; the builder needs only the standard library:

```text
python -B packaging/build_preview.py --root . --out <new-directory-outside-repository>
```

The build requires an empty, separate output directory. It does not import AFC or start any application. All ZIPs use sorted names, fixed DOS timestamps and ZIP_STORED, so different zlib versions cannot alter their bytes. The original compressed delivery hashes are retained only as prior-build provenance. The generated navigation payload remains internally named **FC**, never a full AFC upgrade.

Outputs include `AFC-Preview-Alpha52/`, `navigation/`, `inno/`, `release/` and `reports/`. The navigation ZIP in `navigation/` is a build intermediate; the default release contains the complete fresh-install ZIP and separate SRS envelope. No VSS worker/runtime or personal state is supplied.

With `psutil` installed, `verify_preview.py` exercises unchanged validators, fresh preparation of A/B, overwrite refusal and optional SRS registration in temporary folders. It checks that no worker, broker or data bus was started. It also invokes the original `test_afc52_flight.compare` helpers against the manifest-pinned public source and freshly staged slots: 24 protected files and eight mocked sequences per slot. Running the historical test modules directly would require private ancestor commits; the public gate deliberately performs no such lookup. Historical ancestor equality is a separate documented source audit.

## Windows workflow

`.github/workflows/preview-windows.yml` has **workflow_dispatch only**, with boolean `publish` defaulting to **false**. Documentation pushes do not automatically run a full dependency installation. A single `windows-latest` runner performs all work, avoiding duplicate runtime installation and any Actions artifact upload/download.

The gates are:

1. Reconstruct the pinned packages, verify hashes and repeat ZIP generation to check identical output bytes.
2. Run the original package/module/first-install validators and protected-flight helpers.
3. Parse original PowerShell scripts and compile the production installer plus a separate test-only installer with Inno Setup 6.
4. Execute the original smoke-bootstrap variant silently, check fresh installation with zero installed PDFs, rejection of a nonempty target and preservation of generated FC data during uninstall.
5. Execute the **unchanged full production** `Install-AFC2-Runtime.ps1` in another empty directory, with Python 3.11 x64/Tk. This installs the original requirements into its own venv, runs pip check, imports the required libraries and loads the two bundled YOLO models. No launch argument is passed.
6. Run the original Portable program check, record dependency versions and seal a new Windows receipt and checksums.

The setup derivative changes only package identity, public URLs, Preview destination/shortcut names, output filename and delivery metadata/licenses. It retains the original directory guards, runtime callback and application mutexes. Its custom wizard remains German, matching the original installer; the separately published documentation is bilingual. The production EXE never embeds the smoke bootstrap branch or PDF manuals.

The workflow token has repository-content write permission because the optional publish step uses the same runner. Checkout does not persist credentials; `GH_TOKEN` is supplied only to the final conditional publishing step. The workflow never accesses the private development repository.

## Publication boundary

`publish=false` creates **no GitHub release or tag**. Reports are printed in the workflow log and named in its job summary. Build files remain only on the ephemeral runner; this workflow does not use Actions artifact uploads. An earlier workflow encountered artifact storage limits; no current account quota is asserted here.

`publish=true` can publish only after every prior step succeeds. `publish_release.py` verifies this workflow context, the exact checkout commit, final asset hashes and any existing tag target. It uses `gh release create/upload/edit` directly for `v2.0.0-alpha.52-preview.2`. Assets are uploaded to a draft first, checked by name/size, then exposed as a prerelease. A failed upload leaves the draft unpublished. A tag pointing elsewhere is never moved, and an already published preview is not overwritten.

The release contains nine assets: the fresh-install ZIP, separate SRS envelope, production EXE, their three adjacent checksums, build/Windows receipts and `SHA256SUMS.txt`. Manuals remain in repository `docs/`; smoke EXEs and runner logs are excluded.

Preview .2 uses its own new release tag. The previously published Preview .1 tag, assets and validation receipts are retained unchanged; the publisher refuses to overwrite a published release.

## Concrete limits

Each release requires a fresh hosted run to establish Python-package availability, Windows imports and Inno execution for that exact public commit. No fallback dependency versions or altered flight files are introduced if a gate fails. The CI does not start Elite, a native AFC GUI, a capture stream or a flight; successful package/runtime gates do not establish live-flight behavior. Inno compilation is not bit-reproducible, and the EXE is not code-signed. The pinned original automatic update/repair sources remain private and are documented in the user guides.

"""Exercise the unchanged package/setup validators in isolated local folders.

No GUI, worker launch, input broker, data bus or game command is requested.
This verifies file preparation and module registration, not Windows dependencies
or real flight behavior. Run with Python -B to avoid source-tree bytecode files.
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil
import sys
import tempfile
import zipfile


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--staging", type=Path, required=True)
    parser.add_argument("--srs", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    source, staging, srs = args.source.resolve(), args.staging.resolve(), args.srs.resolve()
    sys.path.insert(0, str(source))
    from AFC2Upgrade import ROOT_FILES, verify
    from AFCAlphaSupervisor import package_version
    from EDAPUpdater import validate
    from AFC2Registry import manifest, validate_archive
    from AFC2Survey import program_payload
    from AFC2Packages import check_origin
    from AFC2SetupPrepare import prepare
    from AFC2Portable import program_errors
    import test_afc52_flight as protected_flight

    payload = staging / "payload/AFC-update.zip"
    assert not list(staging.rglob('*.pdf')), 'Program staging must not contain PDF manuals'
    assert not (staging / 'Dokumentation').exists(), 'Manuals must remain in repository docs/'
    verify(payload)
    version = package_version(payload)
    assert version == "0.1.81", version
    with tempfile.TemporaryDirectory(prefix="afc-preview-archive-check-") as temporary:
        root = Path(temporary).resolve()
        nav = root / "navigation"
        nav.mkdir()
        paths = validate(payload, nav, version)
        descriptor = manifest(nav, allow_legacy=False)
        assert descriptor["type"] == "afc.navigation"
        program_payload(nav, nav, descriptor)
        offer = dict(name="FC", version=version, tag="v2.0.0-alpha.52",
                     commit="ba2bb2f298a2bd688b9cc589dae2be6eff8d814f")
        origin = check_origin(nav, offer)
        assert origin["preview"]["derived"] is True
        with zipfile.ZipFile(payload) as archive:
            assert sorted(archive.namelist()) == paths
            assert all((nav / name).read_bytes() == archive.read(name) for name in paths)
        rescue = root / "rescue"
        rescue.mkdir()
        rescue_descriptor, rescue_paths = validate_archive(srs, rescue)
        program_payload(rescue, rescue, rescue_descriptor)
        assert rescue_descriptor["type"] == "afc.star-recovery-test"
        assert rescue_descriptor["version"] == "0.1.21"
        assert not (nav / "vssb").exists() and not (rescue / "vssb").exists()
        assert not list(nav.rglob('*.pdf')) and not list(rescue.rglob('*.pdf'))

    with tempfile.TemporaryDirectory(prefix="afc-preview-first-install-") as temporary:
        target = Path(temporary).resolve()
        for name in ROOT_FILES:
            shutil.copyfile(staging / name, target / name)
        shutil.copytree(staging / "payload", target / "payload")
        supervisor = prepare(target)
        assert supervisor.slot_ids == ("A", "B")
        assert all(supervisor.version(slot) == "0.1.81" for slot in ("A", "B"))
        assert all(supervisor.slot_release(slot) == "2.0.0-alpha.52" for slot in ("A", "B"))
        assert supervisor.workers == {} and supervisor.active is None
        assert supervisor.broker is None and supervisor.bus is None
        assert not (target / "flight-computers/SRS").exists()
        assert not (target / "flight-computers/VSS").exists()
        assert program_errors(target) == []
        protected = [protected_flight.compare(protected_flight.files(source),
                     protected_flight.files(target / 'flight-computers' / slot), slot)
                     for slot in ('A', 'B')]
        assert all(row['protected'] == 24 and row['traces'] == 8 for row in protected)
        try:
            prepare(target)
        except RuntimeError as error:
            assert "existing flight computer directories" in str(error)
        else:
            raise AssertionError("Existing FC directories were not rejected")
        slot = supervisor.add_module(srs)
        assert slot == "SRS"
        assert supervisor.slot_ids == ("A", "B", "SRS")
        assert supervisor.module("SRS")["version"] == "0.1.21"
        assert supervisor.workers == {} and supervisor.active is None
        assert supervisor.broker is None and supervisor.bus is None
        assert not (target / "flight-computers/VSS").exists()
        assert program_errors(target) == []

    report = {
        "platform": platform.platform(), "python": platform.python_version(),
        "payload_sha256": sha(payload), "srs_envelope_sha256": sha(srs),
        "navigation_files": len(paths), "srs_files": len(rescue_paths),
        "protected_flight_checks": protected,
        "protected_baseline": "Manifest-pinned public Alpha52 source versus freshly staged A/B; no historical git lookup",
        "checks": {
            "original_sha256_verifier": True,
            "original_navigation_validator": True,
            "fc_release_name_preserved_and_origin_accepted": True,
            "extracted_navigation_bytes_match_payload": True,
            "original_srs_envelope_and_module_validator": True,
            "original_program_payload_gate": True,
            "original_first_install_prepare_A_and_B": True,
            "navigation_engine_0_1_81_and_supervisor_alpha52": True,
            "original_program_errors_empty": True,
            "existing_A_B_directories_rejected": True,
            "original_optional_add_module_SRS": True,
            "VSS_never_installed": True,
            "no_workers_broker_or_data_bus_started": True,
            "24_protected_sources_and_8_original_mock_sequences_per_slot": True,
            "manuals_and_PDFs_excluded_from_program_packages": True,
        },
        "not_tested": ["Windows Python dependency installation", "native GUI launch",
                       "actual capture and recognition", "game commands", "live flight"],
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

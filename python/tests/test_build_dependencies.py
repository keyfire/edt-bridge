"""Keep the native build classpaths and packaged resources aligned across supported host systems."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_native_builders_share_one_bundle_list_and_package_icons():
    bundles_file = ROOT / "scripts/build-bundles.txt"
    assert bundles_file.is_file(), "Shared scripts/build-bundles.txt is missing"
    entries = [
        line.strip()
        for line in bundles_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert entries, "scripts/build-bundles.txt must list compilation bundles"
    assert len(entries) == len(set(entries)), "Duplicate bundle entries in scripts/build-bundles.txt"
    assert not any(name.startswith("org.eclipse.swt.") for name in entries), (
        "Platform-specific SWT fragments must be resolved by each build script, not in build-bundles.txt"
    )

    powershell = (ROOT / "scripts/build-nomaven.ps1").read_text(encoding="utf-8")
    shell = (ROOT / "scripts/build-nomaven.sh").read_text(encoding="utf-8")
    for label, script in (("build-nomaven.ps1", powershell), ("build-nomaven.sh", shell)):
        assert "build-bundles.txt" in script, f"{label} must read scripts/build-bundles.txt"
        assert "plugin.xml" in script, f"{label} must package plugin.xml"
        assert "OSGI-INF" in script, f"{label} must package OSGI-INF"
        assert "icons" in script, f"{label} must package icons/"

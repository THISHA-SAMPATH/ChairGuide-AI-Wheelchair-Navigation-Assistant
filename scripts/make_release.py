"""
Pack ChairGuide into one zip that contains the built web app, so whoever uses it needs Python but not Node.js.

    python launch.py --setup-only      # builds the web app
    python scripts/make_release.py     # writes build/ChairGuide-<version>.zip

Only files that Git tracks and the web build go in, so keys in .env and local files stay out.
"""
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import launch  # noqa: E402


def files_to_pack(include_uncommitted: bool) -> list:
    dist = ROOT / "web" / "dist"
    if not launch.up_to_date(dist / "source-fingerprint.txt", launch.web_fingerprint()):
        sys.exit("The web build is missing or older than its source. First run: python launch.py --setup-only")
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8")
    if git("status", "--porcelain") and not include_uncommitted:
        sys.exit("There are changes that are not committed. Commit them first, or add --include-uncommitted for a try-out.")
    listed = git("ls-files", "-z", *(["--cached", "--others", "--exclude-standard"] if include_uncommitted else []))
    tracked = [ROOT / name for name in listed.split("\0") if name]
    return [p for p in tracked if p.is_file()] + sorted(p for p in dist.rglob("*") if p.is_file())


def main() -> Path:
    include_uncommitted = "--include-uncommitted" in sys.argv[1:]
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    out = ROOT / "build" / f"ChairGuide-{version}.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files_to_pack(include_uncommitted):
            info = zipfile.ZipInfo.from_file(path, f"ChairGuide-{version}/{path.relative_to(ROOT).as_posix()}")
            info.compress_type = zipfile.ZIP_DEFLATED
            if path.suffix == ".sh":                 # stays executable on macOS and Linux
                info.create_system, info.external_attr = 3, 0o100755 << 16
            archive.writestr(info, path.read_bytes())
    print(f"Saved {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return out


if __name__ == "__main__":
    main()

"""
Set up ChairGuide the first time, then start it and open the browser. Later starts skip what is already done.

    Windows:       double-click start.bat
    macOS, Linux:  ./start.sh
    anywhere:      python launch.py [--port 8000] [--no-browser] [--setup-only]

Uses only Python's standard library. Everything is installed inside this folder (.venv, web/node_modules, web/dist),
so deleting the folder removes it all.
"""
import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV, WEB = ROOT / ".venv", ROOT / "web"
MIN_PYTHON = (3, 12)
WEB_SOURCES = ("src", "public", "index.html", "package.json", "package-lock.json", "vite.config.ts",
               "tailwind.config.js", "postcss.config.js", "tsconfig.json", "tsconfig.app.json", "tsconfig.node.json")


class SetupError(Exception):
    """Something the person starting ChairGuide has to sort out. The message says what."""


def fingerprint(paths) -> str:
    """Changes when any of these files change. Line endings are ignored, because Git may convert them."""
    digest = hashlib.sha256()
    for path in paths:
        files = sorted((p for p in path.rglob("*") if p.is_file()), key=Path.as_posix) if path.is_dir() else [path] if path.is_file() else []
        for file in files:
            digest.update(file.relative_to(ROOT).as_posix().encode() + b"\0")
            digest.update(file.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def up_to_date(stamp: Path, value: str) -> bool:
    return stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == value


def run(command, **options) -> bool:
    try:
        return subprocess.run([str(c) for c in command], check=False, **options).returncode == 0
    except OSError:
        return False


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def web_fingerprint() -> str:
    return fingerprint(WEB / name for name in WEB_SOURCES)


def set_up_python() -> None:
    stamp = VENV / "chairguide-installed.txt"
    wanted = f"{sys.version_info[0]}.{sys.version_info[1]} " + fingerprint([ROOT / "requirements.txt", ROOT / "requirements-sim.txt"])
    if up_to_date(stamp, wanted) and venv_python().is_file():
        return
    print("Installing the Python packages. The first time takes a few minutes.", flush=True)
    if not run([sys.executable, "-m", "venv", "--clear", VENV]):
        raise SetupError("Could not create the .venv folder. On Debian or Ubuntu, first run: sudo apt install python3-venv")
    pip = [venv_python(), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r"]
    if run([*pip, ROOT / "requirements-sim.txt"]):
        stamp.write_text(wanted, encoding="utf-8")
        return
    print("\nThe 3D physics could not be installed. Trying without it; the 3D simulator will not work.", flush=True)
    if not run([*pip, ROOT / "requirements.txt"]):
        raise SetupError("Could not install the Python packages. Check the internet connection and start again.")


def set_up_web() -> None:
    dist = WEB / "dist"
    stamp, wanted = dist / "source-fingerprint.txt", web_fingerprint()
    if up_to_date(stamp, wanted) and (dist / "index.html").is_file():
        return
    npm = shutil.which("npm")
    if npm is None:
        if (dist / "index.html").is_file():
            print("Node.js is missing, so the web app was not rebuilt. Using the existing, older build.", flush=True)
            return
        raise SetupError("The web app has to be built once, which needs Node.js 22 or newer: https://nodejs.org\n"
                         "Install it and start again, or use a release zip, which contains the built web app.")
    print("Building the web app. The first time takes a few minutes.", flush=True)
    lock_stamp, lock = WEB / "node_modules" / "chairguide-installed.txt", fingerprint([WEB / "package-lock.json"])
    environment = {**os.environ, "PUPPETEER_SKIP_DOWNLOAD": "true"}      # only the screenshot script needs that browser
    if not up_to_date(lock_stamp, lock):
        if not run([npm, "ci", "--no-audit", "--no-fund"], cwd=WEB, env=environment):
            raise SetupError("Could not install the web packages. Check the internet connection and start again.")
        lock_stamp.write_text(lock, encoding="utf-8")
    if not run([npm, "run", "build"], cwd=WEB, env=environment):
        raise SetupError("Could not build the web app. The messages above say why. Node.js 22 or newer is needed.")
    stamp.write_text(wanted, encoding="utf-8")


def is_running(port: int) -> bool:
    """Is ChairGuide, and not some other program, answering on this port?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as reply:
            return "kinematics_engine" in json.load(reply).get("services", {})
    except (OSError, ValueError, AttributeError):
        return False


def port_is_taken(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def start(port: int, browser: bool) -> int:
    address = f"http://localhost:{port}"
    if is_running(port):
        print(f"ChairGuide is already running at {address}")
        if browser:
            webbrowser.open(address)
        return 0
    if port_is_taken(port):
        raise SetupError(f"Another program is using port {port}. Close it, or run: python launch.py --port {port + 1}")
    server = subprocess.Popen([str(venv_python()), str(ROOT / "run.py")], cwd=ROOT, env={**os.environ, "CHAIRGUIDE_PORT": str(port)})
    try:
        for _ in range(240):
            if server.poll() is not None:
                raise SetupError("ChairGuide stopped while starting. The messages above say why.")
            if is_running(port):
                break
            time.sleep(0.5)
        else:
            raise SetupError("ChairGuide did not start within two minutes.")
        print(f"\nChairGuide is ready at {address}\nKeep this window open. Press Ctrl+C here to stop.\n", flush=True)
        if browser:
            webbrowser.open(address)
        return server.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(10)
            except subprocess.TimeoutExpired:
                server.kill()


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    parser.add_argument("--setup-only", action="store_true", help="install and build, but do not start")
    args = parser.parse_args(arguments)
    try:
        if sys.version_info < MIN_PYTHON:
            raise SetupError(f"ChairGuide needs Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer. This is {sys.version.split()[0]}. "
                             "Get it from https://www.python.org/downloads/")
        set_up_python()
        set_up_web()
        if args.setup_only:
            print("ChairGuide is set up.")
            return 0
        return start(args.port, not args.no_browser)
    except SetupError as problem:
        print(f"\n{problem}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 1


if __name__ == "__main__":
    sys.exit(main())

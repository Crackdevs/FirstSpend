"""One-command launcher for the loopback-only FirstSpend demo."""
from importlib.metadata import PackageNotFoundError, version
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request
import venv

ROOT = Path(__file__).resolve().parent


def installed():
    try:
        for spec in (ROOT / "requirements.txt").read_text(encoding="utf8").splitlines():
            if not spec.strip() or spec.lstrip().startswith("#"):
                continue
            name, wanted = spec.strip().split("==")
            if version(name) != wanted:
                return False
        return True
    except PackageNotFoundError:
        return False


def local_python():
    if installed():
        return Path(sys.executable)
    base = ROOT / ".venv"
    exe = base / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not exe.exists():
        print("Creating an isolated environment in .venv", flush=True)
        venv.create(base, with_pip=True)
    subprocess.run([str(exe), "-m", "pip", "install", "--disable-pip-version-check",
                    "-r", "requirements.txt"], cwd=ROOT, check=True)
    return exe


def main():
    if sys.version_info < (3, 11):
        sys.exit("Use Python 3.11 or newer.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true", help="Run offline tests and exit.")
    parser.add_argument("--check-ledger", action="store_true", help="Verify the order-bound Testnet evidence.")
    parser.add_argument("--check-wallet", action="store_true", help="Read back the returning buyer and recovery evidence.")
    parser.add_argument("--port", default=18479, type=int)
    args = parser.parse_args()
    if args.test:
        cmd = ["-m", "unittest", "discover", "-s", "tests", "-v"]
    elif args.check_ledger:
        cmd = ["evidence.py"]
    elif args.check_wallet:
        cmd = ["exercise.py"]
    else:
        if not 1024 <= args.port <= 65535:
            parser.error("Choose a port between 1024 and 65535.")
        url = f"http://127.0.0.1:{args.port}/"
        try:
            request = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with request.open(url + "api/health", timeout=2) as reply:
                if json.load(reply) == {"network": "stellar:testnet", "status": "ready", "version": 2}:
                    print("FirstSpend is already running at", url)
                    return
            sys.exit("This port is busy. Try python run.py --port 18480")
        except (urllib.error.HTTPError, json.JSONDecodeError):
            sys.exit("This port is busy. Try python run.py --port 18480")
        except urllib.error.URLError:
            pass
        cmd = ["server.py", "--port", str(args.port)]
    try:
        sys.exit(subprocess.call([str(local_python()), "-B", *cmd], cwd=ROOT))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

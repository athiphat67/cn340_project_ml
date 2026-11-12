"""Prepare an isolated Windows Python for the existing MetaTrader Mac Wine prefix."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1]
URL = 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip'
SHA256 = '009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b'
DEFAULT = Path.home() / 'Library/Application Support/CN340/mt5-python'


def setup(destination):
    destination = Path(destination).expanduser()
    if not destination.is_absolute() or destination.exists():
        raise ValueError('destination must be an absolute path that does not exist')
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.mt5-python-', dir=destination.parent))
    try:
        with urlopen(URL, timeout=60) as response:
            data = response.read(20_000_001)
        if len(data) > 20_000_000 or hashlib.sha256(data).hexdigest() != SHA256:
            raise ValueError('official Windows Python archive checksum mismatch')
        archive = stage / 'python.zip'
        archive.write_bytes(data)
        with zipfile.ZipFile(archive) as source:
            source.extractall(stage)
        archive.unlink()
        requirements = ROOT / 'src/live_fetcher/requirements_mt5_mac_bridge.txt'
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--only-binary=:all:', '--platform', 'win_amd64',
                        '--python-version', '311', '--implementation', 'cp', '--abi', 'cp311',
                        '--target', str(stage / 'packages'), '-r', str(requirements)], check=True, timeout=180)
        with (stage / 'python311._pth').open('a') as handle:
            handle.write('\npackages\n')
        os.rename(stage, destination)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path, default=DEFAULT)
    args = parser.parse_args()
    setup(args.destination)
    print('Isolated Windows Python prepared:', args.destination / 'python.exe')


if __name__ == '__main__':
    main()

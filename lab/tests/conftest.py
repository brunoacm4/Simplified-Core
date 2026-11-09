"""Shared paths and helpers for the lab's tests (notes/adr/0005)."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
OPEN5GS = ROOT / 'open5gs'
UERANSIM = ROOT / 'UERANSIM'


def run(args, cwd=None):
    """Runs a command and returns its stdout as bytes. A non-zero exit fails the test."""
    r = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True)
    assert r.returncode == 0, f"{' '.join(map(str, args))}: {r.stderr.decode(errors='replace')}"
    return r.stdout


def source(path):
    """A source file of the Open5GS fork, as text."""
    return (OPEN5GS / path).read_text()


def section(text, start, end):
    """The lines from the first match of start up to the next match of end."""
    m = re.search(start, text)
    assert m, f'no {start!r}'
    n = re.search(end, text[m.end():])
    return text[m.start():m.end() + n.start()] if n else text[m.start():]


@pytest.fixture(scope='session')
def docker():
    if not shutil.which('docker'):
        pytest.skip('docker is not available')

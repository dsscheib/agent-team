#!/usr/bin/env python3
"""Inspect KiCad automation prerequisites without modifying a board or settings.

kicad-python (import kipy) is looked for in $KICAD_PYTHON, then in the venv
~/.local/share/kicad-python, then in the Python running this script.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_VENV_PYTHON = Path.home() / '.local/share/kicad-python/bin/python'


def require_board(client, expected):
    """Return only an IPC board whose saved path matches the intended board."""
    expected = Path(expected).expanduser().resolve(strict=True)
    if not expected.is_file() or expected.suffix != '.kicad_pcb':
        raise ValueError(f'Expected an existing .kicad_pcb file: {expected}')
    board = client.get_board()
    filename = Path(board.name)
    if not filename.is_absolute():
        # KiCad 10 sends the basename alongside the absolute project directory.
        directory = Path(board.document.project.path)
        if not directory.is_absolute() or filename.parts != (filename.name,):
            raise ValueError('Editor did not report a verifiable absolute board path')
        filename = directory / filename
    actual = filename.resolve(strict=True)
    if actual != expected or not actual.is_file():
        raise ValueError(f'Editor board mismatch: expected {expected}, got {actual}')
    return board


# The outer process may be using a Python that cannot import kipy. Load this guard in the same
# isolated interpreter and IPC connection used for the version probe.
PROBE = '''
import importlib.metadata as m
import json, runpy, sys
try:
    import kipy
    version = m.version("kicad-python")
except (ImportError, m.PackageNotFoundError):
    raise SystemExit
result = {"version": version, "status": "unknown", "matched": False}
try:
    client = kipy.KiCad(timeout_ms=2000)
    result["status"] = str(client.get_version())
except Exception as e:
    result["status"] = "unreachable: " + type(e).__name__
else:
    if len(sys.argv) > 2:
        try:
            guard = runpy.run_path(sys.argv[1])["require_board"]
            guard(client, sys.argv[2])
        except (ValueError, OSError) as e:
            result["status"] += " | board unverified: " + str(e)
        except Exception as e:
            result["status"] += " | board unverified: " + type(e).__name__
        else:
            result["matched"] = True
print(json.dumps(result))
'''


def kipy_interpreters():
    seen = []
    for candidate in (os.environ.get('KICAD_PYTHON'), str(DEFAULT_VENV_PYTHON), sys.executable):
        if candidate and Path(candidate).is_file() and candidate not in seen:
            seen.append(candidate)
    return seen


def probe(python, expected=None):
    command = [python, '-I', '-c', PROBE, str(Path(__file__).resolve())]
    if expected is not None:
        command.append(str(expected))
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=20)
        if not result.returncode and result.stdout.strip():
            return json.loads(result.stdout.splitlines()[-1])
    except (OSError, subprocess.TimeoutExpired, ValueError) as ex:
        return {'version': None, 'status': f'probe failed: {type(ex).__name__}', 'matched': False}
    return {'version': None, 'status': 'kipy unavailable', 'matched': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-board', type=Path,
                        help='Require a verified IPC path match to this saved .kicad_pcb')
    args = parser.parse_args(argv)
    expected = args.expected_board
    if expected is not None:
        expected = expected.expanduser().resolve()
        if expected.suffix != '.kicad_pcb' or not expected.is_file():
            parser.error('--expected-board must name an existing .kicad_pcb file')
    cli = shutil.which('kicad-cli')
    print('KiCad CLI:', cli or 'NOT FOUND')
    if cli:
        result = subprocess.run([cli, 'version'], capture_output=True, text=True)
        version = (result.stdout or result.stderr).strip()
        print('Version:', version)
        if not version.startswith('10.'):
            print('WARNING: these tools target KiCad 10')
    evidence = None
    for python in kipy_interpreters():
        evidence = probe(python, expected)
        if evidence['version']:
            print(f'kicad-python {evidence["version"]}: {python}')
            print(f'  PCB Editor API: {evidence["status"]}')
            break
    if not evidence or not evidence['version']:
        print('kicad-python (kipy) unavailable. See README to install it in a dedicated venv.')
    print('Schematics: native .kicad_sch editing; KiCad 10 has no schematic IPC editing API.')
    print('Git:', shutil.which('git') or 'not found')
    if expected is None:
        print('PCB path unverified. Use --expected-board before live edits.')
        return 0
    if evidence and evidence['matched']:
        print(f'IPC BOARD MATCH: {expected}')
        return 0
    print(f'IPC BOARD NOT VERIFIED: {expected}. Do not edit via IPC.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Run KiCad ERC and DRC with schematic parity without modifying the source design.

Each root-level *.kicad_pro names one project. Hierarchical subsheets are checked
through the root schematic, never on their own.
"""
import argparse
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CHECKS = (('sch', 'erc', '.kicad_sch'), ('pcb', 'drc', '.kicad_pcb'))


def expected_checks(root):
    for pro in sorted(root.glob('*.kicad_pro')):
        if pro.is_file():
            for kind, command, suffix in CHECKS:
                yield kind, command, pro.with_suffix(suffix)


def checks(root):
    return [(kind, command, source) for kind, command, source in expected_checks(root) if source.is_file()]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--project', type=Path, default=Path('.'), help='Directory holding the .kicad_pro file(s)')
    ap.add_argument('--output', type=Path, help='Report directory (default: PROJECT/reports/kicad)')
    ap.add_argument('--require-complete', action='store_true',
                    help='Fail if an expected schematic, board, check, or fresh report is missing')
    args = ap.parse_args(argv)
    root = args.project.expanduser().resolve()
    if not root.is_dir():
        ap.error('project directory does not exist')
    expected = list(expected_checks(root))
    if not expected:
        print('SKIP ERC and DRC: no root-level .kicad_pro files found', file=sys.stderr)
        return 1 if args.require_complete else 2
    cli = shutil.which('kicad-cli')
    if cli:
        try:
            result = subprocess.run([cli, 'version'], capture_output=True, text=True)
            print('KiCad:', result.stdout.strip() or result.stderr.strip())
        except OSError as ex:
            print(f'KiCad version unavailable: {ex}', file=sys.stderr)
    output = args.output.expanduser().resolve() if args.output else root / 'reports' / 'kicad'
    executed = skipped = 0
    exitcode = 0
    for typ, cmd, source in expected:
        reason = ('design file missing' if not source.is_file()
                  else 'kicad-cli not found' if not cli else None)
        if reason:
            print(f'SKIP {cmd.upper()} {source.name}: {reason}')
            skipped += 1
            continue
        report = output / f'{source.stem}-{cmd}.rpt'
        try:
            output.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.verify-', dir=output) as tmp:
                candidate = Path(tmp) / report.name
                command = [cli, typ, cmd, '--exit-code-violations', '--output', str(candidate)]
                if typ == 'pcb':
                    command.append('--schematic-parity')
                command.append(str(source))
                print('RUN:', shlex.join(command), flush=True)
                rc = subprocess.run(command, cwd=root).returncode
                executed += 1
                fresh = candidate.is_file() and candidate.stat().st_size > 0
                if fresh:
                    candidate.replace(report)
                print(f'EXECUTED {cmd.upper()} {source.name}: exit={rc}, '
                      + (f'fresh report={report}' if fresh else 'no fresh report (older reports are not evidence)'))
                if rc or (args.require_complete and not fresh):
                    exitcode = max(exitcode, 1)
        except OSError as ex:
            print(f'ERROR {cmd.upper()} {source.name}: {ex}', file=sys.stderr)
            exitcode = 2
    print(f'Checks: {executed} executed, {skipped} skipped, {len(expected)} expected')
    if not cli:
        return 2
    if args.require_complete and skipped:
        return max(exitcode, 1)
    return exitcode if executed else 2


if __name__ == '__main__':
    sys.exit(main())

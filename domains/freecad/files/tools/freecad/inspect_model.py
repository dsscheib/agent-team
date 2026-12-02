#!/usr/bin/env python3
"""Report FreeCAD geometry without saving changes to the source document."""
import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path


def inspect(doc, final_feature=None, expected_solids=1):
    items = []
    requested = None
    for obj in doc.Objects:
        shape = getattr(obj, 'Shape', None)
        if shape is None or shape.isNull():
            continue
        bb = shape.BoundBox
        volume = float(shape.Volume)
        item = {'object': obj.Name, 'type': obj.TypeId, 'valid': bool(shape.isValid()),
                'solid_count': len(shape.Solids), 'volume_mm3': volume if math.isfinite(volume) else None,
                'envelope_mm': [round(bb.XLength, 3), round(bb.YLength, 3), round(bb.ZLength, 3)]}
        items.append(item)
        if obj.Name == final_feature:
            requested = item
    report = {'shapes': items, 'all_shapes_valid': bool(items) and all(row['valid'] for row in items),
              'mode': 'report-only' if final_feature is None else 'final-feature gate'}
    if final_feature is not None:
        volume = requested['volume_mm3'] if requested else None
        gate = {'object': final_feature, 'found_non_null_shape': requested is not None,
                'shape_valid': requested['valid'] if requested else None,
                'solid_count': requested['solid_count'] if requested else None,
                'expected_solid_count': expected_solids,
                'solid_count_matches': requested['solid_count'] == expected_solids if requested else None,
                'positive_volume': (volume is not None and volume > 0) if requested else None}
        gate['passed'] = all(gate[key] is True for key in (
            'found_non_null_shape', 'shape_valid', 'solid_count_matches', 'positive_volume'))
        report['final_feature'] = gate
    return report


def freecad_command():
    exe = shutil.which('FreeCADCmd') or shutil.which('freecadcmd')
    if exe:
        return [exe]
    if flatpak := shutil.which('flatpak'):
        return [flatpak, 'run', '--command=FreeCADCmd', 'org.freecad.FreeCAD']
    return None


def run_in_freecad(args):
    command = freecad_command()
    if not command:
        print('FreeCADCmd not found. Install FreeCAD or its Flatpak.', file=sys.stderr)
        return 2
    # FreeCAD imports positional .py files instead of running them as __main__ and its
    # option parser can consume script flags. Pass arguments explicitly through the console.
    script = str(Path(__file__).resolve())
    line = f'import runpy; raise SystemExit(runpy.run_path({script!r})["main"]({args!r}))\n'
    try:
        return subprocess.run([*command, '-c'], input=line, text=True).returncode
    except OSError as ex:
        print(f'Cannot launch FreeCADCmd: {ex}', file=sys.stderr)
        return 2


def main(argv=None, app=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path, help='Source .FCStd model')
    parser.add_argument('--final-feature', help='Gate an exact internal FreeCAD object Name (not its Label)')
    parser.add_argument('--expected-solids', type=int, help='Expected positive solid count for the final feature (default: 1)')
    parser.add_argument('--output', type=Path, default=Path('reports'), help='Directory for the JSON evidence')
    args = parser.parse_args(argv)
    source = args.model.expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != '.fcstd':
        parser.error(f'Not an existing .FCStd model: {source}')
    if args.expected_solids is not None and (args.expected_solids < 1 or not args.final_feature):
        parser.error('--expected-solids must be positive and requires --final-feature')
    if app is None:
        try:
            import FreeCAD as app
        except ImportError:
            if __name__ == '__main__':
                return run_in_freecad(argv)
            print('FreeCAD Python module did not load inside FreeCADCmd.', file=sys.stderr)
            return 2
    try:
        doc = app.openDocument(str(source))
        try:
            doc.recompute()
            report = {'source': str(source), **inspect(doc, args.final_feature, args.expected_solids or 1)}
        finally:
            app.closeDocument(doc.Name)
        args.output.mkdir(parents=True, exist_ok=True)
        out = args.output / f'{source.stem}-geometry.json'
        evidence = json.dumps(report, indent=2, allow_nan=False)
        out.write_text(evidence + '\n', encoding='utf-8')
    except (OSError, RuntimeError, ValueError) as ex:
        print(f'Geometry inspection failed: {ex}', file=sys.stderr)
        return 2
    print(evidence)
    print(f'Report: {out}')
    return 0 if not args.final_feature or report['final_feature']['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
elif __name__ == Path(__file__).stem:
    # Compatibility for FreeCADCmd opening this script as a positional .py file.
    for index, arg in enumerate(sys.argv[1:], 1):
        if Path(arg).name == Path(__file__).name:
            raise SystemExit(main(sys.argv[index + 1:]))

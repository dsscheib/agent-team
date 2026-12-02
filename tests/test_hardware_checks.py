import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def load_tool(domain, name):
    path = ROOT / f'domains/{domain}/files/tools/{domain}/{name}.py'
    spec = importlib.util.spec_from_file_location(f'test_{domain}_{name}', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class KiCadValidationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.out = self.root / 'reports'
        self.verify = load_tool('kicad', 'verify')
        self.doctor = load_tool('kicad', 'doctor')
        self.calls = []

    def run_tool(self, tool, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = tool.main(args)
        return rc, out.getvalue(), err.getvalue()

    def run_verify(self, complete, cli=True, report=True, check_rc=0):
        self.calls.clear()

        def run(command, **kwargs):
            if command[1] == 'version':
                return NS(stdout='10.0.8\n', stderr='', returncode=0)
            self.calls.append(command)
            if report:
                Path(command[command.index('--output') + 1]).write_text('fresh evidence\n')
            return NS(returncode=check_rc)

        flags = ['--require-complete'] if complete else []
        with (patch.object(self.verify.shutil, 'which', return_value='/test/kicad-cli' if cli else None),
              patch.object(self.verify.subprocess, 'run', side_effect=run)):
            return self.run_tool(self.verify, '--project', str(self.root), '--output', str(self.out), *flags)

    def test_partial_checks_are_reported_and_only_gate_opt_in(self):
        for suffix in ('.kicad_pro', '.kicad_sch'):
            (self.root / f'design{suffix}').touch()
        (self.root / 'unrelated_subsheet.kicad_sch').touch()
        rc, out, err = self.run_verify(complete=False)
        self.assertEqual(rc, 0, err)
        self.assertIn('EXECUTED ERC design.kicad_sch: exit=0', out)
        self.assertIn('SKIP DRC design.kicad_pcb: design file missing', out)
        self.assertNotIn('unrelated_subsheet', out)
        self.assertEqual(self.run_verify(complete=True)[0], 1)
        self.assertEqual(len(self.calls), 1)

    def test_full_pair_runs_parity_and_requires_fresh_reports(self):
        for suffix in ('.kicad_pro', '.kicad_sch', '.kicad_pcb'):
            (self.root / f'design{suffix}').touch()
        rc, out, err = self.run_verify(complete=True)
        self.assertEqual(rc, 0, err)
        self.assertIn('2 executed, 0 skipped, 2 expected', out)
        self.assertEqual(len(self.calls), 2)
        erc, drc = self.calls
        self.assertNotIn('--schematic-parity', erc)
        self.assertIn('--schematic-parity', drc)
        self.assertTrue((self.out / 'design-erc.rpt').is_file())
        rc, out, _ = self.run_verify(complete=True, report=False)
        self.assertEqual(rc, 1)
        self.assertIn('no fresh report (older reports are not evidence)', out)
        self.assertTrue((self.out / 'design-erc.rpt').is_file())
        self.assertEqual(self.run_verify(complete=True, check_rc=5)[0], 1)

    def test_missing_cli_and_no_projects_are_explicit(self):
        rc, _, err = self.run_verify(complete=True)
        self.assertEqual(rc, 1)
        self.assertIn('no root-level .kicad_pro', err)
        for suffix in ('.kicad_pro', '.kicad_sch', '.kicad_pcb'):
            (self.root / f'design{suffix}').touch()
        rc, out, _ = self.run_verify(complete=True, cli=False)
        self.assertEqual(rc, 2)
        self.assertIn('SKIP ERC design.kicad_sch: kicad-cli not found', out)
        self.assertIn('SKIP DRC design.kicad_pcb: kicad-cli not found', out)
        self.assertFalse(self.out.exists())

    def test_ipc_rejects_same_basename_in_another_worktree_and_unverifiable_path(self):
        expected = self.root / 'worktree-a' / 'same.kicad_pcb'
        other = self.root / 'worktree-b' / expected.name
        for p in (expected, other):
            p.parent.mkdir()
            p.touch()
        project = NS(path=str(other.parent))
        board = NS(name=other.name, document=NS(project=project))
        client = NS(get_board=Mock(return_value=board))
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            self.doctor.require_board(client, expected)
        project.path = 'relative'
        with self.assertRaisesRegex(ValueError, 'verifiable absolute'):
            self.doctor.require_board(client, expected)
        project.path = str(expected.parent)
        self.assertIs(self.doctor.require_board(client, expected), board)
        board.name = str(expected)
        self.assertIs(self.doctor.require_board(client, expected), board)
        board.name = '../same.kicad_pcb'
        with self.assertRaisesRegex(ValueError, 'verifiable absolute'):
            self.doctor.require_board(client, expected)
        board.name = ''
        with self.assertRaisesRegex(ValueError, 'verifiable absolute'):
            self.doctor.require_board(client, expected)

    def test_doctor_cli_requires_positive_match_not_just_a_version(self):
        p = self.root / 'board.kicad_pcb'
        p.touch()
        with (patch.object(self.doctor.shutil, 'which', return_value=None),
              patch.object(self.doctor, 'kipy_interpreters', return_value=['test-python']),
              patch.object(self.doctor, 'probe', return_value={'version': '0.8.0', 'status': '10.0.8',
                                                              'matched': False}) as probe):
            rc, out, err = self.run_tool(self.doctor, '--expected-board', str(p))
            self.assertEqual(rc, 1)
            self.assertIn('PCB Editor API: 10.0.8', out)
            self.assertIn('IPC BOARD NOT VERIFIED', err)
            probe.assert_called_with('test-python', p)
            probe.return_value['matched'] = True
            rc, out, err = self.run_tool(self.doctor, '--expected-board', str(p))
            self.assertEqual(rc, 0, err)
            self.assertIn(f'IPC BOARD MATCH: {p}', out)
            rc, out, _ = self.run_tool(self.doctor)
            self.assertEqual(rc, 0)
            self.assertIn('PCB path unverified', out)


class FreeCADInspectionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.tool = load_tool('freecad', 'inspect_model')
        self.model = self.root / 'fixture.FCStd'
        self.model.write_text('mock input, not to be modified')
        self.output = self.root / 'reports'
        self.result = self.output / 'fixture-geometry.json'

    def shape(self, name, valid=True, solids=1, volume=1.25, null=False):
        return NS(Name=name, TypeId='PartDesign::Feature',
                  Shape=NS(isNull=lambda: null, isValid=lambda: valid, Solids=[None] * solids, Volume=volume,
                           BoundBox=NS(XLength=1.0, YLength=2.0, ZLength=3.0)))

    def inspect(self, shapes, *arguments):
        doc = NS(Objects=shapes, Name='fixture', recompute=Mock())
        app = NS(openDocument=Mock(return_value=doc), closeDocument=Mock())
        with contextlib.redirect_stdout(io.StringIO()):
            code = self.tool.main([str(self.model), '--output', str(self.output), *arguments], app=app)
        app.closeDocument.assert_called_once_with(doc.Name)
        self.assertEqual(self.model.read_text(), 'mock input, not to be modified')
        return code, json.loads(self.result.read_text())

    def test_report_only_inventory_does_not_gate_intermediate_shapes(self):
        rc, report = self.inspect([self.shape('Intermediate', valid=False, solids=0, volume=0),
                                   self.shape('Final')])
        self.assertEqual(rc, 0)
        self.assertFalse(report['all_shapes_valid'])
        self.assertEqual(report['mode'], 'report-only')
        self.assertNotIn('final_feature', report)

    def test_named_final_feature_gates_three_independent_properties(self):
        for options, failed in [({'valid': False}, 'shape_valid'), ({'solids': 2}, 'solid_count_matches'),
                                ({'volume': 0}, 'positive_volume'), ({'volume': float('nan')}, 'positive_volume')]:
            with self.subTest(options=options):
                rc, report = self.inspect([self.shape('Final', **options)], '--final-feature', 'Final')
                self.assertEqual(rc, 1)
                gate = report['final_feature']
                self.assertTrue(gate['found_non_null_shape'])
                self.assertFalse(gate[failed])
                for key in {'shape_valid', 'solid_count_matches', 'positive_volume'} - {failed}:
                    self.assertTrue(gate[key])
                self.assertFalse(gate['passed'])
        rc, report = self.inspect([self.shape('Construction', valid=False), self.shape('Final', solids=2, volume=0.00001)],
                                  '--final-feature', 'Final', '--expected-solids', '2')
        self.assertEqual(rc, 0)
        self.assertFalse(report['all_shapes_valid'])
        self.assertTrue(report['final_feature']['passed'])

    def test_missing_or_null_final_feature_is_not_assumed_valid(self):
        for shapes in ([], [self.shape('Final', null=True)]):
            rc, report = self.inspect(shapes, '--final-feature', 'Final')
            self.assertEqual(rc, 1)
            self.assertFalse(report['final_feature']['found_non_null_shape'])
            self.assertIsNone(report['final_feature']['shape_valid'])

    def test_console_runner_passes_args_without_shell_and_preserves_exit(self):
        with (patch.object(self.tool, 'freecad_command', return_value=['/test/FreeCADCmd']),
              patch.object(self.tool.subprocess, 'run', return_value=NS(returncode=1)) as run):
            self.assertEqual(self.tool.run_in_freecad(['file with spaces.FCStd', '--final-feature', 'Body']), 1)
        argv, kwargs = run.call_args
        self.assertEqual(argv, (['/test/FreeCADCmd', '-c'],))
        self.assertIn("['file with spaces.FCStd', '--final-feature', 'Body']", kwargs['input'])
        self.assertNotIn('shell', kwargs)

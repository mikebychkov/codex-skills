"""Compact contract, incremental decisions and permanent CLI; no model/network."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from validators.common import ROOT
from validators.evidence import compact, expand
from validators.performance import span, aggregate
from validators.report_builder import assemble, final_markdown, read_decisions
from validators.rule_registry import registry, rule_ids
from validators.validate_coverage import validate_report
from test_rule_coverage import report_for


class BuilderTests(unittest.TestCase):
    def setUp(self):
        self.manifest = registry()
        self.old = report_for(self.manifest)
        self.compact = compact(self.old)
        self.events = [{'kind': 'review', 'data': {'review_id': self.old['review_id'],
                        'target': self.old['target'], 'ruleset_sha256': self.manifest['sha256']}}]
        self.events += [{'kind': 'evidence', 'data': e} for e in self.compact['evidence_bank']]
        self.events += [{'kind': 'evaluation', 'data': e} for e in self.compact['evaluations']]

    def build(self):
        return assemble(self.events, self.manifest)[0]

    def test_deterministic_shared_evidence_complete(self):
        a = self.build(); b = self.build()
        self.assertEqual(a, b)
        self.assertEqual(len(a['evidence_bank']), 1)
        self.assertEqual(expand(a), self.old)
        self.assertEqual(validate_report(a, self.manifest)['classification'], 'VALID_COMPLETE')
        self.assertLess(len(json.dumps(a)), len(json.dumps(self.old)))

    def test_missing_evidence_reference(self):
        self.compact['evaluations'][0]['evidence_ids'] = ['missing']
        self.assertEqual(validate_report(self.compact, self.manifest)['classification'], 'INVALID')

    def test_duplicate_evidence_rejected(self):
        self.compact['evidence_bank'] *= 2
        self.assertEqual(validate_report(self.compact, self.manifest)['classification'], 'INVALID')

    def test_invalid_evidence_location(self):
        self.compact['evidence_bank'][0]['locations'][0]['start_line'] = -1
        self.assertEqual(validate_report(self.compact, self.manifest)['classification'], 'INVALID')

    def test_unknown_compact_fields_rejected(self):
        self.compact['evaluations'][0]['evidence'] = ['ambiguous']
        self.assertEqual(validate_report(self.compact, self.manifest)['classification'], 'INVALID')

    def test_incremental_partial_then_complete(self):
        pending = assemble(self.events[:-1], self.manifest, partial=True)
        self.assertEqual(len(pending['pending_rules']), 1)
        with self.assertRaisesRegex(ValueError, 'Missing rule'):
            assemble(self.events[:-1], self.manifest)
        self.assertEqual(validate_report(self.build(), self.manifest)['classification'], 'VALID_COMPLETE')

    def test_explicit_unverified_not_automatic_pass(self):
        entry = copy.deepcopy(self.compact['evaluations'][0])
        entry.update(status='UNVERIFIED', evidence_ids=[], limitations=['Not inspected'], needed=['Inspect source'])
        self.events.append({'kind': 'evaluation', 'data': entry})
        self.assertEqual(validate_report(self.build(), self.manifest)['classification'], 'VALID_INCOMPLETE')

    def finding(self, identity):
        return {'id': identity, 'priority': 'P2', 'title': 'Concrete defect',
                'evidence_ids': [self.compact['evidence_bank'][0]['evidence_id']],
                'body': 'A concrete failure path.', 'recommendation': 'Correct the condition.',
                'validation': 'Compared caller and changed source.'}

    def test_multiple_findings_per_rule_and_unmapped_finding(self):
        for fid in ['F1', 'F2', 'UNMAPPED']:
            self.events.append({'kind': 'finding', 'data': self.finding(fid)})
        e = copy.deepcopy(self.compact['evaluations'][0]);e.update(status='FAIL', finding_ids=['F1', 'F2'])
        self.events.append({'kind': 'evaluation', 'data': e})
        r, details, validations = assemble(self.events, self.manifest)
        v = validate_report(r, self.manifest)
        self.assertEqual(v['classification'], 'VALID_COMPLETE')
        with tempfile.TemporaryDirectory(prefix='review links ') as td:
            root = Path(td)
            repo = root / 'repository'
            source = repo / 'src' / 'Api.java'
            source.parent.mkdir(parents=True)
            source.write_text('class Api {}\n', encoding='utf-8')
            artifacts = root / 'reports'
            r['target']['repository'] = str(repo)
            text = final_markdown(r, v, details, validations, 'Fixture only',
                                  artifact_dir=artifacts)
            self.assertIn(f'[src/Api.java:10–15](<{source}:10>)', text)
            self.assertIn(f'[rule-coverage.json](<{artifacts / "rule-coverage.json"}>)', text)
            source.unlink()
            text = final_markdown(r, v, details, validations, 'Fixture only',
                                  artifact_dir=artifacts)
            self.assertIn('`src/Api.java:10–15`', text)
            self.assertNotIn(f'(<{source}:10>)', text)
        self.assertIn('UNMAPPED', text)
        self.assertIn('F1', text)
        self.assertNotIn('| JAVA-STYLE-001 | PASS', text)

    def test_stale_scope_and_duplicate_style_decisions_rejected(self):
        static = {'version': 1, 'review_id': 'wrong', 'target': self.old['target'], 'evaluations': [], 'findings': []}
        with self.assertRaisesRegex(ValueError, 'scope mismatch'):
            assemble(self.events, self.manifest, static)
        static.update(review_id=self.old['review_id'],evaluations=[self.old['evaluations'][2]])
        with self.assertRaisesRegex(ValueError, 'already supplied'):
            assemble(self.events, self.manifest, static)

    def test_static_findings_consumed_as_data(self):
        style = ['JAVA-STYLE-001', 'JAVA-STYLE-002']
        events = [e for e in self.events if e['kind'] != 'evaluation' or e['data']['rule_id'] not in style]
        static = {'version': 1, 'review_id': self.old['review_id'], 'target': self.old['target'],
                  'evaluations': [e for e in self.old['evaluations'] if e['rule_id'] in style], 'findings': []}
        r, _, _ = assemble(events, self.manifest, static)
        self.assertEqual(validate_report(r, self.manifest)['classification'], 'VALID_COMPLETE')

    def test_strict_jsonl(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/'decisions.jsonl';p.write_text('{"kind":"review","kind":"evidence"}\n')
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                read_decisions(p)

    def test_permanent_cli_and_timing_integrity(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); repo = root/'repo';repo.mkdir();state = root/'state'
            def git(*args):
                return subprocess.run(['git','-C',str(repo),*args],check=True,capture_output=True)
            git('init','-q');git('config','user.email','fixture@example.invalid');git('config','user.name','Fixture')
            (repo/'file').write_text('original');git('add','.');git('commit','-qm','fixture')
            env={**os.environ,'TARGET_REPO':str(repo),'REVIEW_STATE_DIR':str(state),'PYTHONDONTWRITEBYTECODE':'1'}
            for command in [['hooks/init-review/hook.py'], ['validators/rule_registry.py','--review-id','test-review','--write-artifacts']]:
                subprocess.run([sys.executable,*[str(ROOT/command[0]),*command[1:]]],env=env,check=True,capture_output=True)
            events=copy.deepcopy(self.events);events[0]['data']['target']['repository']=str(repo)
            inp=state/'decisions.jsonl';inp.write_text('\n'.join(json.dumps(e) for e in events)+'\n')
            with patch.dict(os.environ,env):
                with span('outer'):
                    with span('inner',files=2):
                        pass
                perf=aggregate(state)
            outer=next(e for e in perf['events'] if e['stage']=='outer');inner=next(e for e in perf['events'] if e['stage']=='inner')
            self.assertEqual(inner['parent_span_id'],outer['span_id'])
            self.assertGreaterEqual(outer['duration_ns'],inner['duration_ns'])
            p=subprocess.run([sys.executable,str(ROOT/'validators/report_builder.py'),'--input',str(inp)],env=env,cwd=root,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr+p.stdout)
            self.assertTrue((state/'review.md').is_file())
            self.assertEqual(json.loads((state/'review-performance.json').read_text())['model_processing'],'NOT_MEASURED')
            self.assertEqual(git('status','--porcelain').stdout,b'')
            self.assertEqual((repo/'file').read_text(),'original')
            self.assertFalse(list(state.glob('*.py')))
            # Existing validator accepts compact artifact directly.
            p=subprocess.run([sys.executable,str(ROOT/'validators/validate_coverage.py'),str(state/'rule-coverage.json')],env=env,capture_output=True)
            self.assertEqual(p.returncode,0,p.stdout+p.stderr)

    def test_trace_does_not_suppress_errors_without_safe_state(self):
        with patch.dict(os.environ, {'TARGET_REPO': '/missing', 'REVIEW_STATE_DIR': '/missing/state'}):
            with self.assertRaisesRegex(RuntimeError, 'original'):
                with span('failure'):
                    raise RuntimeError('original')

    def test_missing_rules_audited_by_validator(self):
        report = self.build()
        report['evaluations'].pop()
        self.assertEqual(validate_report(report, self.manifest)['classification'], 'INVALID')

    def test_compact_fail_without_concrete_location_rejected(self):
        self.events.append({'kind': 'finding', 'data': self.finding('F1')})
        e = copy.deepcopy(self.compact['evaluations'][0]);e.update(status='FAIL',finding_ids=['F1'])
        self.events.append({'kind': 'evaluation', 'data': e})
        r = self.build()
        r['evidence_bank'][0]['locations'] = []
        self.assertEqual(validate_report(r,self.manifest)['classification'],'INVALID')

    def test_overlapping_trace_intervals_are_not_double_counted(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/'review-performance.jsonl'
            events = [{'stage':'a','duration_ns':10,'start_ns':0,'end_ns':10,'start_wall_ns':0},
                      {'stage':'b','duration_ns':10,'start_ns':5,'end_ns':15,'start_wall_ns':5}]
            p.write_text('\n'.join(json.dumps(e) for e in events))
            self.assertEqual(aggregate(td)['measured_wall_ns'],15)

    def test_process_counter_epochs_are_not_compared(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'review-performance.jsonl'
            events=[{'stage':'a','duration_ns':10,'start_ns':0,'end_ns':10,'start_wall_ns':100},
                    {'stage':'b','duration_ns':10,'start_ns':0,'end_ns':10,'start_wall_ns':200}]
            p.write_text('\n'.join(json.dumps(e) for e in events))
            self.assertEqual(aggregate(td)['measured_wall_ns'],20)

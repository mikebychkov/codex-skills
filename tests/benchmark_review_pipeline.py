#!/usr/bin/env python3
"""Replay Python reporting against a local diff; NOT an LLM review or Maven run.

Writes only a fresh external state. All semantic decisions are explicitly
UNVERIFIED. Optional prior coverage is used solely to measure serialization sizes.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from validators.common import load_json
from validators.evidence import compact
from validators.rule_registry import rule_ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repository', type=Path)
    parser.add_argument('--source', default='HEAD')
    parser.add_argument('--target', default='staging')
    parser.add_argument('--previous-coverage', type=Path)
    args = parser.parse_args()
    repo = args.repository.resolve()
    state = Path(tempfile.mkdtemp(prefix='review-pipeline-parent-')) / 'state'
    env = {**os.environ, 'TARGET_REPO': str(repo), 'REVIEW_STATE_DIR': str(state),
           'PYTHONDONTWRITEBYTECODE': '1'}
    def command(script, *values):
        started = time.perf_counter_ns()
        proc = subprocess.run([sys.executable, str(ROOT / script), *map(str, values)],
                              env=env, capture_output=True, text=True)
        if proc.returncode not in (0, 3):
            raise RuntimeError(f'{script} failed: {proc.stderr}')
        return (time.perf_counter_ns() - started) / 1e9
    command('hooks/init-review/hook.py')
    command('validators/rule_registry.py', '--review-id', 'pipeline-benchmark', '--write-artifacts')
    analyzer_wall = command('static-analysis/run_checkstyle.py', '--source', args.source,
                            '--target', args.target, '--review-id', 'pipeline-benchmark')
    static = load_json(state / 'static-analysis-results.json')
    manifest = load_json(state / 'ruleset.json')
    events = [{'kind': 'review', 'data': {'review_id': 'pipeline-benchmark',
               'target': static['target'], 'ruleset_sha256': manifest['sha256']}}]
    for rid in rule_ids(manifest):
        if rid in ('JAVA-STYLE-001', 'JAVA-STYLE-002'):
            continue
        events.append({'kind': 'evaluation', 'data': {'rule_id': rid, 'status': 'UNVERIFIED',
            'reason': 'Benchmark only; no semantic review was performed.', 'evidence_ids': [],
            'finding_ids': [], 'limitations': ['No semantic inspection in this benchmark.'],
            'needed': ['Perform normal single-pass source review.']}})
    events.append({'kind': 'limitation', 'data': 'Python benchmark only; not a completed MR review. No Maven or LLM was run.'})
    decisions = state / 'review-decisions.jsonl'
    decisions.write_text('\n'.join(json.dumps(e) for e in events) + '\n')
    builder_wall = command('validators/report_builder.py', '--input', decisions,
                           '--static-results', state / 'static-analysis-results.json')
    command('hooks/verify-working-tree/hook.py')
    sizes = {p.name: p.stat().st_size for p in state.iterdir() if p.suffix in ('.json', '.md')}
    comparison = None
    if args.previous_coverage:
        previous = load_json(args.previous_coverage)
        packed = compact(previous)
        # Like-for-like: identical content/semantics, no dropped evidence or statuses.
        from validators.validate_coverage import validate_report
        from validators.render_coverage import render
        old_validation = validate_report(previous, previous['ruleset'])
        assert validate_report(packed, previous['ruleset']) == old_validation
        comparison = {'v1_bytes': args.previous_coverage.stat().st_size,
                      'v2_bytes': len(json.dumps(packed, sort_keys=True, separators=(',', ':')).encode()) + 1,
                      'v1_markdown_bytes': len(render(previous, old_validation).encode()),
                      'v2_markdown_bytes': len(render(packed, old_validation).encode())}
        (state / 'replayed-coverage-v2.json').write_text(json.dumps(packed, sort_keys=True, separators=(',', ':')) + '\n')
    summary = {'artifact_directory': str(state), 'analyzer_wall_seconds': analyzer_wall,
               'builder_wall_seconds': builder_wall, 'analysis_seconds': static['elapsed_seconds'],
               'execution': static['execution'], 'findings': len(static['findings']), 'sizes': sizes,
               'same_content_comparison': comparison,
               'model_time': 'NOT_MEASURED', 'end_to_end_review': 'NOT_RUN'}
    (state / 'benchmark-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Build review artifacts from incremental JSONL decisions, never generated code."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validators.common import external_state, load_json, write_artifact
from validators.evidence import EvidenceBank, compact
from validators.performance import span, publish, trace_context
from validators.rule_registry import registry, rule_ids
from validators.validate_coverage import summary, validate_report, EXIT_CODES
from validators.render_coverage import render
from validators.audit import append_event, audit_batch


def read_decisions(path):
    # Reuse strict duplicate-key/nonfinite JSON parsing for each incremental event.
    from validators.common import parse_json
    return [parse_json(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]


def assemble(events, manifest, static=None, *, partial=False):
    """Pure deterministic assembly. Later explicit evaluations revise earlier ones."""
    bank = EvidenceBank()
    header = None
    evaluations, findings, details = {}, {}, {}
    limitations, validations = [], []
    for event in events:
        if not isinstance(event, dict) or set(event) != {'kind', 'data'}:
            raise ValueError('Each decision must contain exactly kind and data')
        kind, data = event['kind'], deepcopy(event['data'])
        if kind == 'review':
            if header is not None:
                raise ValueError('Exactly one review identity required')
            if set(data) != {'review_id', 'target', 'ruleset_sha256'} or data['ruleset_sha256'] != manifest['sha256']:
                raise ValueError('Review identity/ruleset mismatch')
            header = data
        elif kind == 'evidence':
            bank.add(data)
        elif kind == 'evaluation':
            if data['rule_id'] not in rule_ids(manifest):
                raise ValueError('Unknown rule ID')
            evaluations[data['rule_id']] = data
        elif kind == 'finding':
            body = {k: data.pop(k) for k in ('body', 'recommendation', 'validation')}
            if any(not isinstance(v, str) or not v.strip() for v in body.values()):
                raise ValueError('Finding explanation, recommendation and validation required')
            if data['id'] in findings and findings[data['id']] != data:
                raise ValueError('Conflicting finding ID; reconcile before finalization')
            findings[data['id']], details[data['id']] = data, body
        elif kind in ('limitation', 'validation'):
            if not isinstance(data, str) or not data.strip():
                raise ValueError('Nonempty validation/limitation text required')
            (limitations if kind == 'limitation' else validations).append(data)
        else:
            raise ValueError('Unknown decision kind: ' + str(kind))
    if header is None:
        raise ValueError('Missing review identity')
    if static is not None:
        if static.get('review_id') != header['review_id'] or static['target'] != header['target']:
            raise ValueError('Static-analysis review ID/scope mismatch')
        static = compact({'version': 1, 'evaluations': static['evaluations'],
                          'findings': static['findings']}) if static.get('version', 1) == 1 else static
        for record in static['evidence_bank']:
            bank.add(record)
        for entry in static['evaluations']:
            if entry['rule_id'] not in ('JAVA-STYLE-001', 'JAVA-STYLE-002'):
                raise ValueError('Unexpected deterministic rule')
            if entry['rule_id'] in evaluations:
                raise ValueError('Deterministic evaluation already supplied; do not duplicate LLM style inspection')
            evaluations[entry['rule_id']] = entry
        for finding in static['findings']:
            if finding['id'] in findings:
                raise ValueError('Static finding ID collision')
            findings[finding['id']] = finding
            details[finding['id']] = {
                'body': finding['title'] + ' Confirmed added-line diagnostic from the committed source batch.',
                'recommendation': 'Replace the static import with qualified member calls.' if 'JAVA-STYLE-001' in finding['id'] else 'Use an import and the simple type name; preserve legitimate name conflicts.',
                'validation': 'Checkstyle, verified execution metadata and committed diff attribution.'}
    missing = [rid for rid in rule_ids(manifest) if rid not in evaluations]
    if partial:
        return {'review_id': header['review_id'], 'evaluated': list(evaluations),
                'pending_rules': missing, 'finding_ids': sorted(findings)}
    # Never silently turn missing decisions into PASS, N/A or even UNVERIFIED.
    if missing:
        raise ValueError('Missing rule evaluations: ' + ', '.join(missing))
    report = {'version': 2, 'review_id': header['review_id'], 'target': header['target'],
              'ruleset': manifest, 'evidence_bank': bank.list(),
              'evaluations': [evaluations[rid] for rid in rule_ids(manifest)],
              'findings': [findings[k] for k in sorted(findings)],
              'limitations': list(dict.fromkeys(limitations))}
    report['summary'] = summary(report['evaluations'])
    return report, details, validations


def local_link(label, path, line=None):
    destination = str(path) + (f':{line}' if line is not None else '')
    destination = destination.replace('\\', '\\\\').replace('<', '\\<').replace('>', '\\>')
    label = label.replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')
    return f'[{label}](<{destination}>)'


def final_markdown(report, result, details, validations, integrity, *, artifact_dir):
    bank = {e['evidence_id']: e for e in report['evidence_bank']}
    repository = Path(report['target']['repository'])
    coverage_links = ', '.join(local_link(name, artifact_dir / name) for name in (
        'rule-coverage.json', 'rule-coverage.md', 'ruleset.json',
        'rule-coverage-validation.json', 'rule-coverage-audit.jsonl',
    ))
    lines = ['# Review verdict', '', 'Changes require correction.' if report['findings'] else
             'No actionable defects were found in the reviewed changes.',
             '', f"Scope: `{report['target']['change']}`", '', '# Findings', '']
    for f in sorted(report['findings'], key=lambda f: (f['priority'], f['id'])):
        body = details[f['id']]
        lines += [f"## {f['id']} [{f['priority']}] {f['title']}", '', body['body'], '']
        locations = [loc for eid in f['evidence_ids'] for loc in bank[eid]['locations']]
        for location in locations:
            start = location.get('start_line')
            end = location.get('end_line')
            label = location['file']
            if start is not None:
                label += f':{start}' if start == end else f':{start}–{end}'
            source = repository / location['file']
            reference = local_link(label, source, start) if source.is_file() else f'`{label}`'
            lines.append(f'- {reference}')
        lines += [
                  '', 'Recommendation: ' + body['recommendation'],
                  'Validation: ' + body['validation'], 'Evidence: ' + ', '.join(f['evidence_ids']), '']
    lines += ['# Pre-existing observations', '', 'Only requested-change findings are included.', '',
              '# Commands executed', '', 'See the host tool-call log and supplied validation records; no commands are inferred.', '',
              '# Validation results', '', *validations, '', '# Validation limitations', '', *report['limitations'], '',
              '# Rule Coverage Report', '', render(report, result, actionable_only=True),
              coverage_links,
              'Read receipts/judge execution require actual harness events; the builder does not create them.', '',
              '# Working-tree status', '', integrity, '',
              'No project files were intentionally modified during this review.']
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path, help='Incremental JSONL decisions')
    parser.add_argument('--static-results', type=Path)
    parser.add_argument('--partial', action='store_true', help='Print pending rule IDs; no final artifacts')
    args = parser.parse_args()
    try:
        repo, state = external_state()
        manifest = registry()
        if load_json(state / 'ruleset.json') != manifest:
            raise ValueError('Registered rules changed; re-evaluate before building')
        with trace_context(), span('report_building'):
            with span('evidence_processing'):
                assembled = assemble(read_decisions(args.input), manifest,
                                     load_json(args.static_results) if args.static_results else None,
                                     partial=args.partial)
            if args.partial:
                print(json.dumps(assembled, sort_keys=True)); return 0
            report, details, validations = assembled
            identity = load_json(state / 'coverage-identity.json')
            if report['review_id'] != identity['review_id'] or Path(report['target']['repository']).resolve() != repo:
                raise ValueError('Report review ID/repository does not match external state')
            result = validate_report(report, manifest)
            if result['classification'] == 'INVALID':
                print(json.dumps(result)); return 2
            # Run the existing integrity invariant; never fabricate a successful result.
            from _integrity import baseline, verify_state
            verify_state(repo, baseline(state), 'report-finalization')
            integrity = 'Tracked content and checked Git state UNCHANGED against the review baseline.'
            write_artifact('rule-coverage.json', report)
            write_artifact('rule-coverage-validation.json', result)
            write_artifact('finding-details.json', details)
            with audit_batch():
                for e in report['evaluations']:
                    append_event(report['review_id'], 'reviewer_evaluation', 'reviewer_declared', [e['rule_id']], {'evaluation': e})
                append_event(report['review_id'], 'validator_result', 'validator', rule_ids(manifest), result)
            with span('markdown_reports'):
                for name, content in [('rule-coverage.md', render(report, result)),
                                      ('review.md', final_markdown(report, result, details, validations, integrity,
                                                                   artifact_dir=state))]:
                    with (state / name).open('x', encoding='utf-8') as stream:
                        stream.write(content)
        publish()
        print(json.dumps({'classification': result['classification'], 'summary': report['summary'],
                          'report': str(state / 'review.md')}, sort_keys=True))
        return EXIT_CODES[result['classification']]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        try:
            _, state = external_state()
            identity = load_json(state / 'coverage-identity.json')
            append_event(identity['review_id'], 'validator_result', 'validator', [],
                         {'classification': 'INVALID', 'errors': [str(exc)]})
        except (OSError, ValueError, KeyError):
            pass
        print('Report builder INVALID: ' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

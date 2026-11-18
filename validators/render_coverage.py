"""Render the coverage section only; the surrounding review contract still applies."""

def render(report, result, *, actionable_only=False):
    from validators.performance import span
    with span('markdown_rendering', rules=len(report['evaluations'])):
        return _render(report, result, actionable_only=actionable_only)


def _render(report, result, *, actionable_only=False):
    def cell(value):
        return str(value).replace('|', '\\|').replace('\n', ' ')
    totals = report['summary']
    lines = ['### Rule Coverage Report', '',
             ', '.join(f'{key}: {totals[key]}' for key in
                       ('registered', 'applicable', 'passed', 'failed', 'not_applicable', 'unverified')),
             '', f'Coverage completion status: {result["classification"]}.',
             'Statuses are reviewer declarations; structural validity is not semantic verification.',
             f'Ruleset SHA-256: `{report["ruleset"]["sha256"]}`.', '',
             '| Rule ID | Status | Evidence / Reason |', '|---|---|---|']
    for entry in report['evaluations']:
        if actionable_only and entry['status'] not in ('FAIL', 'UNVERIFIED'):
            continue
        if report.get('version') == 2:
            details = [entry['reason'], *entry['evidence_ids']]
            if entry['limitations']:
                details.append(f"{len(entry['limitations'])} limitation(s); see rule-coverage.json")
            if entry['needed']:
                details.append('Required checks are recorded in rule-coverage.json')
        else:
            details = [entry['reason'], *entry['evidence'], *entry['limitations'], *entry['needed']]
            details += [loc['file'] + (f':{loc["start_line"]}-{loc["end_line"]}' if 'start_line' in loc else '')
                        for loc in entry['inspected']]
        details += entry['finding_ids']
        lines.append(f'| {cell(entry["rule_id"])} | {entry["status"]} | {cell("; ".join(details))} |')
    lines += ['', 'Read confirmation and judge execution must be established from actual audit events; '
              'this table does not establish either.']
    return '\n'.join(lines) + '\n'

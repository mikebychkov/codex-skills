"""Compact v2 evidence references; v1 expansion exists only for existing validation."""
from copy import deepcopy
import hashlib
import json


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


class EvidenceBank:
    def __init__(self, records=()):
        self.records = {}
        for record in records:
            self.add(record)

    def add(self, record):
        record = deepcopy(record)
        eid = record['evidence_id']
        if not isinstance(eid, str) or not eid.strip():
            raise ValueError('Nonempty evidence_id required')
        if eid in self.records and self.records[eid] != record:
            raise ValueError('Conflicting evidence ID: ' + eid)
        self.records[eid] = record
        return eid

    def intern(self, locations, details, kind='SOURCE_INSPECTION'):
        data = {'type': kind, 'locations': locations, 'details': details}
        eid = 'E-' + hashlib.sha256(canonical(data).encode()).hexdigest()[:20]
        return self.add({'evidence_id': eid, **data})

    def list(self):
        return [self.records[k] for k in sorted(self.records)]


def expand(report):
    """Strict v2 boundary, then validate unchanged v1 semantics/schema."""
    if report.get('version') != 2:
        return report
    result = deepcopy(report)
    records = result.pop('evidence_bank')
    if not isinstance(records, list):
        raise ValueError('evidence_bank must be a list')
    bank = EvidenceBank()
    from validators.validate_coverage import check_location
    for record in records:
        if set(record) != {'evidence_id', 'type', 'locations', 'details'}:
            raise ValueError('Invalid evidence fields')
        if record['evidence_id'] in bank.records:
            raise ValueError('Duplicate evidence ID')
        if not isinstance(record['type'], str) or not record['type'].strip():
            raise ValueError('Evidence type required')
        if not isinstance(record['locations'], list) or not isinstance(record['details'], list):
            raise ValueError('Evidence locations/details must be lists')
        if any(not isinstance(s, str) or not s.strip() for s in record['details']):
            raise ValueError('Evidence details must be nonempty strings')
        for loc in record['locations']:
            from pathlib import PurePosixPath
            if not isinstance(loc, dict) or set(loc) - {'file', 'start_line', 'end_line'}:
                raise ValueError('Invalid evidence location')
            if not isinstance(loc.get('file'), str) or not loc['file'].strip():
                raise ValueError('Evidence file required')
            path = PurePosixPath(loc['file'])
            if path.is_absolute() or '..' in path.parts:
                raise ValueError('Evidence paths must be repository relative')
            if any(type(loc[k]) is not int or loc[k] < 1 for k in ('start_line', 'end_line') if k in loc):
                raise ValueError('Invalid evidence line')
            errors = []; check_location(loc, errors, record['evidence_id'])
            if errors:
                raise ValueError('; '.join(errors))
        bank.add(record)
    for name, location_key in [('evaluations', 'inspected'), ('findings', 'locations')]:
        for entry in result[name]:
            if location_key in entry or 'evidence' in entry:
                raise ValueError('v2 entries must use evidence_ids')
            refs = entry.pop('evidence_ids')
            if not isinstance(refs, list) or any(not isinstance(e, str) for e in refs) or len(set(refs)) != len(refs):
                raise ValueError('Invalid evidence references')
            entry[location_key], entry['evidence'] = [], []
            for eid in refs:
                if eid not in bank.records:
                    raise ValueError('Missing evidence reference: ' + eid)
                record = bank.records[eid]
                entry[location_key].extend(record['locations'])
                entry['evidence'].extend(record['details'])
    result['version'] = 1
    return result


def compact(report):
    if report.get('version') == 2:
        expand(report)  # Check references rather than silently accept a broken bank.
        return deepcopy(report)
    result = deepcopy(report)
    bank = EvidenceBank()
    for key, loc_key in [('evaluations', 'inspected'), ('findings', 'locations')]:
        for entry in result[key]:
            locations, details = entry.pop(loc_key), entry.pop('evidence')
            entry['evidence_ids'] = [bank.intern(locations, details)] if locations or details else []
    result.update(version=2, evidence_bank=bank.list())
    return result

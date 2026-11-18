"""JSONL provenance events. Local records are not tamper-proof attestations."""
import json
import os
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from validators.common import external_state

SOURCES = {
    "static_analysis_started": "static_analyzer",
    "static_analysis_result": "static_analyzer",
    "rules_registered": "registry",
    "rule_files_supplied": "registry",
    "tool_read_confirmed": "harness_observed",
    "reviewer_evaluation": "reviewer_declared",
    "validator_result": "validator",
    "judge_result": "judge_assessment",
}


_CONTEXT = ContextVar('audit_context', default=None)


@contextmanager
def audit_batch():
    """Guard once for a synchronous batch; identity and O_NOFOLLOW remain per event.

    No source snapshot is cached and no integrity hook is omitted.
    """
    _, state = external_state()
    fd = os.open(state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    token = _CONTEXT.set((os.environ.get('TARGET_REPO'), os.environ.get('REVIEW_STATE_DIR'), fd))
    try:
        yield
    finally:
        _CONTEXT.reset(token)
        os.close(fd)


def append_event(review_id, event_type, source, rule_ids, details, *, event_reference=None):
    if not isinstance(review_id, str) or not review_id.strip():
        raise ValueError("Nonempty review ID required")
    if SOURCES.get(event_type) != source:
        raise ValueError("Invalid audit event type/source")
    if event_type in ("tool_read_confirmed", "judge_result") and not event_reference:
        raise ValueError("Actual harness/tool or judge execution reference required")
    if not isinstance(rule_ids, list) or any(not isinstance(i, str) for i in rule_ids):
        raise ValueError("rule_ids must be a list of strings")
    context = _CONTEXT.get()
    if context and context[:2] == (os.environ.get('TARGET_REPO'), os.environ.get('REVIEW_STATE_DIR')):
        return _append_at(context[2], review_id, event_type, source, rule_ids, details, event_reference)
    with audit_batch():
        return _append_at(_CONTEXT.get()[2], review_id, event_type, source, rule_ids, details, event_reference)


def _append_at(directory_fd, review_id, event_type, source, rule_ids, details, event_reference):
    identity = {"review_id": review_id}
    try:
        fd = os.open('coverage-identity.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=directory_fd)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(identity, stream)
    except FileExistsError:
        from validators.common import parse_json
        fd = os.open('coverage-identity.json', os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory_fd)
        with os.fdopen(fd, 'r', encoding='utf-8') as stream:
            if parse_json(stream.read()) != identity:
                raise ValueError("Audit review ID differs from external state identity")
    event = {"timestamp": datetime.now(timezone.utc).isoformat(), "review_id": review_id,
             "event_type": event_type, "source": source, "rule_ids": rule_ids,
             "details": details}
    if event_reference:
        event["event_reference"] = event_reference
    data = (json.dumps(event, sort_keys=True, allow_nan=False) + "\n").encode()
    # O_NOFOLLOW blocks an audit-file symlink; append-only at application level.
    fd = os.open("rule-coverage-audit.jsonl",
                 os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600, dir_fd=directory_fd)
    try:
        if os.write(fd, data) != len(data):
            raise OSError("Incomplete audit event write")
    finally:
        os.close(fd)
    return event

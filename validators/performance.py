"""Small optional external-state trace. Durations are measured, never LLM estimates."""
import json
import os
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from datetime import datetime, timezone
from pathlib import Path

_PARENT = ContextVar('review_span', default=None)
_DESTINATION = ContextVar('review_trace_destination', default=None)


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def span(stage, **counts):
    start, wall_start, utc = time.perf_counter_ns(), time.time_ns(), now()
    parent = _PARENT.get()
    identity = uuid.uuid4().hex
    token = _PARENT.set(identity)
    event = {'stage': stage, 'span_id': identity, 'parent_span_id': parent,
             'start': utc, 'start_ns': start, 'start_wall_ns': wall_start,
             'process_id': os.getpid(), 'counts': counts}
    try:
        yield event['counts']
        event['outcome'] = 'OK'
    except BaseException:
        event['outcome'] = 'ERROR'
        raise
    finally:
        end = time.perf_counter_ns()
        event.update(end=now(), end_ns=end, duration_ns=end - start)
        _PARENT.reset(token)
        record(event)


@contextmanager
def trace_context():
    """Bind a guarded directory descriptor for one synchronous operation.

    Relative O_NOFOLLOW writes cannot be redirected into a target by swapping a
    state-directory symlink. No Git/source snapshot is cached.
    """
    key = (os.environ.get('TARGET_REPO'), os.environ.get('REVIEW_STATE_DIR'))
    current = _DESTINATION.get()
    if current and current[0] == key:
        yield
        return
    if not all(key):
        yield
        return
    from validators.common import external_state
    try:
        _, state = external_state()
    except ValueError:
        yield
        return
    fd = os.open(state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    token = _DESTINATION.set((key, fd))
    try:
        yield
    finally:
        _DESTINATION.reset(token)
        os.close(fd)


def traced(stage):
    def decorate(fn):
        @wraps(fn)
        def measured(*args, **kwargs):
            with trace_context(), span(stage):
                return fn(*args, **kwargs)
        return measured
    return decorate


def record(event):
    current = _DESTINATION.get()
    key = (os.environ.get('TARGET_REPO'), os.environ.get('REVIEW_STATE_DIR'))
    if current and current[0] == key:
        fd = os.open('review-performance.jsonl',
                     os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW,
                     0o600, dir_fd=current[1])
    else:
        if not all(key):
            return
        from validators.common import external_state
        try:
            _, state = external_state()
        except ValueError:
            return  # Never suppress hook exceptions when no safe state exists.
        fd = os.open(state / 'review-performance.jsonl',
                     os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    try:
        data = (json.dumps(event, sort_keys=True) + '\n').encode()
        if os.write(fd, data) != len(data):
            raise OSError('Incomplete timing event write')
    finally:
        os.close(fd)


def aggregate(state):
    path = Path(state) / 'review-performance.jsonl'
    events = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    stages = {}
    for e in events:
        row = stages.setdefault(e['stage'], {'invocations': 0, 'duration_ns': 0})
        row['invocations'] += 1
        row['duration_ns'] += e['duration_ns']
    # perf_counter epochs differ between processes on macOS/Python 3.9. Use
    # measured wall-clock anchors for placement and perf_counter for durations.
    # Inclusive per-stage values remain nonadditive.
    intervals = sorted((e['start_wall_ns'], e['start_wall_ns'] + e['duration_ns'])
                       for e in events if 'start_wall_ns' in e)
    union, end = 0, None
    for start, stop in intervals:
        if end is None or start > end:
            union += stop - start
            end = stop
        elif stop > end:
            union += stop - end
            end = stop
    return {'version': 1, 'model_processing': 'NOT_MEASURED', 'events': events,
            'stages': stages, 'measured_wall_ns': union,
            'accounting': 'Stage durations are inclusive, not additive. measured_wall_ns merges wall-clock-anchored intervals with measured perf_counter durations; per-process counter epochs are never compared. Model/host latency is NOT_MEASURED.'}


def publish():
    from validators.common import external_state, write_artifact
    _, state = external_state()
    return write_artifact('review-performance.json', aggregate(state))

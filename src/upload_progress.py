"""Short-lived progress entries for active synchronous uploads in this worker."""
from threading import Lock

_lock = Lock()
_active = {}


def begin(token):
    with _lock:
        if token in _active or len(_active) >= 64:
            return False
        _active[token] = "reading"
        return True


def stage(token, value=None):
    with _lock:
        if value and token in _active:
            _active[token] = value
        return _active.get(token)


def finish(token):
    with _lock:
        _active.pop(token, None)
